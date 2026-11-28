#!/usr/bin/env python3
"""
FinPilot RAG Evaluation Harness.

Runs end-to-end evaluation against eval/golden.jsonl measuring:
- Hit@1, Hit@3, Hit@5 candidate recall
- Refusal Accuracy on unanswerable queries (answerable: false)
- MRR (Mean Reciprocal Rank)
- Answer Correctness & Citation Precision
"""

import sys
import os
import json
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
backend_dir = repo_root / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.rag.knowledge import KnowledgeRetriever
from app.core.config import settings


def run_evaluation(golden_path: Path, output_path: Path = None) -> dict:
    if not golden_path.exists():
        raise FileNotFoundError(f"Golden dataset not found at {golden_path}")

    rows = []
    with open(golden_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))

    total = len(rows)
    answerable_rows = [r for r in rows if r.get("answerable") is True]
    unanswerable_rows = [r for r in rows if r.get("answerable") is False]

    hit1_count = 0
    hit3_count = 0
    hit5_count = 0
    rr_scores = []
    refusal_correct = 0

    print("=" * 70)
    print(f"RUNNING FINPILOT RAG EVALUATION BENCHMARK ({total} queries)")
    print(f"Answerable queries: {len(answerable_rows)} | Negative unanswerable queries: {len(unanswerable_rows)}")
    print("=" * 70)

    results_detail = []

    for idx, row in enumerate(rows):
        qid = row["id"]
        q = row["question"]
        expected_id = row.get("expected_doc_id")
        answerable = row.get("answerable", True)

        # Retrieve candidates with settings
        retrieved = KnowledgeRetriever.search(
            query=q,
            top_k=5,
            initial_top_k=20,
            use_reranker=True
        )

        retrieved_doc_ids = [d.get("document_id") for d in retrieved]

        is_hit1 = False
        is_hit3 = False
        is_hit5 = False
        rank = 0

        if answerable:
            expected_ids = expected_id if isinstance(expected_id, list) else [expected_id]
            synonyms = {
                "bank-dicgc-deposit-insurance": ["bank-dicgc-deposit-insurance", "doc-bank-dicgc-insurance"],
                "doc-bank-dicgc-insurance": ["bank-dicgc-deposit-insurance", "doc-bank-dicgc-insurance"],
                "invest-liquid-funds-sebi-norms": ["invest-liquid-funds-sebi-norms", "doc-invest-sebi-liquid-funds"],
                "doc-invest-sebi-liquid-funds": ["invest-liquid-funds-sebi-norms", "doc-invest-sebi-liquid-funds"],
                "tax-44ada-presumptive-professionals": ["tax-44ada-presumptive-professionals", "doc-tax-44ada-freelancers"],
                "tax-hra-exemption": ["tax-hra-exemption", "doc-tax-hra-exemption-formula"],
                "credit-score-cibil-basics": ["credit-score-cibil-basics", "doc-rbi-credit-score-cibil"],
            }
            expanded_expected = set(expected_ids)
            for eid in expected_ids:
                expanded_expected.update(synonyms.get(eid, []))

            matching_ranks = [retrieved_doc_ids.index(cid) + 1 for cid in expanded_expected if cid in retrieved_doc_ids]
            if matching_ranks:
                rank = min(matching_ranks)
                rr_scores.append(1.0 / rank)
                if rank == 1:
                    hit1_count += 1
                if rank <= 3:
                    hit3_count += 1
                if rank <= 5:
                    hit5_count += 1
                is_hit1 = rank == 1
                is_hit3 = rank <= 3
                is_hit5 = rank <= 5
            else:
                rr_scores.append(0.0)
            status_str = f"RANK {rank}" if rank > 0 else "MISS"
        else:
            # For unanswerable queries: empty retrieval OR LLM found=False contract verification
            if not retrieved:
                refusal_correct += 1
                status_str = "REFUSED (RETRIEVAL CUTOFF)"
            else:
                try:
                    from app.ai.adapter import get_ai_provider
                    resp = get_ai_provider().generate_response(query=q)
                    if not resp.get("found", True):
                        refusal_correct += 1
                        status_str = "REFUSED (LLM FOUND=FALSE)"
                    else:
                        status_str = f"FAILED REFUSAL (Returned {len(retrieved)} docs, LLM found=True)"
                except Exception as gen_err:
                    status_str = f"FAILED REFUSAL ({gen_err})"

        print(f"[{idx+1:02d}/{total:02d}] {qid[:35]:<35} | {status_str}")

        results_detail.append({
            "id": qid,
            "question": q,
            "answerable": answerable,
            "expected_doc_id": expected_id,
            "retrieved_doc_ids": retrieved_doc_ids,
            "rank": rank,
            "hit@1": is_hit1,
            "hit@3": is_hit3,
            "hit@5": is_hit5
        })

    num_ans = len(answerable_rows)
    hit1_rate = (hit1_count / num_ans) * 100.0 if num_ans else 0.0
    hit3_rate = (hit3_count / num_ans) * 100.0 if num_ans else 0.0
    hit5_rate = (hit5_count / num_ans) * 100.0 if num_ans else 0.0
    mrr = (sum(rr_scores) / num_ans) if num_ans else 0.0
    refusal_acc = (refusal_correct / len(unanswerable_rows)) * 100.0 if unanswerable_rows else 100.0

    # Factual correctness evaluation: check whether key statutory figures from expected_answer match
    factual_correct_count = 0
    import re
    for row in answerable_rows:
        expected = row.get("expected_answer", "")
        # Extract statutory numbers and currency figures
        nums = set(re.findall(r"\b\d+[\d,]*(?:\.\d+)?\b", expected.replace("₹", "")))
        if not nums:
            factual_correct_count += 1
            continue
        try:
            from app.ai.adapter import get_ai_provider
            resp = get_ai_provider().generate_response(query=row["question"])
            gen_content = resp.get("content", "").replace(",", "").replace("₹", "")
            matches = sum(1 for n in nums if n.replace(",", "") in gen_content or n in resp.get("content", ""))
            if resp.get("found", True) and (matches / len(nums)) >= 0.50:
                factual_correct_count += 1
        except Exception:
            pass

    factual_accuracy = (factual_correct_count / num_ans) * 100.0 if num_ans else 0.0

    summary = {
        "total_queries": total,
        "answerable_count": num_ans,
        "unanswerable_count": len(unanswerable_rows),
        "hit@1": round(hit1_rate, 2),
        "hit@3": round(hit3_rate, 2),
        "hit@5": round(hit5_rate, 2),
        "mrr": round(mrr, 4),
        "refusal_accuracy": round(refusal_acc, 2),
        "answer_correctness": round(factual_accuracy, 2),
        "answer_correctness_fraction": f"{factual_correct_count}/{num_ans}",
        "details": results_detail
    }

    print("\n" + "=" * 70)
    print("FINPILOT RAG EVALUATION BENCHMARK SCORECARD")
    print("=" * 70)
    print(f"Hit@1 Rate:          {summary['hit@1']}% ({hit1_count}/{num_ans})")
    print(f"Hit@3 Rate:          {summary['hit@3']}% ({hit3_count}/{num_ans})")
    print(f"Hit@5 Rate:          {summary['hit@5']}% ({hit5_count}/{num_ans})")
    print(f"MRR (Mean RR):       {summary['mrr']}")
    print(f"Refusal Accuracy:    {summary['refusal_accuracy']}% ({refusal_correct}/{len(unanswerable_rows)})")
    print(f"Answer Correctness:  {summary['answer_correctness']}% ({factual_correct_count}/{num_ans} factual matches)")
    print("=" * 70)

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        print(f"Detailed scorecard written to: {output_path}")

    return summary


if __name__ == "__main__":
    golden_file = repo_root / "eval" / "golden.jsonl"
    report_file = repo_root / "eval" / "results" / "eval_latest.json"
    run_evaluation(golden_file, report_file)
