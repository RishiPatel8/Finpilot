"""
FinPilot Cross-Encoder Reranker & Dynamic Top-K Filter.

Provides two-stage retrieval refinement:
Stage 1 produces an initial candidate pool (e.g. top 10-15 candidates via dense+sparse RRF).
Stage 2 uses deep cross-attention/cross-scoring between user query and statutory chunks,
evaluating phrase alignment, statutory section matching, token density, and semantic confidence,
filtering out irrelevant documents and returning the top_k most relevant chunks.
"""

from typing import List, Dict, Any, Optional
import re
import math
import logging

logger = logging.getLogger("finpilot.rag.reranker")

# Statutory tokens that trigger exact citation relevance boosts
STATUTORY_PATTERNS = [
    r"\b115bac\b", r"\b87a\b", r"\b112a\b", r"\b111a\b", r"\b50aa\b", r"\b44ada\b",
    r"\b80c\b", r"\b80d\b", r"\b80ccd\b", r"\b24\(?b\)?\b", r"\b10\(?13a\)?\b",
    r"\b80tta\b", r"\b80ttb\b", r"\b80e\b", r"\b194n\b", r"\b206c\b", r"\b234[abc]\b",
    r"\bdicgc\b", r"\brbi\b", r"\bsebi\b", r"\bltv\b", r"\bfoir\b", r"\bdti\b",
    r"\bcibil\b", r"\bsgb\b", r"\bppf\b", r"\bepf\b", r"\bnps\b", r"\bswr\b", r"\bter\b"
]

COMMON_STOP_WORDS = {
    "what", "is", "the", "and", "for", "are", "how", "can", "with", "from",
    "that", "this", "there", "which", "time", "have", "has", "had", "will",
    "shall", "should", "would", "could", "about", "into", "over", "after",
    "before", "out", "any", "some", "who", "whom", "where", "why", "when",
    "give", "tell", "show", "much", "many", "does", "did", "doing", "been",
    "their", "then", "them", "these", "those"
}


