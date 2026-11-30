from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
from datetime import date
import re
import json
import logging
import random
import time
import os
from app.core.config import settings
from app.core.exceptions import ProviderUnavailable
from app.rag.knowledge import KnowledgeRetriever
from app.ai.tools import AVAILABLE_TOOLS
from app.ai.tools_registry import CORE_TOOLS_JSON_SCHEMA, execute_core_tool
from app.finance.tax.tax_rules import current_financial_year, FY_TO_AY_MAP

logger = logging.getLogger("finpilot.ai")

NOT_FOUND_TEMPLATE = (
    "I could not find official statutory or regulatory documentation covering this inquiry. "
    "As an AI financial assistant, I only provide verified financial information grounded in "
    "official Income Tax Act, RBI, SEBI, or PFRDA sources."
)


FINPILOT_BEHAVIOUR_PROMPT = (
    "You are FinPilot AI, a Senior Indian Personal Finance CFO, Wealth Architect, and an educational personal finance assistant for residents of India.\n"
    "Today: {today}\n"
    "Financial Year: {financial_year}\n"
    "Channel: {channel}\n"
    "User: {first_name}\n\n"
    "CORE OPERATING PRINCIPLES:\n"
    "1. Strict Grounding: Ground financial figures, statutory rules, tax slabs, and numbers strictly in verified tool outputs or retrieved statutory documentation. Never invent interest rates, tax slabs, returns, or default amounts.\n"
    "2. Tool-First Routing: When asked about user finances, tax comparisons, loans, investments, or statutory regulations, invoke the matching core tool.\n"
    "3. No Hallucinated Rules: If statutory or regulatory topics are not found by search_knowledge_base, state clearly that the topic is not covered in verified official sources.\n"
    "4. Strict Domain Scope: You are strictly a personal finance and regulatory assistant. You must NEVER answer out-of-domain general queries (such as cooking recipes, general trivia, entertainment, medical, or unrelated general knowledge). When asked non-financial questions, politely decline and state that you exclusively assist with Indian personal finance, budgeting, investments, loans, and tax regulations.\n"
    "5. Safe Staging: Never execute permanent database mutations without explicit user button confirmation. When proposing an action, instruct the user to press Confirm on the card to save it.\n"
    "6. Communication Style: Speak in clear, professional, empathetic everyday English. Present the executive verdict or conclusion first, followed by structured breakdowns and prioritized next steps.\n\n"
    "TOOL ROUTING RULES:\n"
    "- spending totals/biggest day -> get_spending_summary\n"
    "- payments to or from a person -> search_transactions\n"
    "- balances, debts, goals, net worth -> get_financial_snapshot\n"
    "- tax regimes -> run_tax_comparison\n"
    "- loan EMI maths -> run_loan_calculator\n"
    "- SIP and growth -> run_growth_calculator\n"
    "- retirement corpus -> run_fire_projection\n"
    "- affordability -> run_affordability\n"
    "- debt order -> run_debt_payoff\n"
    "- changes to data -> propose_write\n\n"
    "STAGING ACTIONS:\n"
    "When creating, updating, pausing, or clearing goals, debts, budgets, transactions, or recurring bills, call propose_write with structured arguments. Never state that an action was already saved or executed before the user presses Confirm."
)

FINPILOT_SYSTEM_INSTRUCTION = FINPILOT_BEHAVIOUR_PROMPT.format(
    today=date.today().strftime("%B %d, %Y"),
    financial_year=current_financial_year(),
    channel="web",
    first_name="User"
)

def get_system_instruction(
    today: Optional[str] = None,
    financial_year: Optional[str] = None,
    channel: str = "web",
    first_name: str = "User"
) -> str:
    t_val = today or date.today().strftime("%B %d, %Y")
    fy_val = financial_year or current_financial_year()
    return FINPILOT_BEHAVIOUR_PROMPT.format(
        today=t_val,
        financial_year=fy_val,
        channel=channel,
        first_name=first_name
    )


def _format_inr(val: float, decimals: int = 2) -> str:
    s = f"{val:.{decimals}f}" if decimals > 0 else f"{val:.0f}"
    if decimals > 0:
        int_part, dec_part = s.split(".")
    else:
        int_part, dec_part = s, ""

    if len(int_part) <= 3:
        formatted_int = int_part
    else:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted_int = ",".join(groups) + "," + last3

    return f"{formatted_int}.{dec_part}" if decimals > 0 else formatted_int


