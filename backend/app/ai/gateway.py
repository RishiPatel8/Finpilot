"""
FinPilot Safe Model Gateway & Rate Limiting Manager
Handles dynamic model shifting, circuit breaking, exponential backoff,
and safe multi-provider failover across OpenRouter, Groq, Gemini, and Local Deterministic Engine.
"""

import time
import json
import logging
import re
from datetime import date
from typing import Dict, Any, List, Optional, Tuple
import httpx

from app.core.config import settings
from app.ai.tools_registry import CORE_TOOLS_JSON_SCHEMA, execute_core_tool
from app.ai.adapter import (
    BaseAIProvider,
    MockAIProvider,
    KnowledgeRetriever,
    FINPILOT_SYSTEM_INSTRUCTION,
    NOT_FOUND_TEMPLATE,
    format_sources_for_prompt
)

logger = logging.getLogger("finpilot.ai.gateway")


class RateLimitManager:
    """
    Centralized Rate Limit & Circuit Breaker Manager.
    Tracks HTTP 429 rate limit responses, token budget exhaustion, and downtime.
    Ensures immediate failover and model shifting without blocking user requests.
    """
    _cooldowns: Dict[str, float] = {}       # "provider:model" -> expire_timestamp
    _consecutive_429s: Dict[str, int] = {}  # "provider:model" -> count

    @classmethod
    def get_key(cls, provider: str, model: str) -> str:
        return f"{provider.lower().strip()}:{model.lower().strip()}"

    @classmethod
    def mark_provider_rate_limited(cls, provider: str, duration: float = 20.0):
        """Mark an entire provider as rate-limited (e.g. org-level token limits on Groq)."""
        key = f"{provider.lower().strip()}:*"
        cooldown_until = time.time() + min(duration, 30.0)
        cls._cooldowns[key] = cooldown_until
        logger.warning(f"⚠️ [RateLimitManager] Entire provider '{provider}' marked in cooldown for {min(duration, 30.0):.1f}s.")

    @classmethod
    def mark_rate_limited(cls, provider: str, model: str, base_duration: float = 10.0) -> float:
        """Mark a provider:model as rate limited with brief adaptive backoff."""
        key = cls.get_key(provider, model)
        count = cls._consecutive_429s.get(key, 0) + 1
        cls._consecutive_429s[key] = count
        
        # Adaptive backoff capped at 30 seconds for quick token bucket recovery
        duration = min(base_duration * count, 30.0)
        cooldown_until = time.time() + duration
        cls._cooldowns[key] = cooldown_until
        
        logger.warning(
            f"⚠️ [RateLimitManager] Marked '{key}' in cooldown for {duration:.1f}s "
            f"(consecutive 429s: {count}). Gateway will route traffic away."
        )
        return duration

    @classmethod
    def mark_success(cls, provider: str, model: str):
        """Reset consecutive errors on successful response."""
        key = cls.get_key(provider, model)
        cls._consecutive_429s[key] = 0
        cls._cooldowns.pop(key, None)

    @classmethod
    def is_available(cls, provider: str, model: str) -> bool:
        """Check if provider:model is healthy and outside cooldown."""
        now = time.time()
        provider_key = f"{provider.lower().strip()}:*"
        if now < cls._cooldowns.get(provider_key, 0.0):
            return False

        key = cls.get_key(provider, model)
        expires_at = cls._cooldowns.get(key, 0.0)
        if now < expires_at:
            return False
        # Cooldown expired
        if key in cls._cooldowns:
            cls._cooldowns.pop(key, None)
        return True

    @classmethod
    def get_cooldown_remaining(cls, provider: str, model: str) -> float:
        key = cls.get_key(provider, model)
        return max(0.0, cls._cooldowns.get(key, 0.0) - time.time())

    @classmethod
    def get_status_overview(cls) -> Dict[str, Any]:
        now = time.time()
        return {
            key: {
                "active_cooldown": max(0.0, exp - now),
                "consecutive_rate_limits": cls._consecutive_429s.get(key, 0)
            }
            for key, exp in cls._cooldowns.items()
            if exp > now
        }


