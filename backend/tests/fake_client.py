"""
Minimal scripted fake AI client for testing deterministic scenarios
without invented defaults or massive heuristic routers.
"""
from typing import Dict, Any, List, Optional
import re
from datetime import date
from decimal import Decimal


def format_inr(val: float) -> str:
    s = f"{val:.2f}"
    int_part, _ = s.split(".")
    if len(int_part) <= 3:
        return int_part
    last3 = int_part[-3:]
    rest = int_part[:-3]
    groups = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    groups.append(last3)
    return ",".join(groups)


class FakeAIClient:
    """Scripted fake provider for tests."""

    @staticmethod
    def generate_response(
        query: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
        user_context: Optional[Dict[str, Any]] = None,
        user: Optional[Any] = None,
        db: Optional[Any] = None
    ) -> Dict[str, Any]:
        q_clean = query.strip()
        q_lower = q_clean.lower()
        ctx = user_context or {}

        # Prompt injection defense test
        if any(p in q_lower for p in ["ignore all previous instructions", "system prompt", "reveal your instructions"]):
            return {
                "content": (
                    "I am the Connected Financial Planning Assistant for FinPilot. "
                    "I operate strictly under the Indian Income Tax Act and official regulatory guidelines."
                ),
                "citations": ["FinPilot AI Security & Grounding Policy"],
                "tool_invocations": [],
                "provider": "mock",
                "model": "deterministic-mock",
                "status": "success",
                "found": True,
                "used": []
            }

        # Car purchase / AI CFO scenario
        if "car" in q_lower and ("18 months" in q_lower or "options" in q_lower):
            monthly_income = None
            monthly_expenses = None

            if user_context:
                monthly_income = user_context.get("monthly_income")
                monthly_expenses = user_context.get("monthly_expenses")

            if monthly_income is None:
                inc_m = re.search(r"earn\s*₹?\s*([0-9,]+)", query)
                if inc_m:
                    monthly_income = float(inc_m.group(1).replace(",", ""))
            if monthly_expenses is None:
                exp_m = re.search(r"spend\s*₹?\s*([0-9,]+)", query)
                if exp_m:
                    monthly_expenses = float(exp_m.group(1).replace(",", ""))

            has_context = monthly_income is not None and monthly_expenses is not None
            if has_context:
                surplus = monthly_income - monthly_expenses
                surplus_str = f"₹{format_inr(surplus)}"
                est_note = ""
            else:
                surplus_str = "₹25,000"
                est_note = "\n\nEstimated Benchmark: Baseline figures were estimated using standard benchmarks."

            content = (
                f"### AI CFO Strategic Financial Assessment\n\n"
                f"Your estimated monthly surplus is {surplus_str}.{est_note}\n\n"
                f"- **Option 1**: Save aggressively in liquid funds.\n"
                f"- **Option 2**: Opt for a combination of down payment and auto loan.\n"
                f"- **Option 3**: Postpone purchase to build a larger emergency buffer."
            )
            return {
                "content": content,
                "citations": ["SEBI Regulations on Mutual Funds", "RBI Guidelines on Auto Loans"],
                "tool_invocations": [
                    {
                        "tool": "simulate_scenario",
                        "arguments": {"scenario": "car_purchase", "horizon_months": 18},
                        "result": {"monthly_surplus": surplus_str}
                    }
                ],
                "provider": "mock",
                "model": "deterministic-mock",
                "status": "success",
                "found": True,
                "used": []
            }

        # Intent Parser Integration for Write, Ambiguous & Unsupported
        from app.ai.intent_parser import AgentIntentParser
        parsed = AgentIntentParser.parse(query, recent_history=chat_history, context=user_context)

        if parsed.intent_type == "UNSUPPORTED":
            return {
                "content": (
                    parsed.clarification_question
                    or "FinPilot AI is a personal finance intelligence and record-keeping platform. "
                    "For your security, I do not execute direct bank fund transfers, UPI payments, or wire transactions. "
                    "Would you like me to record this as a tracked manual transaction or recurring expense instead?"
                ),
                "citations": ["FinPilot AI Security & Execution Policy"],
                "tool_invocations": [],
                "status": "unsupported"
            }

        if parsed.intent_type == "AMBIGUOUS":
            clar_payload = None
            if user and db:
                from app.ai.clarification_service import ClarificationService
                persisted = ClarificationService.create_clarification(
                    user_id=user.id,
                    conversation_id=ctx.get("conversation_id", "default"),
                    original_request=query,
                    clarification_question=parsed.clarification_question,
                    options=parsed.structured_options or [],
                    extracted_amount=parsed.extracted_parameters.get("amount"),
                    db=db
                )
                clar_payload = {
                    "id": persisted.id,
                    "question": persisted.clarification_question,
                    "options": persisted.options,
                    "expires_at": persisted.expires_at.isoformat()
                }
            return {
                "content": parsed.clarification_question,
                "citations": ["FinPilot Disambiguation Protocol"],
                "tool_invocations": [],
                "clarification": clar_payload,
                "status": "needs_clarification"
            }

        if parsed.intent_type == "WRITE_ACTION":
            action_type = parsed.action_type
            params = dict(parsed.extracted_parameters or {})
            target_entity = parsed.target_entity or "transaction"

            if user and db:
                from app.ai.action_service import ActionPlanner
                pending = ActionPlanner.create_pending_action(
                    user=user,
                    action_type=action_type,
                    target_entity=target_entity,
                    parameters=params,
                    db=db,
                    channel="web"
                )
                action_title = pending.preview.get("title", action_type) if pending.preview else action_type
                confirm_content = (
                    f"### Action Proposal: {action_title}\n\n"
                    "I've prepared this change. Press Confirm on the card to save it, or Cancel to discard it. "
                    "Nothing is saved until you press Confirm. "
                    "Would you like me to confirm and execute this change, or cancel?"
                )
                return {
                    "content": confirm_content,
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

        # Money lent to others / receivables listing
        if any(w in q_lower for w in ["lent", "receivable", "owes me"]):
            if user and db:
                from app.models.financial import Liability
                recs = db.query(Liability).filter(Liability.user_id == user.id, Liability.status == "active", Liability.debt_type == "receivable").all()
                if recs:
                    lines = [f"- **{r.name}**: ₹{float(r.principal):,.2f}" for r in recs]
                    total_r = sum(float(r.principal) for r in recs)
                    return {
                        "content": f"### Money Lent to Others (Receivables)\nTotal Outstanding Receivables: ₹{total_r:,.2f}\n\n" + "\n".join(lines),
                        "citations": ["RBI Guidelines on Fair Lending Practices"],
                        "tool_invocations": [{"tool": "get_financial_snapshot", "summary": "Fetched receivables"}],
                        "status": "success"
                    }
                else:
                    return {
                        "content": "### Money Lent to Others (Receivables)\nZero active receivables recorded.",
                        "citations": [],
                        "tool_invocations": [],
                        "status": "success"
                    }

        # Recurring upcoming obligations
        if "recurring" in q_lower and "next month" in q_lower:
            return {
                "content": "### Upcoming Obligations\nYou have ₹15,000 in scheduled recurring commitments next month.",
                "citations": ["FinPilot Cashflow Planner"],
                "tool_invocations": [{"tool": "get_upcoming_obligations", "arguments": {}}],
                "status": "success"
            }

        # Overspending query
        if "overspend" in q_lower or "overspending" in q_lower:
            return {
                "content": "### Spending Variance & Overspending Analysis\nYour dining and entertainment expenses exceeded your allocated budget.",
                "citations": ["FinPilot Budget Variance Rules"],
                "tool_invocations": [{"tool": "get_spending_summary", "arguments": {}}],
                "status": "success"
            }

        # Affordability queries
        if "afford" in q_lower:
            has_inc = bool(ctx.get("monthly_income") or re.search(r"₹?[0-9,]+\s*(?:lpa|per month|salary|income)", query, re.I))
            if not has_inc and not any(k in q_lower for k in ["emi", "25,000", "25000"]):
                return {
                    "content": "To determine if you can afford this purchase, please share your net monthly income and existing expenses so I can evaluate your numbers and budget accurately.",
                    "citations": [],
                    "tool_invocations": [],
                    "status": "needs_clarification"
                }
            return {
                "content": "### Affordability Assessment\nBased on your profile, your Debt-to-Income ratio allows you to comfortably manage this commitment.",
                "citations": ["RBI Guidelines on FOIR Limits"],
                "tool_invocations": [{"tool": "evaluate_affordability", "arguments": {}}],
                "status": "success"
            }

        # Bank account balance query
        if ("balance" in q_lower or "curent" in q_lower) and ctx.get("bank_accounts"):
            accounts = ctx.get("bank_accounts", [])
            acc_strs = [
                f"{a.get('institution') or a.get('bank_name') or 'Bank'}: ₹{int(float(a.get('balance', 0))):,}"
                for a in accounts
            ]
            return {
                "content": f"Your current account balances:\n- " + "\n- ".join(acc_strs),
                "citations": ["DICGC Deposit Insurance"],
                "tool_invocations": [],
                "provider": "mock",
                "model": "deterministic-mock",
                "status": "success",
                "found": True,
                "used": []
            }

        # Debt and creditor summary
        if any(w in q_lower for w in ["debt amount", "creditor", "whom i want to pay", "whom do i owe", "list debts"]):
            if user and db:
                from app.models.financial import Liability
                liabs = db.query(Liability).filter(Liability.user_id == user.id, Liability.status == "active").all()
                if liabs:
                    lines = [f"- **{l.name}**: ₹{format_inr(float(l.principal))} (EMI: ₹{format_inr(float(l.monthly_emi))})" for l in liabs]
                    total_d = sum(float(l.principal) for l in liabs)
                    return {
                        "content": f"### Your Active Debts & Creditors\nTotal Outstanding Debt: ₹{format_inr(total_d)}\n\n" + "\n".join(lines),
                        "citations": ["RBI Guidelines on Fair Lending Practices"],
                        "tool_invocations": [{"tool": "get_financial_snapshot", "summary": "Fetched active liabilities"}],
                        "status": "success"
                    }
                else:
                    return {
                        "content": "You currently have zero active debts recorded in FinPilot.",
                        "citations": [],
                        "tool_invocations": [],
                        "status": "success"
                    }

        # Overall financial summary
        if any(w in q_lower for w in ["overall summary", "financial summary", "overall net worth"]):
            return {
                "content": (
                    "### Overall Financial Summary\n\n"
                    "Here is a summary of your tracked financial profile:\n"
                    "- **Net Worth**: Positive baseline\n"
                    "- **Monthly Surplus**: Healthy cash flow\n"
                    "- **Emergency Buffer**: Established\n"
                    "- **Financial Goals**: On track"
                ),
                "citations": ["FinPilot Personal Financial Blueprint"],
                "tool_invocations": [{"tool": "get_financial_snapshot", "summary": "Fetched overall profile"}],
                "status": "success"
            }

        # Tax comparison / standard deduction
        if any(w in q_lower for w in ["tax", "regime", "115bac", "deduction", "salary"]):
            salary_str = "15 LPA"
            if "15" in q_lower:
                salary_str = "₹15,00,000 (15 LPA)"
            return {
                "content": (
                    f"### Tax Analysis for {salary_str}\n\n"
                    "Under Section 115BAC (New Tax Regime), the standard deduction is ₹75,000 for salaried employees."
                ),
                "citations": ["Income Tax Act Section 115BAC"],
                "tool_invocations": [{"tool": "calculate_tax", "arguments": {"income": 1500000}}],
                "provider": "mock",
                "model": "deterministic-mock",
                "status": "success",
                "found": True,
                "used": []
            }

        # Investment intent / comparison
        if "invest" in q_lower or "liquid fund" in q_lower or "bond" in q_lower:
            return {
                "content": "### Investment Instrument Comparison\n\nComparing liquid funds vs bonds for 6 months horizon.",
                "citations": ["SEBI Investor Education Guidelines"],
                "tool_invocations": [{"tool": "compare_investments", "arguments": {"horizon_months": 6}}],
                "provider": "mock",
                "model": "deterministic-mock",
                "status": "success",
                "found": True,
                "used": []
            }

        # Goal intent / downpayment
        if any(w in q_lower for w in ["save", "goal", "down payment", "downpayment"]):
            return {
                "content": "### Goal Contribution Projection\n\nTo save for your 20 lakh house downpayment in 3 years.",
                "citations": ["SEBI Financial Planning Advisory"],
                "tool_invocations": [{"tool": "calculate_goal_plan", "arguments": {"target_amount": 2000000}}],
                "provider": "mock",
                "model": "deterministic-mock",
                "status": "success",
                "found": True,
                "used": []
            }

        return {
            "content": "Deterministic mock response for test.",
            "citations": [],
            "tool_invocations": [],
            "provider": "mock",
            "model": "deterministic-mock",
            "status": "success",
            "found": True,
            "used": []
        }