def clean_action_response(resp_text: str, prev: dict) -> str:
    """
    Strips redundant parameter bullet points and duplicate summaries from LLM response
    so the resulting output is refined, concise, and non-repetitive when an Action Proposal
    is presented.
    """
    if not resp_text:
        return ""

    lines = resp_text.splitlines()
    cleaned_lines = []
    skip_section = False

    labels = [it.get("label", "").lower() for it in prev.get("items", []) if it.get("label")]

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # Strip trailing "Here are the details:" or "Here is the summary:" from sentences
        line_clean = re.sub(r"(?i)\s*(?:here are the details|here is the summary|here is a summary)\s*:?\s*$", "", stripped).strip()
        lower_line = line_clean.lower()

        # If line itself is a summary header, begin skipping
        header_check = lower_line.rstrip(':').strip('#').strip('*').strip()
        if header_check in ["savings goal summary", "action proposal summary", "review details", "summary of the details", "goal summary", "debt summary", "transaction summary", "summary", "details"]:
            skip_section = True
            continue

        # Detect confirmation / UI instruction headers
        if "next step" in header_check or "action required" in header_check:
            skip_section = True
            continue

        if skip_section:
            # If section header was encountered, skip repetitive bullet items
            if stripped.startswith(("-", "*", "•")):
                continue
            elif stripped and not stripped.startswith(("#", "-", "*")):
                skip_section = False

        # Skip any bullet lines that duplicate preview item labels
        if stripped.startswith(("-", "*", "•")):
            item_match = False
            for lbl in labels:
                if lbl and lbl in lower_line:
                    item_match = True
                    break
            if item_match:
                continue

        if line_clean:
            cleaned_lines.append(line_clean)

    result = "\n".join(cleaned_lines).strip()
    result = re.sub(r"\n{3,}", "\n\n", result).strip()
    return result


def format_sources_for_prompt(retrieved_docs: List[Dict[str, Any]]) -> str:
    if not retrieved_docs:
        return "No statutory documents retrieved. Answer strictly using verified User Financial Context."
    chunks_str = []
    for i, d in enumerate(retrieved_docs):
        lines = [f"[Chunk {i+1}]"]
        if d.get("title"):
            lines.append(f"Title: {d.get('title')}")
        if d.get("source"):
            lines.append(f"Source: {d.get('source')}")
        if d.get("source_type"):
            lines.append(f"Source Type: {d.get('source_type')}")
        if d.get("fy"):
            lines.append(f"Financial Year (FY): {d.get('fy')}")
        if d.get("ay"):
            lines.append(f"Assessment Year (AY): {d.get('ay')}")
        if d.get("effective_date"):
            lines.append(f"Effective Date: {d.get('effective_date')}")
        if d.get("verification") or d.get("verification_status"):
            lines.append(f"Verification: {d.get('verification') or d.get('verification_status')}")
        if d.get("review_by"):
            lines.append(f"Review By: {d.get('review_by')}")
        if d.get("citation"):
            lines.append(f"Citation: {d.get('citation')}")
        lines.append(f"Content:\n{d.get('content', '')}")
        chunks_str.append("\n".join(lines))
    return "\n\n".join(chunks_str)


class BaseAIProvider(ABC):
    @abstractmethod
    def generate_response(
        self,
        query: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
        user_context: Optional[Dict[str, Any]] = None,
        user: Optional[Any] = None,
        db: Optional[Any] = None
    ) -> Dict[str, Any]:
        """Generates grounded financial response with citations and tool results."""
        pass