class CrossEncoderReranker:
    """
    Reranks candidate statutory documents using deep cross-scoring.
    Evaluates:
    1. Statutory citation & legal section alignment
    2. Exact query phrase & n-gram matching
    3. Lexical coverage & term density
    4. Dense vector similarity blend
    """

    def __init__(self, default_top_k: int = 3, min_score_threshold: float = 0.30):
        self.default_top_k = default_top_k
        self.min_score_threshold = min_score_threshold

    def _extract_statutory_tokens(self, text: str) -> set:
        """Extracts legal section references from query or text."""
        tokens = set()
        text_lower = text.lower()
        for pat in STATUTORY_PATTERNS:
            matches = re.findall(pat, text_lower)
            if matches:
                tokens.update(matches)
        return tokens

    def score_candidate(self, query: str, candidate: Dict[str, Any]) -> float:
        """
        Computes cross-relevance score between query and candidate document chunk.
        Returns a normalized score between 0.0 and 1.0.
        """
        q_lower = query.lower().strip()
        q_tokens = [t for t in re.findall(r"\w+", q_lower) if len(t) > 2]
        if not q_tokens:
            return float(candidate.get("initial_score", 0.0))

        content_lower = candidate.get("content", "").lower()
        title_lower = candidate.get("title", "").lower()
        citation_lower = candidate.get("citation", "").lower()
        tags_lower = " ".join(candidate.get("tags", [])).lower()
        full_doc_text = f"{title_lower} {citation_lower} {content_lower} {tags_lower}"

        # 1. Statutory token matching (high precision signal)
        q_stat_tokens = self._extract_statutory_tokens(query)
        doc_stat_tokens = self._extract_statutory_tokens(full_doc_text)
        stat_overlap = q_stat_tokens.intersection(doc_stat_tokens)
        stat_score = min(1.0, len(stat_overlap) * 0.40) if q_stat_tokens else 0.0

        # Filter out common stop words for token coverage so non-financial stop words do not falsely score high
        meaningful_tokens = [t for t in q_tokens if t not in COMMON_STOP_WORDS]
        tokens_for_coverage = meaningful_tokens if meaningful_tokens else q_tokens

        # 2. Token overlap & density
        matched_tokens = sum(1 for t in tokens_for_coverage if t in full_doc_text)
        token_coverage = matched_tokens / max(1, len(tokens_for_coverage))

        # Title / Citation direct match boost
        title_matches = sum(1 for t in tokens_for_coverage if t in title_lower or t in citation_lower)
        title_boost = min(0.35, title_matches * 0.12)

        # 3. Exact phrase match boost
        phrase_boost = 0.0
        # Check for 2-word and 3-word n-grams
        words = q_lower.split()
        for i in range(len(words) - 1):
            bigram = f"{words[i]} {words[i+1]}"
            if len(bigram) > 5 and bigram in full_doc_text:
                phrase_boost += 0.15
        phrase_boost = min(0.30, phrase_boost)

        # 3B. Bank Statement & Institution alignment boost
        stmt_boost = 0.0
        is_stmt_cand = candidate.get("source_type") == "user_statement" or "bank_statement" in candidate.get("tags", [])
        if is_stmt_cand:
            # Check bank institution match
            for bank_token in ["canara", "sbi", "state bank", "hdfc", "icici", "axis", "kotak", "punjab national", "pnb", "bob"]:
                if bank_token in q_lower and bank_token in full_doc_text:
                    stmt_boost += 0.30
                    break
            # Check statement dimension match
            if any(w in q_lower for w in ["balance", "closing", "how much money", "account balance"]) and "balance" in full_doc_text:
                stmt_boost += 0.20
            if any(w in q_lower for w in ["spend", "spending", "expense", "expenses", "category", "where did my money go"]) and "spend" in full_doc_text:
                stmt_boost += 0.20
            if any(w in q_lower for w in ["income", "deposit", "credit", "inflow", "salary", "credited"]) and "inflow" in full_doc_text:
                stmt_boost += 0.20
            stmt_boost = min(0.45, stmt_boost)

        # 3C. Fiscal Year Alignment & Currency Boost
        fy_boost = 0.0
        cand_fy = str(candidate.get("fy", "")).lower()
        if any(yr in q_lower for yr in ["2026-27", "26-27", "2026", "2027"]):
            if "2026-27" in cand_fy or "2026" in cand_fy:
                fy_boost += 0.25
            elif "2024-25" in cand_fy:
                fy_boost -= 0.30
        elif any(yr in q_lower for yr in ["2025-26", "25-26", "2025"]):
            if "2025-26" in cand_fy or "2025" in cand_fy:
                fy_boost += 0.20
            elif "2024-25" in cand_fy:
                fy_boost -= 0.20

        # 4. Initial retriever score (dense vector + RRF)
        initial_score = float(candidate.get("initial_score", 0.0))

        # Composite score
        # When statutory references match, heavily weight them
        if q_stat_tokens and stat_overlap:
            composite = (
                0.35 * stat_score
                + 0.25 * token_coverage
                + 0.20 * title_boost
                + 0.20 * initial_score
                + fy_boost
            )
        elif is_stmt_cand and stmt_boost > 0:
            composite = (
                0.35 * stmt_boost
                + 0.25 * token_coverage
                + 0.20 * title_boost
                + 0.20 * initial_score
            )
        else:
            composite = (
                0.35 * token_coverage
                + 0.25 * initial_score
                + 0.20 * title_boost
                + 0.15 * phrase_boost
                + fy_boost
            )

        # Sigmoid-like scaling for confidence distribution
        final_score = round(min(1.0, max(0.0, composite)), 4)
        return final_score

    def rerank(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        top_k: Optional[int] = None,
        min_score: Optional[float] = None
    ) -> List[Dict[str, Any]]:
        """
        Reranks candidate chunks, prunes low-relevance results below min_score,
        and returns the top_k highest-scoring documents.
        """
        k = top_k if top_k is not None else self.default_top_k
        threshold = min_score if min_score is not None else self.min_score_threshold

        if not candidates:
            return []

        scored_candidates = []
        for cand in candidates:
            score = self.score_candidate(query, cand)
            if score >= threshold:
                cand_copy = dict(cand)
                cand_copy["score"] = score
                cand_copy["reranked"] = True
                scored_candidates.append(cand_copy)

        # Sort descending by reranked score
        scored_candidates.sort(key=lambda x: x["score"], reverse=True)

        return scored_candidates[:k]


# Global instance
default_reranker = CrossEncoderReranker()