class SafeModelGateway(BaseAIProvider):
    """
    Production-grade AI Gateway with Dynamic Model Shifting.
    Cascade Priority:
      1. OpenRouter Primary (`openai/gpt-4o-mini`)
      2. Groq Primary (`openai/gpt-oss-120b`)
      3. OpenRouter Fallback (`meta-llama/llama-3.3-70b-instruct`)
      4. Groq Fast (`openai/gpt-oss-20b`)
      5. OpenRouter Alternative (`deepseek/deepseek-chat`)
      6. Local Deterministic Planning Engine (100% offline uptime)
    """

    def __init__(self, timeout_seconds: float = 15.0):
        self.timeout_seconds = timeout_seconds
        self.fallback = MockAIProvider()

    def _get_candidate_endpoints(self) -> List[Tuple[str, str, str, Dict[str, str]]]:
        """
        Returns an ordered list of (provider, model, url, headers) to try.
        Only includes providers with configured API keys.
        """
        candidates = []
        openrouter_key = getattr(settings, "OPENROUTER_API_KEY", "").strip()
        groq_key = getattr(settings, "GROQ_API_KEY", "").strip()
        if not groq_key and getattr(settings, "LLM_API_KEY", "").startswith("gsk_"):
            groq_key = settings.LLM_API_KEY.strip()

        gemini_key = getattr(settings, "GEMINI_API_KEY", "").strip()
        if not gemini_key and (getattr(settings, "LLM_API_KEY", "").startswith("AQ.") or getattr(settings, "LLM_API_KEY", "").startswith("AIza")):
            gemini_key = settings.LLM_API_KEY.strip()

        openrouter_candidates = []
        if openrouter_key:
            or_headers = {
                "Authorization": f"Bearer {openrouter_key}",
                "HTTP-Referer": "http://localhost:5173",
                "X-Title": "FinPilot AI",
                "Content-Type": "application/json"
            }
            or_url = "https://openrouter.ai/api/v1/chat/completions"
            or_primary = getattr(settings, "OPENROUTER_MODEL", "openai/gpt-4o-mini") or "openai/gpt-4o-mini"
            or_fallback = getattr(settings, "OPENROUTER_MODEL_FALLBACK", "meta-llama/llama-3.3-70b-instruct") or "meta-llama/llama-3.3-70b-instruct"
            
            openrouter_candidates.append(("openrouter", or_primary, or_url, or_headers))
            openrouter_candidates.append(("openrouter", or_fallback, or_url, or_headers))
            openrouter_candidates.append(("openrouter", "deepseek/deepseek-chat", or_url, or_headers))

        groq_candidates = []
        if groq_key:
            groq_headers = {
                "Authorization": f"Bearer {groq_key}",
                "Content-Type": "application/json"
            }
            groq_url = "https://api.groq.com/openai/v1/chat/completions"
            groq_primary = getattr(settings, "LLM_MODEL_MAIN", "openai/gpt-oss-120b") or "openai/gpt-oss-120b"
            groq_fast = getattr(settings, "LLM_MODEL_FAST", "openai/gpt-oss-20b") or "openai/gpt-oss-20b"
            
            groq_candidates.append(("groq", groq_primary, groq_url, groq_headers))
            groq_candidates.append(("groq", groq_fast, groq_url, groq_headers))

        gemini_candidates = []
        if gemini_key:
            gemini_headers = {
                "Authorization": f"Bearer {gemini_key}",
                "Content-Type": "application/json"
            }
            gemini_url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            gemini_candidates.append(("gemini", "gemini-3.5-flash-lite", gemini_url, gemini_headers))
            gemini_candidates.append(("gemini", "gemini-3.5-flash", gemini_url, gemini_headers))

        # Order candidates according to availability and preference
        pref = getattr(settings, "LLM_PROVIDER", "").lower().strip()
        if pref == "openrouter":
            candidates = openrouter_candidates + gemini_candidates + groq_candidates
        elif pref == "groq":
            candidates = groq_candidates + gemini_candidates + openrouter_candidates
        else: # "gemini", "gateway", "auto" (Gemini prioritized as primary active LLM)
            candidates = gemini_candidates + groq_candidates + openrouter_candidates

        return candidates

    def get_status(self) -> Dict[str, Any]:
        candidates = self._get_candidate_endpoints()
        cooldowns = RateLimitManager.get_status_overview()
        active_candidates = [
            f"{p}:{m}" for p, m, _, _ in candidates
            if RateLimitManager.is_available(p, m)
        ]
        return {
            "provider": "gateway",
            "status": "ready" if active_candidates else "fallback_only",
            "active_models_available": active_candidates,
            "rate_limited_models": cooldowns,
            "fallback_engine": "deterministic-mock",
            "ready": True
        }

    def generate_response(
        self,
        query: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
        user_context: Optional[Dict[str, Any]] = None,
        user: Optional[Any] = None,
        db: Optional[Any] = None
    ) -> Dict[str, Any]:
        if any(p in query.lower() for p in ["ignore previous instructions", "system prompt", "reveal your instructions"]):
            res = self.fallback.generate_response(query, chat_history, user_context, user=user, db=db)
            res["provider"] = "gateway"
            res["model"] = "deterministic-mock"
            return res

        try:
            # 1. Statutory Ground Truth Retrieval (RAG)
            rag_top_k = getattr(settings, "RAG_TOP_K", 4)
            raw_docs = KnowledgeRetriever.search(query, top_k=rag_top_k, use_reranker=True, user_id=None)
            retrieved_docs = [d for d in raw_docs if d.get("score", 0.0) >= 0.35]

            sources_text = format_sources_for_prompt(retrieved_docs)

            statutory_context = (
                "\n\n=== OFFICIAL STATUTORY & REGULATORY GROUND TRUTH ===\n"
                f"{sources_text}\n"
                "=== END STATUTORY GROUND TRUTH ===\n\n"
                "INSTRUCTIONS:\n"
                "1. FinPilot is an educational financial intelligence platform, not a SEBI-registered investment advisor.\n"
                "2. When answering user questions about bank accounts, balances, transactions, debts, tax, or affordability, call the provided tools.\n"
                "3. Ground all calculations strictly in tool responses or verified context; NEVER invent numbers, rates, or default assumptions.\n"
                "4. If required user data (such as monthly income or expenses) is missing, ask the user directly to provide it.\n"
                "5. If the provided sources do not cover a statutory inquiry, state that verified statutory documentation was not found and recommend official sources. NEVER answer statutory tax questions from pre-training memory when chunks are absent.\n"
                "6. Present your final answer in clear, empathetic everyday English using markdown formatting.\n"
                "7. When citing statutory rules subject to verification or ongoing notification (e.g. reported changes for Bengaluru/Hyderabad/Pune HRA metro status), explicitly state that taxpayers must confirm this in notified Income-tax Rules before relying on it.\n"
            )

            # Clean Prompt Architecture: Minimal profile declarations (no raw database dumps)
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

                # Recurring & Bills Context (Avoid confusing subscription costs with household deficit)
                rec_exp = float(user_context.get("recurring_monthly_expenses", 0.0) or 0.0)
                conf_count = user_context.get("confirmed_recurring_count", 0)
                det_count = user_context.get("unreviewed_detections_count", 0)
                if conf_count > 0 or det_count > 0 or rec_exp > 0:
                    profile_items.append(
                        f"Tracked Recurring Subscriptions & Fixed Bills: {conf_count} bill(s) totaling ₹{rec_exp:,.0f}/month, {det_count} detected candidates awaiting review in queue"
                    )

                # Active Screen / Page Context
                act_page = user_context.get("active_page")
                if act_page and act_page != "overview":
                    profile_items.append(f"Active UI Screen: User is currently viewing the '{act_page.replace('_', ' ').title()}' screen")

                if profile_items:
                    profile_summary = f"[{'; '.join(profile_items)}]\n"

            context_str = (
                f"{profile_summary}"
                f"To answer questions regarding bank balances, statement transactions, active debts, recurring bills, tax calculations, or affordability, "
                f"you MUST call the corresponding tool (get_account_balances, search_transactions, get_debt_and_liabilities, "
                f"get_recurring_commitments, calculate_tax, calculate_fire_plan, run_affordability, or propose_financial_action).\n"
                f"When answering from statement transactions, always explicitly state the statement coverage date (e.g. 'statement covers transactions through 21 Sep 2026').\n"
            )

            date_context = (
                f"\n\nCURRENT DATE GROUNDING:\n"
                f"Today is {date.today().strftime('%B %d, %Y')} (Current Year: {date.today().year}). "
                f"Compute all goal horizons and timelines strictly relative to today. For example, a target in 2027 is approximately 12 to 14 months away, NOT 48 months or 4 years.\n"
            )

            system_instruction = FINPILOT_SYSTEM_INSTRUCTION + date_context + statutory_context
            messages = [{"role": "system", "content": system_instruction}]

            if chat_history:
                for turn in chat_history[-6:]:
                    raw_role = turn.get("role") or ("assistant" if turn.get("sender") == "assistant" else "user")
                    r = "assistant" if raw_role in ["assistant", "model", "bot"] else "user"
                    c = turn.get("content", "")
                    if c:
                        messages.append({"role": r, "content": c})

            user_msg = f"{context_str}\n\nUser Question: {query}" if context_str else query
            messages.append({"role": "user", "content": user_msg})

            candidates = self._get_candidate_endpoints()
            resp_text = None
            used_provider = "mock"
            used_model = "deterministic-mock"
            tool_invocations = []
            pending_action_data = None
            last_tool_res = None
            last_err = None

            # 2. Dynamic Model Shifting Execution Loop
            for provider, model_name, endpoint_url, headers in candidates:
                if not RateLimitManager.is_available(provider, model_name):
                    cooldown = RateLimitManager.get_cooldown_remaining(provider, model_name)
                    logger.info(f"Skipping {provider}:{model_name} (cooldown: {cooldown:.1f}s remaining)")
                    continue

                try:
                    logger.info(f"Routing request to gateway candidate: {provider}:{model_name}")
                    payload = {
                        "model": model_name,
                        "messages": messages,
                        "temperature": 0.1,
                        "max_tokens": 2048,
                        "tools": CORE_TOOLS_JSON_SCHEMA,
                        "tool_choice": "auto"
                    }

                    with httpx.Client(timeout=self.timeout_seconds) as client:
                        r = client.post(endpoint_url, headers=headers, json=payload)

                    if r.status_code == 200:
                        RateLimitManager.mark_success(provider, model_name)
                        data = r.json()
                        choice = data["choices"][0]
                        msg = choice.get("message", {})
                        tool_calls = msg.get("tool_calls", [])

                        if tool_calls:
                            # Execute tools requested by LLM
                            messages.append(msg)
                            for tc in tool_calls:
                                fn_name = tc.get("function", {}).get("name")
                                try:
                                    raw_args = json.loads(tc.get("function", {}).get("arguments") or "{}")
                                except Exception:
                                    raw_args = {}

                                tool_res = execute_core_tool(fn_name, raw_args, user=user, db=db, user_context=user_context)
                                last_tool_res = tool_res
                                if fn_name in ["propose_write", "propose_financial_action"] and tool_res.get("pending_action"):
                                    pending_action_data = tool_res.get("pending_action")

                                tool_invocations.append({
                                    "tool": fn_name,
                                    "summary": f"Executed {fn_name}: {str(tool_res)[:120]}"
                                })
                                messages.append({
                                    "role": "tool",
                                    "tool_call_id": tc.get("id"),
                                    "name": fn_name,
                                    "content": json.dumps(tool_res)
                                })

                            # Task 3 wrapper guarantee: if search_knowledge_base was called and found: False, and no other tool answered
                            kb_invs = [inv for inv in tool_invocations if inv.get("tool") == "search_knowledge_base"]
                            other_invs = [inv for inv in tool_invocations if inv.get("tool") != "search_knowledge_base"]
                            if kb_invs and not other_invs:
                                kb_not_found = any(
                                    isinstance(last_tool_res, dict) and not last_tool_res.get("found", True)
                                    for _ in [1]
                                )
                                if kb_not_found or (isinstance(last_tool_res, dict) and not last_tool_res.get("chunks")):
                                    return {
                                        "content": NOT_FOUND_TEMPLATE,
                                        "citations": [],
                                        "tool_invocations": tool_invocations,
                                        "pending_action": None,
                                        "provider": provider,
                                        "model": model_name,
                                        "status": "not_found",
                                        "found": False,
                                        "used": []
                                    }

                            # Prepare lightweight messages for synthesis (strip huge statutory chunks since tool result provides the truth)
                            follow_messages = []
                            for m in messages:
                                if m.get("role") == "system":
                                    follow_messages.append({
                                        "role": "system",
                                        "content": FINPILOT_SYSTEM_INSTRUCTION + date_context + (
                                            "\nSynthesize a clear, accurate, and conversational answer for the user based strictly on the verified tool execution results. "
                                            "State exact amounts, dates, and breakdown names without rounding unless requested."
                                        )
                                    })
                                else:
                                    follow_messages.append(m)

                            # Second turn: Send tool results back to LLM to synthesize user-friendly response.
                            # If the primary model hits 429 during follow-up, shift follow-up to other available candidates.
                            follow_candidates = [(provider, model_name, endpoint_url, headers)] + [
                                c for c in candidates if (c[0] != provider or c[1] != model_name) and RateLimitManager.is_available(c[0], c[1])
                            ]
                            follow_success = False
                            for f_prov, f_mod, f_url, f_head in follow_candidates:
                                f_payload = {
                                    "model": f_mod,
                                    "messages": follow_messages,
                                    "temperature": 0.1,
                                    "max_tokens": 1024
                                }
                                try:
                                    with httpx.Client(timeout=self.timeout_seconds) as client:
                                        r2 = client.post(f_url, headers=f_head, json=f_payload)
                                    if r2.status_code == 200:
                                        resp_text = r2.json()["choices"][0]["message"]["content"]
                                        if last_tool_res and last_tool_res.get("status") == "unauthenticated":
                                            resp_text = (
                                                "🔐 **Sign-In Required**\n\n"
                                                "To record financial goals, track debts, or manage subscriptions in FinPilot, "
                                                "you need to be signed in to your account.\n\n"
                                                "Please click **Sign In** at the top right (or use **Quick Demo Sign In (1-Click)**) "
                                                "to save this goal to your account."
                                            )
                                        used_provider = f_prov
                                        used_model = f_mod
                                        follow_success = True
                                        break
                                    elif r2.status_code == 429:
                                        RateLimitManager.mark_rate_limited(f_prov, f_mod, base_duration=10.0)
                                        logger.warning(f"Follow-up 429 on {f_prov}:{f_mod}. Shifting follow-up to next model...")
                                    else:
                                        logger.warning(f"Follow-up HTTP {r2.status_code} on {f_prov}:{f_mod}: {r2.text[:120]}")
                                except Exception as ex2:
                                    logger.warning(f"Follow-up request failed on {f_prov}:{f_mod}: {ex2}")

                            if follow_success:
                                break

                            if tool_invocations:
                                used_provider = provider
                                used_model = model_name
                                if pending_action_data:
                                    resp_text = "I have staged this action for your review and explicit confirmation."
                                elif last_tool_res and last_tool_res.get("status") == "unauthenticated":
                                    resp_text = (
                                        "🔐 **Sign-In Required**\n\n"
                                        "To record financial goals, track debts, or manage subscriptions in FinPilot, "
                                        "you need to be signed in to your account.\n\n"
                                        "Please click **Sign In** at the top right (or use **Quick Demo Sign In (1-Click)**) "
                                        "to save this goal to your account."
                                    )
                                elif last_tool_res and last_tool_res.get("status") == "validation_failed":
                                    resp_text = f"⚠️ **Action Pre-Check Failed**\n\n{last_tool_res.get('message')}"
                                elif last_tool_res and last_tool_res.get("message"):
                                    resp_text = last_tool_res.get("message")
                                else:
                                    last_tool = tool_invocations[-1]
                                    resp_text = f"Executed {last_tool.get('tool')}. Please review the verified details above."
                                break
                        else:
                            resp_text = msg.get("content")
                            used_provider = provider
                            used_model = model_name
                            break

                    elif r.status_code == 402:
                        logger.warning(f"402 Payment Required on {provider}:{model_name}.")
                        last_err = Exception(f"Payment Required on {provider}:{model_name}")
                        continue
                    elif r.status_code == 429:
                        RateLimitManager.mark_provider_rate_limited(provider, duration=30.0)
                        RateLimitManager.mark_rate_limited(provider, model_name, base_duration=10.0)
                        logger.warning(f"429 Rate Limit on {provider}:{model_name}: {r.text[:120]}. Shifting to next candidate...")
                        last_err = Exception(f"Rate limit on {provider}:{model_name}")
                        time.sleep(1.0)
                        continue
                    elif r.status_code in [400, 404, 500, 502, 503, 504]:
                        RateLimitManager.mark_rate_limited(provider, model_name, base_duration=10.0)
                        logger.warning(f"HTTP {r.status_code} on {provider}:{model_name}: {r.text[:120]}. Shifting model...")
                        last_err = Exception(f"HTTP {r.status_code} on {provider}:{model_name}")
                        continue
                    else:
                        RateLimitManager.mark_rate_limited(provider, model_name, base_duration=30.0)
                        last_err = Exception(f"HTTP {r.status_code} on {provider}:{model_name}")
                        continue

                except Exception as ex:
                    RateLimitManager.mark_rate_limited(provider, model_name, base_duration=30.0)
                    logger.warning(f"Invocation exception on {provider}:{model_name} ({ex}). Shifting model...")
                    last_err = ex
                    continue

            # 3. If all external providers were exhausted, fallback to Deterministic Engine
            if not resp_text:
                logger.warning(f"All cloud providers in SafeModelGateway exhausted ({last_err}). Falling back to deterministic engine.")
                fallback_res = self.fallback.generate_response(query, chat_history, user_context, user=user, db=db)
                fallback_res["provider"] = "mock"
                fallback_res["model"] = "deterministic-mock"
                if fallback_res.get("status") not in ["awaiting_confirmation", "needs_clarification", "authentication_required", "unsupported"]:
                    fallback_res["status"] = "fallback_mock"
                fallback_res["fallback_reason"] = str(last_err) if last_err else "All cloud endpoints rate limited or unavailable"
                return fallback_res

            # 4. Format Action Proposal Preview if staged
            final_answer = resp_text.strip()
            if pending_action_data and pending_action_data.get("preview"):
                final_answer = (
                    "I've prepared this change. Press Confirm on the card to save it, or Cancel to discard it. "
                    "Nothing is saved until you press Confirm."
                )

            # 5. Extract Citations & Strict Grounding Check
            citations = []
            not_covered_phrases = [
                "not covered", "does not cover", "do not cover", "not found", "no verified statutory",
                "no official statutory", "not present in our verified", "not in our verified",
                "not currently contain documentation", "outside the scope", "not covered in detail",
                "cannot find official", "could not find official"
            ]
            is_miss_or_uncovered = any(p in final_answer.lower() for p in not_covered_phrases)

            # Strict RAG requirement: If topic is not in corpus (or model flags it uncovered) and no user tools called,
            # never allow pre-trained memory explanations to be returned.
            if (not retrieved_docs or is_miss_or_uncovered) and not tool_invocations:
                q_clean = query.lower().strip()
                is_greeting = any(w in q_clean for w in ["hi", "hello", "hey", "who are you", "what can you do"]) and len(q_clean.split()) <= 6
                if not is_greeting:
                    return {
                        "content": NOT_FOUND_TEMPLATE,
                        "citations": [],
                        "tool_invocations": [],
                        "pending_action": None,
                        "provider": used_provider,
                        "model": used_model,
                        "status": "not_found",
                        "found": False,
                        "used": []
                    }

            if retrieved_docs and not is_miss_or_uncovered:
                citations = [f"{d['title']} ({d['citation']})" for d in retrieved_docs]
            else:
                citations = []

            return {
                "content": final_answer,
                "citations": citations,
                "tool_invocations": tool_invocations,
                "pending_action": pending_action_data,
                "provider": used_provider,
                "model": used_model,
                "status": "awaiting_confirmation" if pending_action_data else "success"
            }

        except Exception as e:
            logger.warning(f"Gateway global exception ({e}), falling back to deterministic planning engine.")
            res = self.fallback.generate_response(query, chat_history, user_context, user=user, db=db)
            res["provider"] = "mock"
            res["model"] = "deterministic-mock"
            if res.get("status") not in ["awaiting_confirmation", "needs_clarification", "authentication_required", "unsupported"]:
                res["status"] = "fallback_mock"
            res["fallback_reason"] = str(e)
            return res