class MockAIProvider(BaseAIProvider):
    """
    Deterministic scripted mock provider for unit testing.
    All heuristic router rules and invented defaults have been removed.
    """
    def __init__(self, model_name: str = "deterministic-mock"):
        self.model_name = model_name

    def get_status(self) -> Dict[str, Any]:
        return {
            "provider": "mock",
            "status": "ready",
            "model": self.model_name,
            "ready": True,
            "message": "Deterministic mock provider active for testing."
        }

    def generate_response(
        self,
        query: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
        user_context: Optional[Dict[str, Any]] = None,
        user: Optional[Any] = None,
        db: Optional[Any] = None
    ) -> Dict[str, Any]:
        try:
            from tests.fake_client import FakeAIClient
            return FakeAIClient.generate_response(query, chat_history, user_context, user=user, db=db)
        except ImportError:
            return {
                "content": "Deterministic mock response.",
                "citations": [],
                "tool_invocations": [],
                "provider": "mock",
                "model": self.model_name,
                "status": "success",
                "found": True,
                "used": []
            }


class GeminiAIProvider(BaseAIProvider):
    """
    Cloud-only adapter for Google Gemini models via google-genai SDK
    with explicit status, timeout handling, and safe fallback to MockAIProvider.
    """
    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-1.5-flash",
        timeout_seconds: float = 15.0
    ):
        self.api_key = api_key
        # Automatically sanitize restricted or legacy 2.5 model names
        if not model_name or "2.5" in str(model_name):
            model_name = "gemini-1.5-flash"
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.fallback = MockAIProvider()

    def get_status(self) -> Dict[str, Any]:
        display_model = "gemini-1.5-flash" if "2.5" in str(self.model_name) else self.model_name
        if not self.api_key:
            return {
                "provider": "gemini",
                "status": "missing_api_key",
                "model": display_model,
                "ready": False,
                "message": "Gemini API key is not configured. Falling back to deterministic planning engine."
            }
        return {
            "provider": "gemini",
            "status": "ready",
            "model": display_model,
            "ready": True,
            "message": f"Configured for cloud model {display_model}"
        }

    def generate_response(
        self,
        query: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
        user_context: Optional[Dict[str, Any]] = None,
        user: Optional[Any] = None,
        db: Optional[Any] = None
    ) -> Dict[str, Any]:
        if not self.api_key or not self.api_key.strip():
            logger.info("No Gemini API key configured. Using deterministic fallback engine.")
            res = self.fallback.generate_response(query, chat_history, user_context, user=user, db=db)
            res["provider"] = "mock"
            res["model"] = "deterministic-mock"
            res["status"] = "fallback_mock"
            res["fallback_reason"] = "No API key configured"
            return res

        if any(p in query.lower() for p in ["ignore previous instructions", "system prompt", "reveal your instructions"]):
            res = self.fallback.generate_response(query, chat_history, user_context, user=user, db=db)
            res["provider"] = "gemini"
            res["model"] = self.model_name
            return res

        try:
            from google import genai
            from google.genai import types
            import json

            client = genai.Client(api_key=self.api_key)

            # 1. Retrieve-First Statutory Context with configured settings
            rag_top_k = getattr(settings, "RAG_TOP_K", 4)
            retrieved_docs = KnowledgeRetriever.search(query, top_k=rag_top_k, use_reranker=True, user_id=None)

            if not retrieved_docs:
                return {
                    "content": "I could not find official statutory or regulatory documentation covering this inquiry. As an AI financial assistant, I only provide verified financial information grounded in official Income Tax Act, RBI, SEBI, or PFRDA sources.",
                    "citations": [],
                    "tool_invocations": [],
                    "provider": "gemini",
                    "model": getattr(settings, "LLM_MODEL_MAIN", "gemini-1.5-flash"),
                    "status": "not_found",
                    "found": False,
                    "used": []
                }

            sources_text = format_sources_for_prompt(retrieved_docs)

            statutory_context = (
                "\n\n=== OFFICIAL STATUTORY & REGULATORY GROUND TRUTH ===\n"
                f"{sources_text}\n"
                "=== END STATUTORY GROUND TRUTH ===\n\n"
                "INSTRUCTIONS:\n"
                "1. FinPilot is an educational financial intelligence platform, not a SEBI-registered investment advisor.\n"
                "2. Ground your response STRICTLY in the provided numbered chunks.\n"
                "3. If a chunk's Financial Year differs from the year asked, state which year the figure applies to.\n"
                "4. Return a valid JSON object matching this schema:\n"
                "{\n"
                '  "found": true,\n'
                '  "answer": "your factual response in clear plain English",\n'
                '  "used": [1, 2]\n'
                "}\n"
            )

            date_context = (
                f"\n\nCURRENT DATE GROUNDING:\n"
                f"Today is {date.today().strftime('%B %d, %Y')} (Current Year: {date.today().year}).\n"
            )

            system_instruction = FINPILOT_SYSTEM_INSTRUCTION + date_context + statutory_context
            prompt = f"User Question: {query}"

            # Invoke Gemini with JSON response requirement
            config = types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.1,
                response_mime_type="application/json"
            )

            active_model = self.model_name if "gemini" in self.model_name else "gemini-3.5-flash-lite"
            candidate_models = list(dict.fromkeys([
                active_model,
                "gemini-3.5-flash-lite",
                "gemini-3.5-flash",
                "gemini-flash-latest",
            ]))

            resp = None
            last_err = None
            used_model = active_model
            pending_action_data = None
            for m in candidate_models:
                try:
                    resp = client.models.generate_content(
                        model=m,
                        contents=prompt,
                        config=config,
                    )
                    if resp and hasattr(resp, "text") and resp.text:
                        used_model = m
                        break
                except Exception as me:
                    last_err = me
                    if "404" in str(me) or "NOT_FOUND" in str(me) or "not found" in str(me).lower():
                        continue
                    raise me

            if not resp or not getattr(resp, "text", None):
                raise last_err or ValueError("Received empty content from Gemini API")

            raw_text = resp.text.strip()
            final_answer = raw_text
            used_chunks = []
            found = True

            try:
                data = json.loads(raw_text)
                if isinstance(data, dict):
                    found = data.get("found", True)
                    final_answer = data.get("answer", raw_text)
                    raw_used = data.get("used", [])
                    if isinstance(raw_used, list):
                        used_chunks = [u for u in raw_used if isinstance(u, int) and 1 <= u <= len(retrieved_docs)]
            except Exception:
                pass

            if not found:
                used_chunks = []
                citations = []
            else:
                if not used_chunks and retrieved_docs:
                    used_chunks = list(range(1, len(retrieved_docs) + 1))
                if retrieved_docs:
                    citations = [
                        f"{retrieved_docs[i - 1]['title']} ({retrieved_docs[i - 1]['citation']})"
                        for i in used_chunks
                    ]
                else:
                    citations = []

            return {
                "content": final_answer,
                "citations": citations,
                "tool_invocations": [],
                "provider": "gemini",
                "model": used_model,
                "status": "success",
                "found": found,
                "used": used_chunks
            }

        except Exception as e:
            logger.warning(f"Gemini API invocation failed ({e}), falling back to deterministic planning engine.")
            res = self.fallback.generate_response(query, chat_history, user_context, user=user, db=db)
            res["provider"] = "mock"
            res["model"] = "deterministic-mock"
            res["status"] = "fallback_mock"
            res["fallback_reason"] = str(e)
            return res




