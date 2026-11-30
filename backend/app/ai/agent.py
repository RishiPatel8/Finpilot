import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.financial import ChatMessage
from app.models.agent import PendingAction, PendingClarification
from app.ai.intent_parser import AgentIntentParser
from app.ai.action_service import ActionPlanner, ActionExecutor
from app.ai.clarification_service import ClarificationService
from app.ai.memory import ConversationMemoryService
from app.ai.financial_context import FinancialContextService
from app.ai.adapter import get_ai_provider
from app.ai.tools import AVAILABLE_TOOLS
from app.schemas.agent import (
    ParsedIntent,
    PendingActionResponse,
    PendingActionPreview,
    ActionConfirmResponse,
    ActionCancelResponse,
)

logger = logging.getLogger("finpilot.ai.agent")


def _format_inr(val: float) -> str:
    s = f"{val:.2f}"
    int_part, dec_part = s.split(".")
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
    return f"{formatted_int}.{dec_part}"


class FinancialAgent:
    """
    Autonomous Context-Aware AI CFO Agent:
    - Analyzes full financial context across all supported domains.
    - Resolves contextual memory, past decisions, and pronoun references.
    - Dispatches read-only analysis to deterministic engines and RAG statutory retrieval.
    - Prepares validated pending write actions and requests explicit user confirmation.
    - Resolves active clarifications persistently across HTTP requests.
    - Never modifies the database without verified user authorization.
    """

    @classmethod
    def process_message(
        cls,
        message: str,
        user: Optional[User],
        db: Session,
        page_context: Optional[Dict[str, Any]] = None,
        conversation_id: str = "default",
        channel: str = "web",
        clarification_id: Optional[str] = None,
        option_id: Optional[str] = None,
        chat_history: Optional[List[Dict[str, str]]] = None
    ) -> Dict[str, Any]:
        msg_clean = message.strip()
        msg_lower = msg_clean.lower()
        now = datetime.now(timezone.utc)

        # Retrieve recent history (from DB if user is logged in, blended with client chat_history)
        recent_history = ConversationMemoryService.get_recent_messages(
            user=user,
            db=db,
            limit=8,
            conversation_id=conversation_id
        )
        if not recent_history and chat_history:
            recent_history = [
                {
                    "role": "assistant" if (t.get("role") or t.get("sender")) == "assistant" else "user",
                    "sender": t.get("sender") or ("assistant" if t.get("role") == "assistant" else "user"),
                    "content": t.get("content", "")
                }
                for t in chat_history
            ]

        # -------------------------------------------------------------
        # STEP 1: Persistent Clarification Resolution (User- and Conversation-Scoped)
        # -------------------------------------------------------------
        if user:
            active_clarification = None
            if clarification_id:
                # Find specified clarification strictly scoped to user and conversation
                active_clarification = db.query(PendingClarification).filter(
                    PendingClarification.id == clarification_id,
                    PendingClarification.user_id == user.id,
                    PendingClarification.conversation_id == conversation_id
                ).first()
            else:
                # Retrieve active clarification for this user and conversation
                active_clarification = ClarificationService.get_active_clarification(
                    user_id=user.id,
                    conversation_id=conversation_id,
                    db=db
                )

            if active_clarification:
                # Verify expiration
                exp = active_clarification.expires_at
                if exp.tzinfo is None:
                    exp = exp.replace(tzinfo=timezone.utc)

                if now > exp or active_clarification.status == "expired":
                    active_clarification.status = "expired"
                    db.commit()
                    return {
                        "content": (
                            "This clarification has expired (clarifications are active for 15 minutes). "
                            "Please repeat what you would like to record or analyze."
                        ),
                        "citations": ["FinPilot Disambiguation Protocol"],
                        "tool_invocations": [],
                        "pending_action": None,
                        "clarification": None,
                        "status": "clarification_expired"
                    }

                # Check if user cancelled clarification
                if msg_lower in ["cancel", "cancel.", "nevermind", "abort", "no"]:
                    ClarificationService.cancel_clarification(active_clarification, db)
                    return {
                        "content": "Clarification has been cancelled. No changes were made to your financial records.",
                        "citations": ["FinPilot Disambiguation Protocol"],
                        "tool_invocations": [],
                        "pending_action": None,
                        "clarification": None,
                        "status": "cancelled"
                    }

                # Attempt to match option by ID, number ('1', '1. update it'), or text
                matched_opt = ClarificationService.match_option(
                    clarification=active_clarification,
                    message=msg_clean,
                    option_id=option_id
                )

                if matched_opt:
                    ClarificationService.resolve_clarification(active_clarification, matched_opt, db)

                    action_type = matched_opt.get("action_type", "create_debt")
                    target_entity = matched_opt.get("target_entity", "liability")
                    parameters = dict(matched_opt.get("parameters", {}))

                    # Inject extracted amount if missing in parameters
                    if active_clarification.extracted_amount:
                        amt = float(active_clarification.extracted_amount)
                        if action_type == "create_debt":
                            if parameters.get("principal", 0) == 0:
                                parameters["principal"] = amt
                            if parameters.get("monthly_emi", 0) == 0:
                                parameters["monthly_emi"] = amt
                        elif action_type == "create_transaction":
                            if parameters.get("amount", 0) == 0:
                                parameters["amount"] = amt

                    # Stage the persistent PendingAction
                    pending = ActionPlanner.create_pending_action(
                        user=user,
                        action_type=action_type,
                        target_entity=target_entity,
                        parameters=parameters,
                        db=db,
                        channel=channel
                    )

                    prev = pending.preview
                    items_str = "\n".join([f"- **{it['label']}**: {it['value']}" for it in prev.get("items", [])])
                    review_message = (
                        f"### Action Proposal: {prev.get('title', action_type)}\n\n"
                        f"{prev.get('summary', '')}\n\n"
                        f"**Review Details**:\n"
                        f"{items_str}\n\n"
                        f"> [!IMPORTANT]\n"
                        f"> {prev.get('disclaimer', '')}\n\n"
                        f"This action is prepared and awaiting your confirmation. Would you like me to confirm and execute this change, or cancel? Please review the details and click the **Confirm** button on the card above to execute this change, or click Cancel."
                    )

                    return {
                        "content": review_message,
                        "citations": ["FinPilot Safe Financial Execution Protocol"],
                        "tool_invocations": [{
                            "tool": "action_planner",
                            "summary": f"Staged {action_type} action awaiting confirmation (ID: {pending.id[:8]}...)"
                        }],
                        "pending_action": {
                            "id": pending.id,
                            "action_type": pending.action_type,
                            "target_entity": pending.target_entity,
                            "status": pending.status,
                            "parameters": pending.parameters,
                            "preview": pending.preview,
                            "expires_at": pending.expires_at.isoformat()
                        },
                        "clarification": None,
                        "status": "awaiting_confirmation"
                    }

        # -------------------------------------------------------------
        # STEP 2: Direct Action Confirmation or Cancellation ("Confirm" / "Cancel")
        # -------------------------------------------------------------
        if user:
            # Check for active pending action awaiting authorization
            active_pending = db.query(PendingAction).filter(
                PendingAction.user_id == user.id,
                PendingAction.status == "awaiting_confirmation",
                PendingAction.expires_at > now
            ).order_by(PendingAction.created_at.desc()).first()

            if active_pending:
                import re
                last_asst_content = ""
                for h in reversed(recent_history):
                    if (h.get("role") or h.get("sender")) == "assistant":
                        last_asst_content = h.get("content", "")
                        break
                is_prior_action_proposal = ("Action Proposal:" in last_asst_content or "confirm and execute this change" in last_asst_content or "awaiting your confirmation" in last_asst_content)

                informal_affirmations = ["ok", "okay", "sure", "yep", "yeah", "yes", "y"]
                if (not recent_history or is_prior_action_proposal) and any(re.search(rf"\b{re.escape(w)}\b", msg_lower) for w in informal_affirmations) and not any(re.search(rf"\b{re.escape(w)}\b", msg_lower) for w in ["confirm", "execute", "approve"]):
                    return {
                        "content": (
                            "⚠️ **Button Confirmation Required**\n\n"
                            "To prevent unintended modifications to your financial records, FinPilot requires all write actions "
                            "to be confirmed via the explicit **Confirm & Execute** button on the proposed action card above.\n\n"
                            "Typing conversational phrases like *'yes'*, *'ok'*, or *'sure'* does not authorize database modifications. Please click the **Confirm** button on the proposal card to execute this action, or click Cancel."
                        ),
                        "citations": ["FinPilot Safe Financial Execution Protocol"],
                        "tool_invocations": [{
                            "tool": "safe_write_guard",
                            "summary": f"Blocked conversational execution via '{msg_clean}'. Button click required."
                        }],
                        "pending_action": {
                            "id": active_pending.id,
                            "action_type": active_pending.action_type,
                            "target_entity": active_pending.target_entity,
                            "status": "awaiting_confirmation",
                            "parameters": active_pending.parameters,
                            "preview": active_pending.preview,
                            "expires_at": active_pending.expires_at.isoformat()
                        },
                        "clarification": None,
                        "status": "awaiting_confirmation"
                    }

                confirm_indicators = [
                    "confirm", "proceed", "execute", "create", "create it", "approve",
                    "save", "save it", "record it", "confirm the creation", "confirm creation",
                    "create debt", "create the debt", "confirm and execute", "please confirm", "confirm please"
                ]
                has_negative = any(neg in msg_lower for neg in ["don't", "dont", "do not", "cancel", "no", "nevermind", "abort", "stop", "reject"])
                is_confirm = (
                    any(re.search(rf"\b{re.escape(w)}\b", msg_lower) for w in confirm_indicators)
                    and not has_negative
                )

                if is_confirm:
                    res = ActionExecutor.confirm_and_execute(
                        action_id=active_pending.id,
                        user=user,
                        db=db
                    )
                    record_details = ""
                    if res.status == "succeeded" and res.result:
                        items = [f"- **{k.replace('_', ' ').title()}**: {v}" for k, v in res.result.items() if k != "entity"]
                        if items:
                            record_details = "\n\n**Persisted Record Details**:\n" + "\n".join(items)

                    return {
                        "content": f"### Action Confirmed & Verified\n\n{res.message}{record_details}",
                        "citations": ["FinPilot Safe Financial Execution Protocol"],
                        "tool_invocations": [{
                            "tool": "action_executor",
                            "summary": f"Executed action {active_pending.id[:8]} ({active_pending.action_type}) with database verification."
                        }],
                        "pending_action": {
                            "id": active_pending.id,
                            "action_type": active_pending.action_type,
                            "target_entity": active_pending.target_entity,
                            "status": res.status,
                            "parameters": active_pending.parameters,
                            "preview": active_pending.preview,
                            "execution_result": res.result,
                            "expires_at": active_pending.expires_at.isoformat()
                        },
                        "clarification": None,
                        "status": res.status
                    }

                cancel_indicators = ["cancel", "abort", "nevermind", "dont", "don't", "do not", "stop", "reject"]
                is_cancel = any(re.search(rf"\b{re.escape(w)}\b", msg_lower) for w in cancel_indicators) or msg_lower in ["no", "no.", "n"]
                if is_cancel:
                    res = ActionExecutor.cancel_action(
                        action_id=active_pending.id,
                        user=user,
                        db=db
                    )
                    return {
                        "content": "Proposed action has been safely cancelled. No changes were made to your records.",
                        "citations": ["FinPilot Safe Financial Execution Protocol"],
                        "tool_invocations": [{
                            "tool": "action_executor",
                            "summary": f"Safely cancelled pending action {active_pending.id[:8]}"
                        }],
                        "pending_action": {
                            "id": active_pending.id,
                            "action_type": active_pending.action_type,
                            "target_entity": active_pending.target_entity,
                            "status": "cancelled",
                            "parameters": active_pending.parameters,
                            "preview": active_pending.preview,
                            "expires_at": active_pending.expires_at.isoformat()
                        },
                        "clarification": None,
                        "status": "cancelled"
                    }

        # -------------------------------------------------------------
        # STEP 3: Retrieve Conversation Memory and Context
        # -------------------------------------------------------------
        full_context = FinancialContextService.get_complete_financial_context(
            user=user,
            db=db,
            page_context=page_context
        )
        full_context["conversation_id"] = conversation_id

        # -------------------------------------------------------------
        # STEP 4: Contextual Query Resolution & LLM Tool Calling
        # -------------------------------------------------------------
        resolved_query = ConversationMemoryService.resolve_contextual_query(msg_clean, recent_history)
        if resolved_query != msg_clean:
            logger.info(f"Contextually resolved follow-up '{msg_clean}' -> '{resolved_query}'")

        provider = get_ai_provider()
        res = provider.generate_response(
            query=resolved_query,
            chat_history=recent_history,
            user_context=full_context,
            user=user,
            db=db
        )

        pending_action_data = res.get("pending_action")
        # Extract pending action if staged during tool calling
        if not pending_action_data:
            for inv in res.get("tool_invocations", []):
                if isinstance(inv, dict) and inv.get("pending_action"):
                    pending_action_data = inv.get("pending_action")
                    break

        status_val = res.get("status", "success")
        if pending_action_data and status_val == "success":
            status_val = "awaiting_confirmation"

        return {
            "content": res.get("content", ""),
            "citations": res.get("citations", []),
            "tool_invocations": res.get("tool_invocations", []),
            "pending_action": pending_action_data,
            "clarification": res.get("clarification"),
            "status": status_val,
            "provider": res.get("provider", "mock"),
            "model": res.get("model", "deterministic-mock")
        }