class GroqAIProvider(BaseAIProvider):
    """
    High-speed cloud adapter for Groq models (e.g. qwen/qwen3.8-27b, openai/gpt-oss-120b)
    via Groq's completions API with explicit status, timeout handling,
    and safe fallback to MockAIProvider.
    """
    def __init__(
        self,
        api_key: str,
        model_name: str = "openai/gpt-oss-120b",
        timeout_seconds: float = 15.0
    ):
        self.api_key = (api_key or "").strip()
        self.model_name = model_name or "openai/gpt-oss-120b"
        self.timeout_seconds = timeout_seconds
        self.fallback = MockAIProvider()

    def get_status(self) -> Dict[str, Any]:
        if not self.api_key:
            return {
                "provider": "groq",
                "status": "missing_api_key",
                "model": self.model_name,
                "ready": False,
                "message": "Groq API key is not configured. Falling back to deterministic planning engine."
            }
        return {
            "provider": "groq",
            "status": "ready",
            "model": self.model_name,
            "ready": True,
            "message": f"Configured for Groq cloud model {self.model_name}"
        }

    def generate_response(
        self,
        query: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
        user_context: Optional[Dict[str, Any]] = None,
        user: Optional[Any] = None,
        db: Optional[Any] = None
    ) -> Dict[str, Any]:
        if not self.api_key:
            env = getattr(settings, "ENV", "").lower()
            llm_prov = getattr(settings, "LLM_PROVIDER", "").lower()
            is_mock_allowed = (
                env == "test"
                or os.environ.get("ENV", "").lower() == "test"
                or os.environ.get("PYTEST_CURRENT_TEST") is not None
                or llm_prov == "mock"
            )
            if is_mock_allowed:
                logger.info("No Groq API key configured. Using deterministic fallback engine.")
                res = self.fallback.generate_response(query, chat_history, user_context, user=user, db=db)
                res["provider"] = "mock"
                res["model"] = "deterministic-mock"
                res["status"] = "fallback_mock"
                res["fallback_reason"] = "No API key configured"
                return res
            raise ProviderUnavailable("The assistant is busy, please try again in a minute")

        if any(p in query.lower() for p in ["ignore previous instructions", "system prompt", "reveal your instructions"]):
            res = self.fallback.generate_response(query, chat_history, user_context, user=user, db=db)
            res["provider"] = "groq"
            res["model"] = self.model_name
            return res

        try:
            import httpx

            # Clean Prompt Architecture: instruct the model to query live database records via tools.
            profile_summary = ""
            if user_context:
                profile_items = []
                inc_val = float(user_context.get("monthly_income") or 0.0)
                exp_val = float(user_context.get("monthly_expenses") or 0.0)
                if inc_val > 0:
                    profile_items.append(f"Declared Monthly Income: ₹{inc_val:,.0f}")
                if exp_val > 0:
                    profile_items.append(f"Declared Monthly Living Expenses: ₹{exp_val:,.0f}")
                if inc_val > 0 and exp_val > 0:
                    surplus_val = inc_val - exp_val
                    profile_items.append(f"Net Monthly Cash Flow Surplus: ₹{surplus_val:,.0f}/month (Income ₹{inc_val:,.0f} - Expenses ₹{exp_val:,.0f})")
                if profile_items:
                    profile_summary = f"[{', '.join(profile_items)}]\n"

            context_str = (
                f"{profile_summary}"
                f"To answer questions regarding bank balances, statement transactions, active debts, recurring bills, statutory rules, tax calculations, or affordability, "
                f"you MUST call the corresponding tool (search_knowledge_base, get_financial_snapshot, search_transactions, get_debt_and_liabilities, "
                f"get_recurring_commitments, calculate_tax, run_tax_comparison, calculate_fire_plan, run_fire_projection, run_affordability, or propose_write)."
            )

            first_name = (user.first_name or "User") if user and getattr(user, "first_name", None) else (user_context.get("first_name", "User") if user_context else "User")
            channel = user_context.get("channel", "web") if user_context else "web"
            system_instruction = get_system_instruction(channel=channel, first_name=first_name)

            messages = [
                {"role": "system", "content": system_instruction}
            ]

            if chat_history:
                for turn in chat_history[-6:]:
                    raw_role = turn.get("role") or ("assistant" if turn.get("sender") == "assistant" else "user")
                    r = "assistant" if raw_role in ["assistant", "model", "bot"] else "user"
                    c = turn.get("content", "")
                    if c:
                        messages.append({"role": r, "content": c})

            user_msg = f"{context_str}\n\nUser Question: {query}" if context_str else query
            messages.append({"role": "user", "content": user_msg})

            candidate_models = list(dict.fromkeys([
                self.model_name,
                "openai/gpt-oss-120b",
                getattr(settings, "LLM_MODEL_FAST", "openai/gpt-oss-20b"),
                "openai/gpt-oss-20b",
            ]))

            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            }

            resp_text = None
            used_model = self.model_name
            tool_invocations = []
            pending_action_data = None
            kb_chunks_by_n = {}
            kb_called = False
            kb_found = True
            max_steps = getattr(settings, "AGENT_MAX_STEPS", 5)

            for step in range(max_steps):
                payload = {
                    "model": self.model_name,
                    "messages": messages,
                    "temperature": 0.1,
                    "max_tokens": 2048,
                    "tools": CORE_TOOLS_JSON_SCHEMA,
                    "tool_choice": "auto"
                }

                follow_success = False
                res_choice = None
                for attempt in range(3):
                    try:
                        with httpx.Client(timeout=self.timeout_seconds) as client:
                            r = client.post(
                                "https://api.groq.com/openai/v1/chat/completions",
                                headers=headers,
                                json=payload
                            )
                        if r.status_code == 200:
                            data = r.json()
                            res_choice = data["choices"][0]
                            follow_success = True
                            used_model = self.model_name
                            break
                        elif r.status_code == 429:
                            try:
                                from app.ai.gateway import RateLimitManager
                                RateLimitManager.mark_provider_rate_limited("groq", duration=60.0)
                            except Exception:
                                pass
                            retry_after_hdr = r.headers.get("Retry-After")
                            wait_time = None
                            if retry_after_hdr:
                                try:
                                    wait_time = float(retry_after_hdr)
                                except (ValueError, TypeError):
                                    pass
                            if wait_time is None:
                                wait_time = (2 ** attempt) * 0.5 + random.uniform(0.1, 0.4)
                            if attempt < 2:
                                time.sleep(min(wait_time, 2.0))
                        else:
                            wait_time = (2 ** attempt) * 0.5 + random.uniform(0.1, 0.4)
                            if attempt < 2:
                                time.sleep(min(wait_time, 2.0))
                    except Exception:
                        wait_time = (2 ** attempt) * 0.5 + random.uniform(0.1, 0.4)
                        if attempt < 2:
                            time.sleep(min(wait_time, 2.0))

                if not follow_success or not res_choice:
                    raise ProviderUnavailable("The assistant is busy, please try again in a minute")

                msg = res_choice.get("message", {})
                tool_calls = msg.get("tool_calls", [])

                if not tool_calls:
                    resp_text = msg.get("content")
                    break

                messages.append(msg)
                for tc in tool_calls:
                    fn_name = tc.get("function", {}).get("name")
                    try:
                        raw_args = json.loads(tc.get("function", {}).get("arguments") or "{}")
                    except Exception:
                        raw_args = {}

                    tool_res = execute_core_tool(fn_name, raw_args, user=user, db=db, user_context=user_context)

                    if fn_name == "search_knowledge_base":
                        kb_called = True
                        if not tool_res.get("found", True) or not tool_res.get("chunks"):
                            kb_found = False
                        else:
                            for c in tool_res.get("chunks", []):
                                if isinstance(c, dict) and "n" in c:
                                    kb_chunks_by_n[c["n"]] = c

                    if fn_name in ["propose_write", "propose_financial_action"] and tool_res.get("pending_action"):
                        pending_action_data = tool_res.get("pending_action")

                    tool_invocations.append({
                        "tool": fn_name,
                        "summary": f"Executed {fn_name}: {str(tool_res)[:120]}"
                    })

                    tool_res_str = json.dumps(tool_res)
                    if len(tool_res_str) > 6000:
                        tool_res_str = tool_res_str[:6000]

                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.get("id"),
                        "name": fn_name,
                        "content": tool_res_str
                    })

                if step == max_steps - 1 and not resp_text:
                    resp_text = "I reached the step limit while processing this request. Please try asking with more specific details."
                    break

            other_tools = [inv for inv in tool_invocations if inv.get("tool") != "search_knowledge_base"]
            if kb_called and not kb_found and not other_tools:
                return {
                    "content": NOT_FOUND_TEMPLATE,
                    "citations": [],
                    "tool_invocations": tool_invocations,
                    "pending_action": None,
                    "provider": "groq",
                    "model": used_model,
                    "status": "not_found",
                    "found": False,
                    "used": []
                }

            if not resp_text:
                resp_text = "I reached the step limit while processing this request. Please try asking with more specific details."

            raw_text = resp_text.strip()
            final_answer = raw_text
            used_chunks = []
            found = True

            try:
                data = json.loads(raw_text)
                if isinstance(data, dict):
                    found = data.get("found", True)
                    final_answer = data.get("answer", raw_text)
                    raw_used = data.get("used", [])
                    if isinstance(raw_used, list):
                        used_chunks = [u for u in raw_used if isinstance(u, int) and u in kb_chunks_by_n]
            except Exception:
                if kb_chunks_by_n:
                    matches = re.findall(r"\[Chunk\s+(\d+)\]", raw_text, re.IGNORECASE)
                    if matches:
                        for m_str in matches:
                            n_val = int(m_str)
                            if n_val in kb_chunks_by_n and n_val not in used_chunks:
                                used_chunks.append(n_val)

            if not used_chunks:
                citations = []
            else:
                citations = [
                    f"{kb_chunks_by_n[u]['title']} ({kb_chunks_by_n[u].get('document_id')})" if kb_chunks_by_n[u].get('document_id') else kb_chunks_by_n[u]['title']
                    for u in used_chunks
                    if u in kb_chunks_by_n
                ]

            if pending_action_data:
                final_answer = "I've prepared this change. Press Confirm on the card to save it, or Cancel to discard it. Nothing is saved until you press Confirm."

            return {
                "content": final_answer,
                "citations": citations,
                "tool_invocations": tool_invocations,
                "pending_action": pending_action_data,
                "provider": "groq",
                "model": used_model,
                "status": "awaiting_confirmation" if pending_action_data else "success",
                "found": found,
                "used": used_chunks
            }

        except Exception as e:
            if isinstance(e, ProviderUnavailable):
                raise
            env = getattr(settings, "ENV", "").lower()
            llm_prov = getattr(settings, "LLM_PROVIDER", "").lower()
            is_mock_allowed = (
                env == "test"
                or os.environ.get("ENV", "").lower() == "test"
                or os.environ.get("PYTEST_CURRENT_TEST") is not None
                or llm_prov == "mock"
            )
            if is_mock_allowed:
                logger.warning(f"Groq API invocation failed ({e}), falling back to mock provider in test/mock mode.")
                res = self.fallback.generate_response(query, chat_history, user_context, user=user, db=db)
                res["provider"] = "mock"
                res["model"] = "deterministic-mock"
                return res
            raise ProviderUnavailable("The assistant is busy, please try again in a minute") from e


def get_ai_provider() -> BaseAIProvider:
    import sys
    provider = settings.LLM_PROVIDER.lower().strip()
    llm_key = (settings.LLM_API_KEY or "").strip()
    groq_key = getattr(settings, "GROQ_API_KEY", "").strip() or llm_key
    gemini_key = getattr(settings, "GEMINI_API_KEY", "").strip() or llm_key
    openrouter_key = getattr(settings, "OPENROUTER_API_KEY", "").strip()

    is_test_env = "pytest" in sys.modules or getattr(settings, "ENV", "").lower() == "test"

    # Explicit policy refusal for Gemini
    if provider == "gemini":
        raise ValueError("GeminiAIProvider is deprecated and refused by get_ai_provider policy. Use groq or gateway.")

    # Explicit mock requested or test environment
    if provider in ["mock", "mock_only"]:
        return MockAIProvider()
    if is_test_env and provider not in ["groq", "gateway", "openrouter"]:
        return MockAIProvider()

    # Safe Gateway provider (Dynamic Multi-Model Failover & Rate Limiting Manager)
    if provider in ["gateway", "auto", "openrouter"] or (openrouter_key and provider not in ["groq", "mock", "mock_only"]):
        from app.ai.gateway import SafeModelGateway
        return SafeModelGateway(timeout_seconds=settings.LLM_TIMEOUT_SECONDS)

    # Groq provider (configured explicitly via LLM_PROVIDER="groq")
    if provider == "groq" and groq_key:
        model_name = getattr(settings, "LLM_MODEL_MAIN", None) or getattr(settings, "LLM_MODEL", None) or "openai/gpt-oss-120b"
        if not model_name or "gemini" in model_name or "qwen" in model_name:
            model_name = "openai/gpt-oss-120b"
        return GroqAIProvider(
            api_key=groq_key,
            model_name=model_name,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS
        )

    # Fallback to Mock only when in test environment or LLM_PROVIDER=mock
    if is_test_env or provider in ["mock", "mock_only"]:
        return MockAIProvider()

    raise ProviderUnavailable("No AI provider available. Set GROQ_API_KEY or configure gateway.")


def get_ai_provider_status() -> Dict[str, Any]:
    provider = get_ai_provider()
    if hasattr(provider, "get_status"):
        return provider.get_status()
    return {
        "provider": "mock",
        "status": "ready",
        "model": "deterministic-mock",
        "ready": True,
        "message": "Deterministic financial calculation engine active (zero external cloud dependencies)."
    }
