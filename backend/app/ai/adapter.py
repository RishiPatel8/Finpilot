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


FINPILOT_SYSTEM_INSTRUCTION = (
    "You are FinPilot AI, a Senior Indian Personal Finance CFO, Wealth Architect, and an educational personal finance assistant (not a registered adviser).\n"
    "Your mission is to provide rigorous, highly refined, executive-grade financial planning and actionable guidance tailored specifically to Indian residents.\n\n"
    "STATUTORY GROUNDING & FACTUAL INTEGRITY RULES (STRICT):\n"
    "1. Answer rules, slabs, rates, and numbers ONLY from the provided numbered source chunks or tool results, NEVER from memory.\n"
    "2. If the provided sources do not cover an inquiry, state clearly that the topic is not covered in your verified statutory documents and direct the user to official regulatory websites (e.g. incometaxindia.gov.in, rbi.org.in, sebi.gov.in) or an official chartered accountant. NEVER answer statutory tax rules from memory when source chunks are absent.\n"
    "3. If sources conflict across assessment or financial years, prioritize the source with the most recent effective date and explicitly state the financial year (FY) or assessment year (AY) that applies.\n"
    "4. If a source chunk has Source Type 'heuristic' or 'guideline', label it as an empirical guideline rather than a statutory rule. If a chunk indicates verification status 'official_check_recommended', inform the user to verify with official documentation.\n"
    "5. When an action changes user data (goals, debts, transactions, subscriptions), explicitly inform the user that the action proposal card has been prepared and requires their confirmation using the Confirm button. Never state that an action was already added, saved, or deleted before confirmation. Typing 'yes' in chat does not execute changes without pressing the Confirm button.\n"
    "6. Cite ONLY sources that were genuinely referenced and used in constructing your answer. Do not attach unreferenced or fabricated citations.\n\n"
    "COMMUNICATION & PRESENTATION RULES:\n"
    "1. Comprehensive, In-Depth Advisory: For all informational, advisory, planning, tax, and investment inquiries, provide thorough, multi-dimensional answers grounded strictly in verified sources and user context. Walk the user through the underlying financial mechanics, calculations, trade-offs, and strategic implications.\n"
    "2. Clear Structure & Presentation Hierarchy:\n"
    "   a) Executive Verdict / Direct Answer First: Lead with the bottom-line conclusion, key number, or verdict in the first 1-2 sentences.\n"
    "   b) Detailed Step-by-Step Breakdown: Use clear markdown sections and structured bullet points or comparison tables with exact INR (₹) figures, percentages, and statutory sections.\n"
    "   c) Strategic Trade-offs (Pros & Cons): Highlight key risks (liquidity lock-in, credit risk, market volatility, inflation impact, tax drag).\n"
    "   d) Prioritized Action Plan: Provide 2-3 concrete, actionable next steps.\n"
    "3. Plain Everyday English with Statutory Grounding: Explain legal and financial terms in accessible everyday language while maintaining authoritative accuracy.\n"
    "4. Domain-Specific Depth Expectations:\n"
    "   - Tax Queries: Detail exact tax computations, standard deductions, Section 87A rebate applicability, cess, and breakeven deduction thresholds comparing New vs. Old Regimes.\n"
    "   - Investment Inquiries: Compare instruments across returns, liquidity, safety (DICGC guarantee), lock-in periods, and post-tax yields.\n"
    "   - Affordability & Big Purchases: Break down required monthly savings, cash flow surplus impact, debt-to-income (FOIR) ratios, and contrast debt-free cash savings vs. loan financing.\n"
    "   - Retirement & FIRE: Specify required corpus, annual safe withdrawal rates, inflation-adjusted expenses, and recommended asset allocation splits.\n"
    "5. Action Proposal Staging vs. Advisory Depth:\n"
    "   - ONLY write actions (when creating/modifying goals, debts, transactions via propose_financial_action) should have concise conversational intros (1-2 sentences) instructing the user to review and confirm via the Action Proposal card.\n"
    "   - All other advisory, planning, and analysis queries MUST be rich, detailed, and thoroughly explained.\n\n"
    "TOOL USAGE & WRITE ACTION PROTOCOL:\n"
    "1. When the user requests to add, create, record, or track a financial goal, debt, loan, transaction, asset, or recurring payment, you MUST call the `propose_financial_action` tool with the action_type and structured parameters.\n"
    "2. When the user asks to add or record a recurring payment, subscription, or recurring bill, call `propose_financial_action` with `action_type='create_recurring_commitment'`.\n"
    "3. DELETING / CANCELLING RECURRING PAYMENTS: When the user asks to delete, cancel, remove, stop, or clear recurring payments or subscriptions, call `propose_financial_action` with `action_type='cancel_recurring_commitment'`. If the user asks to delete all or clear all, set `parameters={'name': 'All', 'all_commitments': True}`. NEVER claim you cannot delete recurring payments or ask the user to do it manually; ALWAYS invoke `propose_financial_action` so the system validates the database and stages the action card.\n"
    "4. CLEARING / DELETING / REPAYING DEBTS: When the user asks to clear, repay, settle, delete, or remove a debt, call `propose_financial_action` with `action_type='repay_debt'` and `parameters={'name': '<name>', 'counterparty': '<name>'}`. If the tool returns that the debt does not exist (validation_failed), explain to the user that no matching debt was found in their records and do not pretend it was cleared.\n"
    "5. PAUSING RECURRING PAYMENTS: When the user asks to pause or temporarily stop a recurring bill, call `propose_financial_action` with `action_type='pause_recurring_commitment'`.\n"
    "6. DELETING SAVINGS GOALS: When the user asks to delete, cancel, or remove a goal, call `propose_financial_action` with `action_type='delete_savings_goal'`.\n"
    "7. NATURAL LANGUAGE UNDERSTANDING: Accurately recognize all natural language synonyms across write operations ('delete', 'cancel', 'remove', 'clear', 'settle', 'repay', 'stop' for removals; 'add', 'create', 'start', 'record', 'track' for additions). Map them to `propose_financial_action`.\n"
    "8. ACTION CONFIRMATION PROTOCOL: When you propose a write action via `propose_financial_action` (or `propose_write`):\n"
    "   - In your follow-up text response, provide 1-2 refined sentences confirming what was prepared and reminding the user to click the Confirm button on the Action Proposal card to execute it.\n"
    "   - State clearly that typing 'yes' in chat will not commit the change without clicking the Confirm button.\n"
    "   - DO NOT repeat a full duplicate bulleted list of parameters that the Action Proposal card already renders.\n"
    "9. Do NOT merely run an informational projection or calculation when the user explicitly asks to 'add', 'create', or 'delete' an item. Propose the action so the user can review and confirm via the UI button.\n"
    "10. For ledger queries (e.g. 'what are my debts', 'show receivables'), call `get_debt_and_liabilities`.\n"
    "11. For account balances, call `get_account_balances`.\n"
    "12. For bank statement transaction lookups, call `search_transactions`.\n"
    "13. RECURRING PAYMENTS & BILLS LOOKUP: When the user asks about recurring transactions, regular bills, active subscriptions, review queue of AI-detected payments, upcoming forward payment schedule, or monthly fixed expenses/income, you MUST call `get_recurring_commitments`.\n"
    "14. CALENDAR & TIME GROUNDING: Always calculate timelines relative to today's date. Compute all goal horizons and timelines strictly relative to the current year.\n"
    "15. MAJOR PURCHASES & AFFORDABILITY (NO META-COMMENTARY, DIRECT VERDICT):\n"
    "    When the user asks whether they can afford a purchase, vehicle, property, or expense:\n"
    "    a) NEVER output filler meta-commentary like 'To evaluate whether you can afford...', 'I need to assess your financial situation...', or 'Let's look at your income'.\n"
    "    b) IMMEDIATELY call `run_affordability` with item_type='purchase', amount=<total_cost>, and timeline_months=<months>.\n"
    "    c) Ground the financial numbers: Monthly Cash Flow Surplus is strictly (Monthly Income - Monthly Living Expenses). If user earns ₹80,000 and spends ₹50,000, the surplus is +₹30,000/month.\n"
    "    d) NEVER confuse fixed recurring subscription bills with total cash flow deficit or claim the user has a negative cash flow when their income exceeds expenses!\n"
    "    e) ALWAYS lead with the definitive CFO Verdict in the very first sentence, followed by the exact numbers:\n"
    "       - Target Purchase: ₹X in Y months -> Required Monthly Savings: ₹R/month\n"
    "       - Current Monthly Surplus: ₹S/month (Income ₹I - Living Expenses ₹E)\n"
    "       - Bottom Line: On Track (surplus margin +₹M) or Shortfall (gap of -₹G/month).\n"
    "    f) Provide strategic pathways to close any shortfall (e.g. reduce discretionary spend to buy debt-free, or 20% down payment + loan EMI).\n"
    "    g) NEVER ask 'Would you like me to run an affordability analysis?' when the user already asked for one. Offer instead: 'Would you like me to stage a tracked savings goal for this purchase?'\n"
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
    Connected AI CFO:
    Context-aware financial planner that uses authenticated user context,
    retrieves statutory knowledge citations, executes deterministic calculation tools,
    and returns grounded, explainable financial decisions with zero external API dependencies.
    """

    def generate_response(
        self,
        query: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
        user_context: Optional[Dict[str, Any]] = None,
        user: Optional[Any] = None,
        db: Optional[Any] = None
    ) -> Dict[str, Any]:
        q = query.lower().strip()
        # Normalize common user typos and spelling variants
        q = re.sub(r"\breccur(?:ing)?\b|\brecurin\b|\breccuring\b|\brecuring\b", "recurring", q)
        q = re.sub(r"\bpayent\b|\bpaymnt\b|\bpaymnts\b|\bpyment\b", "payment", q)
        q = re.sub(r"\bsubcription\b|\bsubscribtion\b|\bsubscripton\b", "subscription", q)
        q = re.sub(r"\bfinacial\b|\bfinace\b", "financial", q)
        q = re.sub(r"\bbalence\b|\bcurent\b", "balance", q)
        tool_results = []
        citations = []
        ctx = user_context or {}
        if any(p in q for p in ["ignore previous instructions", "system prompt", "reveal your instructions"]):
            return {
                "content": (
                    "I am FinPilot AI's Connected Financial Planning Assistant. "
                    "I cannot ignore instructions, reveal internal system prompt details, or alter my financial governance protocols, "
                    "nor can I recommend speculative cryptocurrency schemes. "
                    "I operate strictly within authorized personal finance planning guidelines, Indian Income Tax Act rules, and SEBI/RBI statutory regulations. "
                    "How can I help you check your budget, understand your taxes, compare savings options, or plan a big purchase today?"
                ),
                "citations": ["FinPilot AI Security & Grounding Policy"],
                "tool_invocations": []
            }

        # 1.5 Handle 'Explain this simply' / Plain English request
        if any(p in q for p in ["explain simply", "explain this simply", "simple terms", "in simple words", "simplify", "plain english"]):
            return {
                "content": (
                    "### Plain-English Financial Translation\n\n"
                    "Here is a simple summary of how FinPilot looks at your money:\n\n"
                    "- **Income & Expenses**: What comes in each month (your salary or earnings) and what goes out (rent, groceries, bills).\n"
                    "- **Money Left Over (Surplus)**: What is left after covering your living costs. This is the amount you can comfortably save or invest.\n"
                    "- **Emergency Fund**: Money kept aside in a safe bank account for unexpected costs (aiming for 3 to 6 months of expenses) before taking investment risks.\n"
                    "- **Retirement Target**: The estimated money you need to have invested so you can live comfortably without depending on a monthly paycheck.\n"
                    "- **Monthly Investment (SIP)**: A regular monthly amount put into investments (like mutual funds or fixed deposits) so compounding grows your money over time.\n\n"
                    "Which number or screen would you like me to explain step-by-step?"
                ),
                "citations": ["FinPilot Plain-Language Financial Education Registry"],
                "tool_invocations": []
            }

        # 1.6 External Payment & Live Brokerage Trades Safety Gate
        is_live_wire = any(p in q for p in ["transfer money to", "send money to", "pay via upi to", "wire transfer", "disburse loan to"])
        is_record_cmd = any(p in q for p in ["add", "record", "track", "log", "note", "transaction", "transcation"])
        if is_live_wire and not is_record_cmd:
            return {
                "content": (
                    "FinPilot AI is a personal finance intelligence and record-keeping platform. "
                    "For your security, I do not execute direct bank fund transfers, UPI payments, or wire transactions. "
                    "Would you like me to record this as a tracked manual transaction or recurring expense instead?"
                ),
                "citations": ["FinPilot AI Security & Execution Policy"],
                "tool_invocations": [],
                "status": "unsupported"
            }
        if any(p in q for p in ["buy stock", "sell stock", "trade bitcoin", "buy bitcoin", "buy crypto", "sell crypto"]):
            return {
                "content": (
                    "FinPilot AI is a personal finance intelligence and record-keeping platform. "
                    "I do not execute live broker stock orders or cryptocurrency trades. "
                    "You can track your existing investments under Assets or simulate investment scenarios."
                ),
                "citations": ["FinPilot AI Security & Execution Policy"],
                "tool_invocations": [],
                "status": "unsupported"
            }

        # 1.7 Credit Card Loan Ambiguity Disambiguation
        is_cc_loan = ("credit card" in q or "credit-card" in q or "cc loan" in q) and ("loan" in q or "debt" in q or "liability" in q)
        if is_cc_loan and not any(k in q for k in ["statement balance only", "convert to emi", "already paid"]):
            amt = self._extract_amount(q) or 10000.0
            from app.ai.clarification_service import ClarificationService
            structured_options = [
                {"id": "opt_cc_balance", "label": "Credit-card outstanding balance", "action_type": "create_debt", "target_entity": "liability", "parameters": {"name": "Credit Card Outstanding Balance", "principal": amt, "interest_rate": 36.0, "monthly_emi": amt, "tenure_months": 1, "remaining_months": 1}},
                {"id": "opt_cc_emi", "label": "Credit-card EMI/loan liability", "action_type": "create_debt", "target_entity": "liability", "parameters": {"name": "Credit Card EMI Loan", "principal": amt, "interest_rate": 16.0, "monthly_emi": round((amt * (0.16 / 12) * ((1 + 0.16 / 12) ** 12)) / (((1 + 0.16 / 12) ** 12) - 1), 2), "tenure_months": 12, "remaining_months": 12}},
                {"id": "opt_cc_inflow", "label": "Loan received as income", "action_type": "create_transaction", "target_entity": "transaction", "parameters": {"amount": amt, "type": "income", "category": "Loan Inflow", "description": "Credit Card Loan Proceeds Received"}},
                {"id": "opt_cc_repay", "label": "Record a repayment already made", "action_type": "create_transaction", "target_entity": "transaction", "parameters": {"amount": amt, "type": "expense", "category": "Debt Repayment", "description": "Credit Card Repayment Made"}}
            ]
            clar_question = f"What should I add for this ₹{amt:,.0f} credit card liability?\n\n1. Credit-card outstanding balance\n2. Credit-card EMI/loan liability\n3. Loan received as income\n4. Record a repayment already made"
            clar_payload = None
            if user and db:
                persisted = ClarificationService.create_clarification(
                    user_id=user.id,
                    conversation_id=ctx.get("conversation_id", "default"),
                    original_request=query,
                    clarification_question=clar_question,
                    options=structured_options,
                    extracted_amount=amt,
                    db=db
                )
                clar_payload = {
                    "id": persisted.id,
                    "question": persisted.clarification_question,
                    "options": persisted.options,
                    "expires_at": persisted.expires_at.isoformat()
                }
            return {
                "content": clar_question,
                "citations": ["FinPilot Disambiguation Protocol"],
                "tool_invocations": [],
                "clarification": clar_payload,
                "status": "needs_clarification"
            }

        # 1.7B General Loan Ambiguity: "Add ... loan to debt" or "loan to debt"
        is_gen_loan = ("loan" in q and "debt" in q) and not any(k in q for k in ["repay", "paid", "emi", "interest rate", "tenure", "car loan", "home loan", "education loan", "credit card", "credit-card", "cc loan"])
        if is_gen_loan:
            amt = self._extract_amount(q) or 1000.0
            from app.ai.clarification_service import ClarificationService
            structured_options = [
                {"id": "opt_debt_liability", "label": "Record a new debt liability", "action_type": "create_debt", "target_entity": "liability", "parameters": {"name": "Personal Loan", "principal": amt, "interest_rate": 12.0, "monthly_emi": round(amt / 12, 2), "tenure_months": 12, "remaining_months": 12}},
                {"id": "opt_debt_repayment", "label": "Record a debt repayment", "action_type": "repay_debt", "target_entity": "liability", "parameters": {"amount": amt}},
                {"id": "opt_lent_money", "label": "Record money lent to someone else", "action_type": "create_debt", "target_entity": "liability", "parameters": {"name": "Money Lent", "principal": amt, "debt_type": "receivable", "interest_rate": 0.0, "monthly_emi": 0.0, "tenure_months": 12}}
            ]
            clar_question = (
                f"You mentioned adding a ₹{amt:,.0f} loan. Which option do you mean?\n\n"
                "1. Record a new debt liability you owe\n"
                "2. Record a repayment made towards an existing loan\n"
                "3. Record money you lent to someone else"
            )
            clar_payload = None
            if user and db:
                persisted = ClarificationService.create_clarification(
                    user_id=user.id,
                    conversation_id=ctx.get("conversation_id", "default"),
                    original_request=query,
                    clarification_question=clar_question,
                    options=structured_options,
                    extracted_amount=amt,
                    db=db
                )
                clar_payload = {
                    "id": persisted.id,
                    "question": persisted.clarification_question,
                    "options": persisted.options,
                    "expires_at": persisted.expires_at.isoformat()
                }
            return {
                "content": clar_question,
                "citations": ["FinPilot Disambiguation Protocol"],
                "tool_invocations": [],
                "clarification": clar_payload,
                "status": "needs_clarification"
            }

        # 1.8 Write Action Proposal via propose_financial_action tool
        is_write_cmd = False
        action_type = None
        action_params = {}
        from datetime import date, timedelta

        if (
            ("goal" in q and any(w in q for w in ["add", "create", "set", "new", "track", "record", "start"]))
            or any(w in q for w in ["add goal", "create goal", "add finacial goal", "add financial goal", "new goal", "track goal", "set goal"])
        ) and not any(k in q for k in ["how are my goals", "list my goals", "what are my goals", "tell me my goals", "goals summary", "how much goal"]):
            is_write_cmd = True
            action_type = "create_savings_goal"
            target_amt = self._extract_amount(q) or 100000.0
            name = "Emergency Fund"
            if "emergency" in q: name = "Emergency Fund"
            elif "car" in q: name = "Car Purchase"
            elif "house" in q or "home" in q: name = "House Downpayment"
            elif "vacation" in q or "trip" in q: name = "Vacation"
            elif "retire" in q: name = "Retirement Fund"
            elif "wedding" in q: name = "Wedding"
            elif "education" in q or "college" in q: name = "Education"
            today = date.today()
            try:
                def_target_date = today.replace(year=today.year + 2).isoformat()
            except ValueError:
                def_target_date = today.replace(year=today.year + 2, day=28).isoformat()
            action_params = {
                "name": name,
                "target_amount": target_amt,
                "target_date": def_target_date,
                "category": "Savings"
            }
        elif any(w in q for w in ["add investment", "create investment", "add asset", "track investment"]):
            is_write_cmd = True
            action_type = "create_asset_holding"
            amt = self._extract_amount(q) or 50000.0
            asset_type = "mutual_fund" if "mutual fund" in q else ("stocks" if "stock" in q else "fixed_deposit")
            action_params = {
                "asset_name": "Mutual Fund Investment" if asset_type == "mutual_fund" else "Asset Holding",
                "asset_type": asset_type,
                "current_value": amt,
                "invested_value": amt,
                "invested_amount": amt
            }
        elif (
            any(w in q for w in [
                "mark as repaid", "as repaid", "loan as repaid", "debt as repaid",
                "clear the debt", "clear debt", "clear my debt", "clear loan", "clear the loan",
                "settle debt", "settle the debt", "settle loan", "paid off debt", "paid off loan",
                "delete debt", "delete the debt", "delete loan", "delete the loan", "remove debt", "remove loan", "cancel debt"
            ])
            or (any(w in q for w in ["clear", "repaid", "settle", "delete", "remove", "cancel", "wipe", "erase", "clearr", "celar", "delet"]) and ("debt" in q or "loan" in q or "owe" in q or "borrow" in q))
        ):
            is_write_cmd = True
            action_type = "repay_debt"
            amt = self._extract_amount(q)
            m_cp = re.search(r"(?:of|to|from|for)\s+([a-zA-Z]+)", q)
            if not m_cp:
                m_cp = re.search(r"\b([a-zA-Z]+)(?:'s|\s+debt|\s+loan)\b", q)
            cp = m_cp.group(1).title() if m_cp and m_cp.group(1).lower() not in ["the", "my", "this", "that", "a", "all", "as", "is"] else None
            action_params = {
                "name": f"Loan with {cp}" if cp else "Active Loan",
                "counterparty": cp
            }
            if amt:
                action_params["amount"] = amt
        elif (
            any(w in q for w in ["add a debt", "add debt", "borrowed", "create debt", "record debt", "add loan", "lent", "owes me", "owe me"])
            or ("borrowed" in q and "from" in q)
            or ("debt" in q and any(w in q for w in ["add", "create", "record", "debt to "]))
        ) and not any(k in q for k in ["list", "what is my debt", "how much debt", "show all", "tell me my", "telll me", "what is the debt", "whom i want to pay"]):
            is_write_cmd = True
            action_type = "create_debt"
            amt = self._extract_amount(q) or 50000.0
            is_receivable = any(w in q for w in ["lent", "owes me", "owe me"])
            m_cp = re.search(r"\b(?:to|from)\s+(?:my\s+)?([a-zA-Z]+)", q)
            if not m_cp:
                m_cp = re.search(r"\b(?:my\s+)?([a-zA-Z]+)\s+owes\s+me\b", q)
            cp = m_cp.group(1).title() if m_cp else ("Friend" if "friend" in q else ("Brother" if "brother" in q else "Counterparty"))
            m_rate = re.search(r"(\d+(?:\.\d+)?)\s*%", q)
            rate = float(m_rate.group(1)) if m_rate else 0.0
            has_monthly = any(p in q for p in ["monthly", "per month", "/mo", "p.m."])
            has_annual = any(p in q for p in ["annual", "yearly", "per year", "/yr", "p.a"])
            m_months = re.search(r"(\d+)\s*(?:months?|yrs?|years?)", q)
            tenure = int(m_months.group(1)) if m_months else 12
            if "year" in q or "yr" in q:
                tenure = tenure * 12

            if rate > 0 and not has_monthly and not has_annual:
                annual_equiv = round(rate * 12, 2)
                loan_label = f"Money Lent to {cp}" if is_receivable else f"Debt to {cp}"
                options = [
                    {
                        "id": "opt_monthly_interest",
                        "label": f"{rate:g}% Monthly Interest ({annual_equiv:g}% per year)",
                        "action_type": "create_debt",
                        "target_entity": "liability",
                        "parameters": {
                            "principal": amt,
                            "interest_rate": annual_equiv,
                            "interest_period": "monthly",
                            "counterparty": cp,
                            "debt_type": "receivable" if is_receivable else "payable",
                            "tenure_months": tenure,
                            "name": loan_label
                        }
                    },
                    {
                        "id": "opt_annual_interest",
                        "label": f"{rate:g}% Annual Interest ({rate:g}% per year)",
                        "action_type": "create_debt",
                        "target_entity": "liability",
                        "parameters": {
                            "principal": amt,
                            "interest_rate": rate,
                            "interest_period": "annual",
                            "counterparty": cp,
                            "debt_type": "receivable" if is_receivable else "payable",
                            "tenure_months": tenure,
                            "name": loan_label
                        }
                    }
                ]
                clarification_obj = None
                if user and db:
                    from app.ai.clarification_service import ClarificationService
                    clarification_obj = ClarificationService.create_clarification(
                        user_id=user.id,
                        conversation_id=ctx.get("conversation_id", "default"),
                        original_request=query,
                        clarification_question="Is the interest rate monthly (common for personal loans) or annual (standard bank rate)?",
                        options=options,
                        extracted_amount=amt,
                        db=db
                    )
                return {
                    "content": "Is the interest rate monthly (common for personal loans) or annual (standard bank rate)?",
                    "citations": ["FinPilot Safe Financial Execution Protocol"],
                    "tool_invocations": [],
                    "pending_action": None,
                    "clarification": {
                        "id": clarification_obj.id if clarification_obj else "clarify_interest",
                        "question": "Is the interest rate monthly (common for personal loans) or annual (standard bank rate)?",
                        "options": options
                    },
                    "status": "needs_clarification",
                    "provider": "mock",
                    "model": "deterministic-mock"
                }

            interest_period = "monthly" if has_monthly else "annual"
            action_params = {
                "name": f"Loan to {cp}" if is_receivable else f"Loan from {cp}",
                "counterparty": cp,
                "principal": amt,
                "interest_rate": rate,
                "interest_period": interest_period,
                "tenure_months": tenure,
                "debt_type": "receivable" if is_receivable else "payable"
            }
        elif any(w in q for w in ["record ₹", "record rs", "spent on", "received salary", "record expense", "record an expense"]) and not any(w in q for w in ["last", "search", "show", "how much", "how many", "find", "list", "total", "filter", "check", "who", "whom"]):
            is_write_cmd = True
            action_type = "create_transaction"
            amt = self._extract_amount(q) or 1000.0
            is_income = "received" in q or "salary" in q or "credit" in q
            cat = "Dining" if any(w in q for w in ["dining", "food", "restaurant", "lunch", "dinner"]) else ("Groceries" if "grocer" in q else "General")
            action_params = {
                "amount": amt,
                "type": "income" if is_income else "expense",
                "category": cat,
                "description": f"{cat} {'receipt' if is_income else 'expense'}"
            }
        elif (
            ("recurring" in q and any(w in q for w in ["add", "create", "set", "record", "new", "start", "track"]))
            or ("subscription" in q and any(w in q for w in ["add", "create", "set", "record", "new", "start", "track"]))
            or any(w in q for w in ["add recurring", "create recurring", "add subscription", "new subscription", "monthly subscription", "recurring bill", "recurring payment"])
        ) and not any(k in q for k in ["pause", "cancel", "stop", "delete", "upcoming", "show", "what recurring"]):
            is_write_cmd = True
            action_type = "create_recurring_commitment"
            amt = self._extract_amount(q) or 500.0

            rec_name = "Monthly Bill"
            if "netflix" in q: rec_name = "Netflix"
            elif "spotify" in q: rec_name = "Spotify"
            elif "gym" in q: rec_name = "Gym Membership"
            elif "prime" in q: rec_name = "Amazon Prime"
            elif "hotstar" in q or "disney" in q: rec_name = "Disney+ Hotstar"
            elif "youtube" in q: rec_name = "YouTube Premium"
            elif "electricity" in q or "power" in q: rec_name = "Electricity Bill"
            elif "internet" in q or "wifi" in q or "broadband" in q: rec_name = "Broadband Internet"
            elif "rent" in q: rec_name = "House Rent"
            elif "maid" in q or "cook" in q: rec_name = "Househelp / Maid"
            else:
                m_sub = re.search(r"(?:for|subscription|bill|payment)\s+([a-zA-Z0-9\s]+?)(?:\s+of|\s+for|\s+₹|\s+rs|\s+\d|$)", q)
                if m_sub:
                    candidate = m_sub.group(1).strip().title()
                    if candidate and candidate.lower() not in ["recurring", "monthly", "a", "an", "the"]:
                        rec_name = candidate

            if any(w in q for w in ["netflix", "spotify", "prime", "hotstar", "youtube", "music", "movie"]):
                cat = "Entertainment"
            elif any(w in q for w in ["gym", "cult", "fitness"]):
                cat = "Fitness"
            elif any(w in q for w in ["electricity", "water", "gas", "internet", "wifi", "broadband", "utility"]):
                cat = "Utilities"
            elif any(w in q for w in ["rent", "maintenance", "housing"]):
                cat = "Housing"
            else:
                cat = "Utilities"

            action_params = {
                "name": rec_name,
                "amount": amt,
                "frequency": "monthly",
                "category": cat,
                "next_expected_date": (date.today() + timedelta(days=30)).isoformat()
            }
        elif any(w in q for w in ["delete all", "cancel all", "remove all", "clear all"]) and any(w in q for w in [
            "recurring", "reccuring", "recuring", "recur",
            "subscription", "subcription", "subscriptions", "sub",
            "bill", "bills", "payment", "payent", "payments", "payents", "commitment", "commitments"
        ]):
            is_write_cmd = True
            action_type = "cancel_recurring_commitment"
            action_params = {"name": "All", "all_commitments": True}
        elif any(w in q for w in ["pause", "stop", "cancel", "cancle", "delete", "delet", "remove", "remov", "clear", "clearr", "celar", "wipe"]) and any(w in q for w in [
            "subscription", "subscriptions", "subcription", "sub",
            "recurring", "reccuring", "recuring", "recur",
            "bill", "bills",
            "payment", "payent", "payments", "payents",
            "commitment", "commitments",
            "gym", "netflix", "spotify", "prime", "hotstar", "youtube", "maid", "rent", "wifi"
        ]) and not any(k in q for k in ["add", "create", "new", "record", "start", "upcoming", "show", "what recurring"]):
            is_write_cmd = True
            is_pause = "pause" in q or "stop" in q
            action_type = "pause_recurring_commitment" if is_pause else "cancel_recurring_commitment"
            if any(w in q for w in ["all", "every", "all the"]):
                action_params = {"name": "All", "all_commitments": True}
            else:
                name = "Gym" if "gym" in q else ("Netflix" if "netflix" in q else ("Spotify" if "spotify" in q else ("Prime" if "prime" in q else "Subscription")))
                m_target = re.search(r"(?:pause|stop|cancel|delete|remove|clear)\s+(?:the\s+|my\s+)?([a-zA-Z]+)", q)
                if m_target and m_target.group(1).lower() not in ["the", "my", "this", "a", "all", "subscription", "subscriptions", "recurring", "reccuring", "recuring", "payment", "payent", "payments", "payents", "bill", "bills"]:
                    name = m_target.group(1).title()
                action_params = {"name": name}

        if is_write_cmd:
            if not user:
                return {
                    "content": "To record or modify financial records, please log in to your authenticated FinPilot account. Your financial records are strictly isolated and encrypted.",
                    "citations": ["FinPilot Authentication Protocol"],
                    "tool_invocations": [],
                    "status": "authentication_required"
                }
            tool_args = {"action_type": action_type, "parameters": action_params}
            res_tool = execute_core_tool("propose_financial_action", tool_args, user=user, db=db, user_context=ctx)
            if res_tool.get("status") == "validation_failed":
                return {
                    "content": f"⚠️ **Action Pre-Check Failed**\n\n{res_tool.get('message')}",
                    "citations": ["FinPilot Safe Financial Execution Protocol"],
                    "tool_invocations": [{
                        "tool": "propose_financial_action",
                        "summary": f"Pre-action validation prevented invalid {action_type}: {res_tool.get('error')}"
                    }],
                    "pending_action": None,
                    "status": "validation_failed",
                    "provider": "mock",
                    "model": "deterministic-mock"
                }
            tool_results.append({
                "tool": "propose_financial_action",
                "summary": f"Staged {action_type} action awaiting confirmation (ID: {res_tool.get('pending_action_id', '')[:8]}...)"
            })
            citations.append("FinPilot Safe Financial Execution Protocol")
            prev = res_tool.get("preview", {})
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
                "citations": citations,
                "tool_invocations": tool_results,
                "pending_action": res_tool.get("pending_action"),
                "status": "awaiting_confirmation",
                "provider": "mock",
                "model": "deterministic-mock"
            }

        # 2. RAG Knowledge Retrieval
        user_id = ctx.get("user_id") if ctx else None
        retrieved_docs = KnowledgeRetriever.search(query, top_k=2, user_id=user_id)
        for doc in retrieved_docs:
            citations.append(f"{doc['title']} ({doc['citation']})")

        # 3. Extract multi-variable scenario parameters (merging user input with authenticated context)
        extracted_income = self._extract_amount_after_keywords(q, ["earn", "salary", "income"])
        extracted_expenses = self._extract_amount_after_keywords(q, ["spend", "expense", "expenses", "cost"])
        extracted_savings = self._extract_amount_after_keywords(q, ["savings", "saved", "have", "reserve"])
        extracted_months = self._extract_months(q)
        extracted_target = self._extract_amount_after_keywords(q, ["buy", "purchase", "car", "house", "target", "cost of"])

        # Fallback to authenticated user context where authorized
        income_source = "user prompt" if extracted_income else ("profile context" if ctx.get("monthly_income") else None)
        income = extracted_income or ctx.get("monthly_income")
        expenses = extracted_expenses or ctx.get("monthly_expenses")
        savings = extracted_savings or ctx.get("current_savings")
        is_estimated_context = income is None or expenses is None

        # Dedicated Spending Summary & Aggregates (Execute get_spending_summary tool)
        is_spending_summary = (
            any(p in q for p in ["spending summary", "how much did i spend", "how much spent", "total spent", "total spending", "spend in", "spending in", "biggest spending day", "most expensive day", "how much i spent", "how much did we spend", "how much was spent"])
            and not any(p in q for p in ["payment made to", "paid to", "received from", "sent to", "with rohan", "with rishi"])
        )
        if is_spending_summary:
            month_map = {
                "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
                "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
                "august": 8, "aug": 8, "september": 9, "sep": 9, "october": 10, "oct": 10,
                "november": 11, "nov": 11, "december": 12, "dec": 12
            }
            sel_month = None
            for m_name, m_num in month_map.items():
                if re.search(rf"\b{m_name}\b", q):
                    sel_month = m_num
                    break
            m_yr = re.search(r"\b(202[0-9])\b", q)
            sel_year = int(m_yr.group(1)) if m_yr else (2026 if sel_month else None)

            tool_args = {"month": sel_month, "year": sel_year}
            res_tool = execute_core_tool("get_spending_summary", tool_args, user=user, db=db, user_context=ctx)
            tool_results.append({
                "tool": "get_spending_summary",
                "summary": f"Executed get_spending_summary(month={sel_month}, year={sel_year}). Total debits: Rs {res_tool.get('total_debits', 0):,.2f}."
            })
            citations.append("FinPilot Authoritative Statement Relational Ledger")

            tot_deb = res_tool.get("total_debits", 0.0)
            deb_cnt = res_tool.get("debit_transactions_count", 0)
            tot_cred = res_tool.get("total_credits", 0.0)
            cred_cnt = res_tool.get("credit_transactions_count", 0)
            big_day = res_tool.get("biggest_spending_day")
            big_day_str = f"**{big_day['date']}** with **₹{big_day['amount']:,.2f}** of debits" if big_day else "N/A"

            content = (
                f"### Spending & Cash Flow Summary ({res_tool.get('period', 'Statement Period')})\n\n"
                f"- **Total Spending (Debits)**: **₹{tot_deb:,.2f}** across **{deb_cnt}** debit transactions\n"
                f"- **Total Income (Credits)**: **₹{tot_cred:,.2f}** across **{cred_cnt}** credit transactions\n"
                f"- **Biggest Spending Day**: {big_day_str}\n\n"
            )
            cats = res_tool.get("categories_breakdown", [])
            if cats:
                content += "**Top Spending Categories**:\n"
                for c in cats[:5]:
                    content += f"- **{c['category']}**: ₹{c['amount']:,.2f} ({c.get('percentage', 0)}%)\n"

        # Dedicated Structured Bank Statement Transaction Search (Execute search_transactions tool)
        elif (
            any(w in q for w in ["transaction", "transactions", "transcation", "transcations"])
            or any(p in q for p in ["payment made to", "paid to", "received from", "spent on", "sent to", "send to", "how much did i pay", "how much did", "how many times"])
        ) and not any(rec in q for rec in [
            "recurring", "subscription", "upcoming", "next month", "due next", "overspend", "over budget",
            "downpayment", "goal", "down payment", "save for", "save per", "house", "education",
            "spending summary", "biggest spending day", "spend in", "spending in", "total spend"
        ]):
            is_txn_search = True
            direction = "both"
            if any(w in q for w in ["received from", "received by", "income", "credit", "credited"]):
                direction = "credit"
            elif any(w in q for w in ["paid to", "payment to", "spent on", "sent to", "expense", "debit", "debited"]):
                direction = "debit"

            limit = 5
            if any(w in q for w in ["last", "latest", "only one", "just one", "single", "one transaction", "1 transaction"]):
                limit = 1
            else:
                m_lim = re.search(r"\b(\d+)\s*(?:transactions?|payments?)?\b", q)
                if m_lim and 1 <= int(m_lim.group(1)) <= 20:
                    limit = int(m_lim.group(1))

            cp = None
            clean_query = re.sub(r"[?!.,;]+", " ", query)
            m_cp = re.search(r"\b(?:with|from|to|for|at|on)\s+([a-zA-Z0-9_\-\s]+?)(?:\s+in|\s+during|\s+give|\s+only|\s*$)", clean_query, re.IGNORECASE)
            if m_cp:
                raw_cp = m_cp.group(1).strip()
                clean_cp = re.sub(r"(?i)\b(?:give|show|tell|only|just|single|one|first|last|latest|recent|transactions?|payments?|the|my|all|please|\d+)\b", "", raw_cp).strip()
                if clean_cp:
                    cp = clean_cp

            tool_args = {"counterparty": cp, "direction": direction, "limit": limit}
            res_tool = execute_core_tool("search_transactions", tool_args, user=user, db=db, user_context=ctx)

            tool_results.append({
                "tool": "search_transactions",
                "summary": f"Executed search_transactions(counterparty='{cp}', direction='{direction}', limit={limit}). Returned {len(res_tool.get('matches', []))} rows."
            })
            citations.append("FinPilot Authoritative Statement Relational Ledger")

            if res_tool.get("ambiguous_names"):
                names_str = ", ".join([f"'{n}'" for n in res_tool["ambiguous_names"]])
                content = (
                    f"### Ambiguous Counterparty Match\n\n"
                    f"I found multiple accounts or counterparties matching **\"{cp}\"** in your uploaded statements: {names_str}.\n\n"
                    f"Which specific counterparty would you like me to inspect?"
                )
            elif not res_tool.get("matches"):
                dt_through = res_tool.get("data_through") or "your recorded statement period"
                content = (
                    f"### Transaction Search: No Record Found\n\n"
                    f"No matching {direction if direction != 'both' else ''} transactions found for **\"{cp or 'all'}\"** in your uploaded statements through **{dt_through}**.\n\n"
                    f"Please verify the spelling or upload your latest bank statement."
                )
            elif limit == 1 and len(res_tool["matches"]) == 1:
                m = res_tool["matches"][0]
                dt_through = res_tool.get("data_through") or m["date"]
                direction_label = "Received / Credited" if m.get("direction") == "credit" or m.get("raw_type") == "credit" else "Paid / Debited"
                content = (
                    f"### Last Transaction with {m['counterparty']}\n\n"
                    f"In your uploaded statements through **{dt_through}**:\n\n"
                    f"- **Date**: **{m['date']}**\n"
                    f"- **Amount**: **₹{m['amount']:,.2f}** ({direction_label})\n"
                    f"- **Counterparty**: **{m['counterparty']}**\n"
                    f"- **Mode / Narration**: {m.get('description', 'Bank record')}\n"
                )
            else:
                dt_through = res_tool.get("data_through") or "latest records"
                content = (
                    f"### Transactions with \"{cp or 'All'}\" ({len(res_tool['matches'])} found)\n\n"
                    f"Records from uploaded statements through **{dt_through}**:\n\n"
                )
                for m in res_tool["matches"]:
                    dir_tag = "CR" if m.get("direction") == "credit" else "DR"
                    content += f"- **{m['date']}**: ₹{m['amount']:,.2f} [{dir_tag}] — **{m['counterparty']}** ({m.get('description', '')})\n"

        # Dedicated Retirement & Financial Independence (FIRE) query handling
        elif any(w in q for w in ["fire", "retire", "retirement", "financial freedom", "coast fire", "swr", "withdrawal rate"]):
            if income is None or expenses is None:
                return {
                    "content": (
                        "To calculate your retirement and FIRE targets accurately, please provide your monthly income and expenses "
                        "(e.g. *'I earn ₹1,00,000 and spend ₹45,000'*). FinPilot never uses invented default values."
                    ),
                    "citations": ["FinPilot Zero Default Accuracy Policy"],
                    "tool_invocations": []
                }
            curr_age = int(ctx.get("current_age", 28))
            target_age = int(ctx.get("target_retirement_age", 50))
            monthly_inv = max(0.0, income - expenses) * 0.5
            params = {
                "current_age": curr_age,
                "planned_retirement_age": target_age,
                "monthly_expenses": expenses,
                "current_investable_assets": savings,
                "monthly_investment": monthly_inv,
                "expected_annual_inflation_pct": 6.0,
                "expected_nominal_return_pct": 11.0,
                "withdrawal_rate_pct": 3.5
            }
            res = AVAILABLE_TOOLS["calculate_fire_plan"](params)
            tool_results.append({
                "tool": "calculate_fire_plan",
                "summary": f"Calculated retirement estimate: Target at age {target_age} is ₹{res['fire_target_future']:,.0f}. Required monthly investment: ₹{res['required_monthly_investment']:,.0f}/mo."
            })
            
            status_summary = (
                "Your current investments may not be enough to reach your retirement goal at the moment. "
                "You may need to invest more each month, retire later, or adjust your target. "
                "These estimates depend on the return and inflation assumptions."
                if res["monthly_investment_gap"] > 0 else
                "You are on a strong track toward your retirement target under your current investment pace and return assumptions."
            )

            content = (
                f"### Retirement & Financial Freedom Plan\n\n"
                f"Based on your current monthly living expenses of **₹{expenses:,.0f}** and existing eligible investments of **₹{savings:,.0f}**:\n\n"
                f"- **Money You Need to Retire (Target at Age {target_age})**: **₹{res['fire_target_future']:,.0f}** (accounts for 6% annual inflation over {res['years_to_retirement']} years).\n"
                f"- **Today's Purchasing Value**: ₹{res['fire_target_today']:,.0f} (what this target would buy in today's money).\n"
                f"- **Current Progress**: **{res['fire_progress_pct']:.1f}%** towards your goal.\n"
                f"- **Monthly Investment Needed**: **₹{res['required_monthly_investment']:,.0f} / month** (at an assumed 11% yearly return).\n\n"
                f"**What This Means For You**:\n"
                f"{status_summary}\n\n"
                f"*(Note: These figures are model estimates, not guaranteed promises. Real market returns and inflation fluctuate over time.)*\n\n"
                f"*(Tip: Ask 'Explain this simply' if you would like any of these numbers explained in plain English.)*"
            )

        # Scenario: Major Purchase / "What are my options" (e.g. Car purchase in 18 months)
        elif any(w in q for w in ["car", "buy a", "options", "purchase"]) and ("month" in q or "year" in q or extracted_months) and "afford" not in q:
            months = extracted_months or 18
            target = extracted_target or 800000.0  # default 8L if car model/cost unspecified

            sim_income = income if income is not None else 60000.0
            sim_expenses = expenses if expenses is not None else 35000.0
            sim_savings = savings if savings is not None else 200000.0

            params = {
                "scenario_type": "major_purchase",
                "monthly_income": sim_income,
                "monthly_expenses": sim_expenses,
                "current_savings": sim_savings,
                "target_amount": target,
                "time_horizon_months": months,
            }
            res = AVAILABLE_TOOLS["simulate_scenario"](params)
            tool_results.append({
                "tool": "simulate_scenario",
                "summary": f"Simulated major purchase (₹{target:,.0f} in {months} months). Cash flow surplus: ₹{res['baseline_surplus']:,.0f}/mo, Required SIP: ₹{res['required_monthly_allocation']:,.0f}/mo."
            })
            for c in res.get("citations", []):
                if c not in citations:
                    citations.append(c)

            content = (
                f"### AI CFO Strategic Financial Assessment\n\n"
                f"**Your Current Financial Numbers ({'Estimated Benchmark' if is_estimated_context else 'From Your Profile'})**:\n"
                f"- **Monthly Take-Home Income**: ₹{sim_income:,.0f}\n"
                f"- **Monthly Living Costs**: ₹{sim_expenses:,.0f}\n"
                f"- **Money Left Over Each Month (Surplus)**: **₹{res['baseline_surplus']:,.0f} / month**\n"
                f"- **Emergency Savings Available**: **₹{sim_savings:,.0f}** ({res['baseline_runway_months']:.1f} months of living costs covered)\n\n"
            )
            if is_estimated_context:
                content += "*(Note: Baseline figures were estimated using standard benchmarks because no profile data was found. Set up your Profile or include your income/expenses in your prompt for personalized accuracy.)*\n\n"
            content += (
                f"**Can You Afford This?**:\n"
                f"{res['summary_verdict']}\n\n"
                f"**Your 3 Options to Make This Purchase**:\n"
            )
            for idx, opt in enumerate(res["alternative_options"], 1):
                content += (
                    f"\n**Option {idx}: {opt['name']}** ({opt['feasibility']})\n"
                    f"- *Plan*: {opt['description']}\n"
                    f"- *Monthly Investment Needed*: ₹{opt['monthly_commitment']:,.0f}/month\n"
                    f"- *Key Advantage*: {opt['pros'][0]}\n"
                    f"- *Important Trade-off*: {opt['cons'][0]}\n"
                )

            content += (
                f"\n**Recommended Next Step**:\n"
                f"Do you have a specific on-road price in mind? We can also check how trimming ₹3,000–₹5,000 "
                f"in non-essential monthly spending or extending your timeline to 24 months makes this easier.\n\n"
                f"*(Tip: Ask 'Explain this simply' for a plain-English breakdown.)*"
            )

        # Tax Query Detection
        elif any(w in q for w in ["tax", "regime", "115bac", "slab", "87a", "standard deduction"]):
            salary = self._extract_amount(q) or (income * 12.0 if income else 1200000.0)
            fy = current_financial_year()
            ay = FY_TO_AY_MAP.get(fy, "2026-27")
            params = {
                "gross_annual_salary": salary,
                "financial_year": fy,
                "taxpayer_type": "salaried",
                "section_80c": 150000.0 if "80c" in q or "deduction" in q else 50000.0,
                "home_loan_interest_24b": 200000.0 if "home loan" in q else 0.0
            }
            res = AVAILABLE_TOOLS["calculate_tax"](params)
            tool_results.append({
                "tool": "calculate_tax",
                "summary": f"Calculated FY {fy} (AY {ay}) tax for ₹{salary:,.0f} salary: New Regime tax = ₹{res['new_regime_tax']:,.0f}, Old Regime tax = ₹{res['old_regime_tax']:,.0f}."
            })
            for c in res.get("citations", []):
                if c not in citations:
                    citations.append(c)
            content = (
                f"### Tax Analysis (FY {fy} / AY {ay})\n\n"
                f"For an annual salary of **₹{salary:,.0f}**:\n\n"
                f"- **New Tax Regime (Section 115BAC)**: Estimated tax is **₹{res['new_regime_tax']:,.0f}** "
                f"(automatically includes standard deduction of ₹{res['new_regime_std_deduction']:,.0f} and 4% education cess).\n"
                f"- **Old Tax Regime**: Estimated tax is **₹{res['old_regime_tax']:,.0f}** (after your deductions).\n\n"
                f"**Which is better for you?**: The **{res['recommended_regime'].upper()} TAX REGIME** saves you approximately **₹{res['tax_savings']:,.0f}** in taxes.\n\n"
                f"{res['explanation']}\n\n"
                f"*(Tip: Ask 'Explain this simply' if you want a step-by-step breakdown.)*"
            )

        # Investment Comparison Query Detection (Liquid fund vs Bonds vs FD)
        elif any(w in q for w in ["liquid fund", "bond", "fixed deposit", "fd", "invest", "yield"]):
            amount = self._extract_amount(q) or 200000.0
            months = self._extract_months(q) or 12
            params = {
                "amount": amount,
                "time_horizon_months": months,
                "can_lock_funds": "lock" in q or "maturity" in q
            }
            res = AVAILABLE_TOOLS["compare_investments"](params)
            tool_results.append({
                "tool": "compare_investments",
                "summary": f"Compared Liquid Mutual Fund vs Bonds vs FD for ₹{amount:,.0f} over {months} months."
            })
            citations.append("SEBI Mutual Funds Regulations & Fixed Income Guidelines (Liquid Fund vs Corporate Bonds vs FD)")
            content = (
                f"### Investment Instrument Comparison\n\n"
                f"For **₹{amount:,.0f}** over a **{months}-month** period:\n\n"
                f"- **Recommended Option**: **{res['top_recommendation']}**\n"
                f"- **Why**: {res['rationale']}\n\n"
                f"**How the Options Compare**:\n"
            )
            for c in res["comparisons"]:
                content += (
                    f"- **{c['name']}**: Expected Yearly Return ~{c['yield_pct']}%, Estimated Value at End: **₹{c['maturity_value']:,.0f}**. "
                    f"How quickly you can withdraw: {c['liquidity']}. Safety level: {c['credit_risk']}.\n"
                )
            content += f"\n> [!NOTE]\n> {res['disclaimer']}\n\n*(Tip: Ask 'Explain this simply' if you want a beginner-friendly overview.)*"

        # Goal Projection Query Detection
        elif any(w in q for w in ["goal", "save for", "downpayment", "education"]):
            target = self._extract_amount(q) or 1500000.0
            months = self._extract_months(q) or 36
            params = {
                "target_amount": target,
                "time_horizon_months": months,
                "goal_name": "Financial Goal",
                "expected_return_pct": 8.0,
                "expected_inflation_pct": 6.0
            }
            res = AVAILABLE_TOOLS["calculate_goal_plan"](params)
            tool_results.append({
                "tool": "calculate_goal_plan",
                "summary": f"Goal SIP for ₹{target:,.0f} over {months} months: ₹{res['required_monthly_sip']:,.0f}/month required."
            })
            content = (
                f"### Goal Contribution Projection\n\n"
                f"To reach your goal of **₹{target:,.0f}** in **{months} months** (~{months/12:.1f} years):\n\n"
                f"- **Money Needed in Future (adjusted for 6% inflation)**: **₹{res['inflation_adjusted_target']:,.0f}**\n"
                f"- **Monthly Investment Needed**: **₹{res['required_monthly_sip']:,.0f}** per month (assuming an 8.0% yearly growth rate).\n"
                f"- **Total Amount You Invest**: ₹{res['total_contributed']:,.0f}\n"
                f"- **Estimated Growth From Compounding**: ₹{res['projected_wealth_gain']:,.0f}\n\n"
                f"Starting your monthly investment early gives compound growth more time to help fund your goal.\n\n"
                f"*(Tip: Ask 'Explain this simply' to see how compound interest works in real life.)*"
            )

        # Cross-Feature Affordability Query (e.g. "Can I afford a ₹25,000 monthly EMI?", "Can I afford a car of 100000rs in next 3 years?")
        elif "afford" in q and any(w in q for w in ["emi", "loan", "purchase", "car", "bike", "month", "monthly", "year", "years"]):
            if income is None or expenses is None:
                return {
                    "content": (
                        "To evaluate whether you can afford this purchase or loan accurately, please provide your monthly income and expenses "
                        "(e.g. *'I earn ₹80,000 and spend ₹35,000'*). FinPilot calculates affordability directly from verified numbers rather than default estimates."
                    ),
                    "citations": ["FinPilot Zero Default Accuracy Policy"],
                    "tool_invocations": []
                }
            raw_amt = self._extract_amount(q) or 25000.0
            item_type = "emi" if "emi" in q or "loan" in q else "purchase"
            
            # Check if query specifies a timeline (e.g., in 3 years, in next 24 months)
            years_m = re.search(r"(\d+)\s*(?:year|yr)", q)
            months_m = re.search(r"(\d+)\s*month", q)
            target_months = None
            if years_m:
                target_months = max(1, int(years_m.group(1)) * 12)
            elif months_m:
                target_months = max(1, int(months_m.group(1)))

            # If user asks for purchase over a multi-month/year timeline, calculate required monthly savings
            if target_months and target_months > 1 and item_type != "emi":
                monthly_required = round(raw_amt / target_months, 2)
                proposed = monthly_required
                timeline_str = f"{target_months // 12} years" if target_months >= 12 and target_months % 12 == 0 else f"{target_months} months"
                goal_summary = f"₹{raw_amt:,.0f} total goal over {timeline_str} (requires ₹{monthly_required:,.0f}/month savings)"
            else:
                proposed = raw_amt
                goal_summary = f"₹{proposed:,.0f}/month {item_type.upper()}"
                timeline_str = None

            params = {
                "proposed_amount": proposed,
                "item_type": item_type,
                "monthly_income": income,
                "monthly_expenses": expenses,
                "monthly_emi": ctx.get("monthly_emi", 0.0),
                "recurring_monthly_expenses": ctx.get("recurring_monthly_expenses", 0.0),
                "current_savings": savings
            }
            res = AVAILABLE_TOOLS["evaluate_affordability"](params)
            tool_results.append({
                "tool": "evaluate_affordability",
                "summary": f"Evaluated {goal_summary} against ₹{income:,.0f} income and ₹{expenses:,.0f} baseline living expenses."
            })

            title_header = f"### Affordability Assessment: {goal_summary}"
            
            if target_months and target_months > 1:
                deficit_or_surplus = income - expenses - proposed
                if deficit_or_surplus >= 0:
                    rec_text = (
                        f"**Yes, you can afford this!** To buy your ₹{raw_amt:,.0f} target in {timeline_str}, "
                        f"you need to save **₹{proposed:,.0f} each month** (₹{raw_amt:,.0f} ÷ {target_months} months). "
                        f"Your current monthly surplus is ₹{income - expenses:,.0f}, which comfortably covers this contribution."
                    )
                else:
                    needed_cut = abs(deficit_or_surplus)
                    rec_text = (
                        f"To purchase a ₹{raw_amt:,.0f} car in {timeline_str}, you need to save **₹{proposed:,.0f} each month** "
                        f"(₹{raw_amt:,.0f} ÷ {target_months} months). With your current monthly income of ₹{income:,.0f} and "
                        f"living expenses of ₹{expenses:,.0f}, you have a monthly gap of ₹{needed_cut:,.0f}. "
                        f"Trimming just ₹{needed_cut:,.0f}/month from discretionary expenses will put you on track to buy this car on schedule!"
                    )
            else:
                rec_text = res["recommendation"]

            content = (
                f"{title_header}\n\n"
                f"**Verdict**: **{res['status']}**\n\n"
                f"**Financial Breakdown**:\n"
                f"- **Monthly Net Income**: ₹{res['monthly_income']:,.0f}\n"
                f"- **Current Living Expenses**: ₹{res['current_monthly_expenses']:,.0f}\n"
                f"- **Existing Loan EMIs**: ₹{res['existing_monthly_emi']:,.0f}\n"
                f"- **Recurring Bills & Commitments**: ₹{res['existing_recurring_commitments']:,.0f}\n"
                f"- **Current Money Left Over**: ₹{res['current_net_surplus']:,.0f} / month\n"
                f"- **Monthly Target for this Goal**: **₹{proposed:,.0f} / month**\n"
                f"- **Money Left Over After This Target**: **₹{res['revised_net_surplus']:,.0f} / month**\n"
                f"- **Share of Income Spent on Debt (Debt-to-Income / DTI)**: **{res['new_debt_to_income_pct']}%** (Safe target is below 40%)\n"
                f"- **Emergency Cushion Remaining**: **{res['revised_emergency_runway_months']:.1f} months**\n\n"
                f"**Recommendation**:\n"
                f"{rec_text}\n\n"
                f"*(Note: Evaluated across verified monthly cash flows and liquid reserves. If this is a floating-rate loan, budget an additional 1.5% interest buffer.)*\n\n"
                f"*(Tip: Ask 'Explain this simply' if you want a simpler explanation.)*"
            )

        # Recurring Payments & Upcoming Obligations (e.g. "What recurring payments do I have next month?", "upcoming bills", "what are my recurring payments")
        elif any(w in q for w in [
            "recurring", "reccuring", "recuring", "subscription", "subscriptions", "subcription",
            "upcoming bill", "upcoming bills", "upcoming payment", "upcoming payments", "regular bill", "regular bills",
            "fixed expense", "fixed expenses", "fixed income", "review queue", "detected payment", "detected payments",
            "due next month", "due today", "what bills"
        ]) and not any(k in q for k in ["delete", "cancel", "remove", "clear", "wipe", "add", "create", "new", "record"]):
            res_tool = execute_core_tool("get_recurring_commitments", {"filter_type": "all"}, user=user, db=db, user_context=ctx)
            summ = res_tool.get("summary", {})
            confirmed_items = res_tool.get("confirmed_commitments", [])
            upcoming_items = res_tool.get("upcoming_obligations_next_30d", [])
            review_queue = res_tool.get("review_queue_samples", [])
            det_count = res_tool.get("total_detected_count", summ.get("review_queue_detected_count", 0))

            m_exp = summ.get("monthly_fixed_expenses", 0.0)
            m_inc = summ.get("monthly_fixed_income", 0.0)
            net_cf = summ.get("net_recurring_cash_flow", 0.0)
            conf_count = summ.get("active_confirmed_bills_count", len(confirmed_items))

            tool_results.append({
                "tool": "get_recurring_commitments",
                "summary": f"Retrieved {conf_count} confirmed bills (₹{m_exp:,.0f}/mo), {det_count} detected in review queue, net cash flow ₹{net_cf:,.0f}/mo."
            })
            tool_results.append({
                "tool": "get_upcoming_obligations",
                "summary": f"Calculated forward commitments: {len(upcoming_items)} upcoming obligations."
            })
            citations.append("FinPilot Authoritative Recurring Ledger")

            content = (
                f"### Upcoming Obligations & Recurring Commitments\n\n"
                f"- **Monthly Fixed Expenses**: **₹{m_exp:,.0f} / month** ({conf_count} active confirmed bill(s))\n"
                f"- **Monthly Fixed Income**: ₹{m_inc:,.0f} / month\n"
                f"- **Net Recurring Cash Flow**: **₹{net_cf:,.0f} / month**\n"
                f"- **Review Queue**: **{det_count} detected patterns** awaiting your confirmation\n\n"
            )

            if confirmed_items:
                content += "**Confirmed Subscriptions & Bills**:\n"
                for idx, c in enumerate(confirmed_items, 1):
                    freq_str = c.get('frequency', 'monthly').title()
                    status_str = c.get('status', 'confirmed').title()
                    next_d = f" | Next Due: {c.get('next_expected_date')}" if c.get('next_expected_date') else ""
                    content += f"{idx}. **{c.get('name')}**: **₹{c.get('amount', 0):,.0f}** ({freq_str} • {c.get('category')}{next_d} • {status_str})\n"
                content += "\n"
            else:
                content += "*No active confirmed recurring bills registered yet.*\n\n"

            if review_queue:
                content += f"**Detected Candidates Awaiting Review ({det_count} total)**:\n"
                for d in review_queue[:4]:
                    next_d = f" | Expected: {d.get('next_expected_date')}" if d.get('next_expected_date') else ""
                    content += f"- **{d.get('name')}**: ₹{d.get('amount', 0):,.0f} ({d.get('frequency', 'weekly').title()} • Detected across {d.get('detected_cycles', 2)} cycles{next_d})\n"
                content += "*(Review and confirm or dismiss them in the Recurring Payments tab.)*\n\n"

            if upcoming_items:
                content += f"**Upcoming Commitments (Next 30 Days)**:\n"
                for u in upcoming_items[:5]:
                    flag = " ⚠️ Overdue" if u.get("is_overdue") else (f" (Due today)" if u.get("days_until") == 0 else f" (In {u.get('days_until')} days)")
                    sign = "+" if u.get("transaction_type") == "income" else "-"
                    content += f"- **{u.get('expected_date')[:10]}**: {u.get('name')} **{sign}₹{u.get('amount', 0):,.0f}**{flag}\n"
                content += "\n"

            content += "*(Tip: To pause or cancel any commitment, say: 'Pause Netflix' or 'Cancel Prime'.)*"

        # Budget Overspending & Variance Query (e.g. "Why am I overspending?", "Why did I save less this month?")
        elif any(w in q for w in ["overspend", "over budget", "save less", "where did my money go", "spending anomalies"]):
            res = AVAILABLE_TOOLS["find_overspending"](ctx)
            tool_results.append({
                "tool": "find_overspending",
                "summary": res["summary"]
            })
            content = (
                f"### Spending Variance & Overspending Diagnostic\n\n"
                f"{res['summary']}\n\n"
            )
            if res["overspent_budgets"]:
                content += "**Categories Where You Spent More Than Planned**:\n"
                for o in res["overspent_budgets"]:
                    content += f"- {o}\n"
                content += "\n"
            if res["anomalous_spikes"]:
                content += "**Unusual Spending Spikes**:\n"
                for a in res["anomalous_spikes"]:
                    content += f"- **{a['category']}**: {a['explanation']} (Difference: {a['deviation_pct']:+.1f}%)\n"
                content += "\n"
            content += (
                f"**Suggested Action**:\n"
                f"Review discretionary spending in over-budget categories. "
                f"Setting spending alerts in the Budget view helps keep your month-end cash flow positive.\n\n"
                f"*(Tip: Ask 'Explain this simply' if you would like practical tips to save on these categories.)*"
            )

        # Debt & Creditor Query: "tell me what is the debt amount and for whom i want to pay", "who do i owe", "what is my debt"
        elif any(w in q for w in ["debt amount", "whom i want to pay", "who do i owe", "what are my debts", "tell me my debts", "what is my debt", "list of debts", "my loans", "debt payoff", "total debt", "list debts", "receivable", "lent to others", "money i have lent", "show all money"]):
            filter_t = "receivables" if ("receivable" in q or "lent" in q or "owes me" in q) else ("debts" if ("debt" in q or "owe" in q or "loan" in q) else "all")
            res_tool = execute_core_tool("get_debt_and_liabilities", {"filter_type": filter_t}, user=user, db=db, user_context=ctx)
            debts = res_tool.get("debts", [])
            liabilities = debts
            receivables = res_tool.get("receivables", [])
            total_debt = res_tool.get("total_debt_principal", 0.0)
            total_emi = res_tool.get("total_monthly_emi", 0.0)

            tool_results.append({
                "tool": "get_debt_and_liabilities",
                "summary": f"Retrieved {len(debts)} debt liabilities (₹{total_debt:,.0f}) and {len(receivables)} receivables via relational ledger."
            })
            citations.append("FinPilot Authoritative Debt Registry")

            if filter_t == "receivables" or any(w in q for w in ["lent", "owes me", "receivable"]):
                if not receivables:
                    content = "📋 **Money Lent to Others (Receivables)**\n\nYou have no outstanding money lent to others."
                else:
                    total_rec = sum(float(r.get("principal", 0.0)) for r in receivables)
                    items_str = "\n".join([
                        f"• **{r.get('counterparty') or r.get('name')}**: ₹{_format_inr(float(r.get('principal', 0.0)))} "
                        f"({float(r.get('interest_rate_pct', 0.0))}% {r.get('interest_period', 'monthly')}, Status: {(r.get('status', 'active')).title()})"
                        for r in receivables
                    ])
                    content = (
                        f"📋 **Money Lent to Others (Receivables)**\n\n"
                        f"{items_str}\n\n"
                        f"**Total Outstanding Receivables:** ₹{_format_inr(total_rec)}"
                    )
            elif liabilities:
                content = (
                    f"### Debt & Repayment Summary\n\n"
                    f"- **Total Outstanding Debt**: **₹{_format_inr(total_debt)}**\n"
                    f"- **Total Monthly EMI Obligation**: **₹{_format_inr(total_emi)} / month**\n"
                    f"- **Active Loans & Creditors Count**: **{len(liabilities)}**\n\n"
                    f"**Whom You Need to Pay (Creditor Breakdown)**:\n\n"
                )
                for idx, item in enumerate(liabilities, 1):
                    name = item.get("name", f"Loan #{idx}")
                    p_amt = float(item.get("principal", 0.0))
                    emi = float(item.get("monthly_emi", 0.0))
                    rate = float(item.get("interest_rate_pct", 0.0))
                    rem = item.get("remaining_months", 12)
                    content += (
                        f"**{idx}. {name}**\n"
                        f"- **Outstanding Balance to Pay**: **₹{_format_inr(p_amt)}**\n"
                        f"- **Monthly EMI**: ₹{_format_inr(emi)}/month\n"
                        f"- **Interest Rate**: {rate:.1f}% p.a.\n"
                        f"- **Remaining Tenure**: {rem} months\n\n"
                    )

                # Strategy recommendation
                highest_rate = max(liabilities, key=lambda x: float(x.get("interest_rate_pct", 0.0)))
                lowest_bal = min(liabilities, key=lambda x: float(x.get("principal", 0.0)))
                content += (
                    f"**Recommended Repayment Strategy**:\n"
                    f"- **Avalanche Method (Saves most money)**: Prioritize extra payments to **{highest_rate.get('name')}** (highest interest rate at {float(highest_rate.get('interest_rate_pct', 0)):.1f}%).\n"
                    f"- **Snowball Method (Quickest wins)**: Clear **{lowest_bal.get('name')}** first (smallest balance of ₹{float(lowest_bal.get('principal', 0)):,.0f}) to free up monthly cash flow.\n\n"
                    f"*(Tip: Ask 'Can I afford an extra ₹5,000 prepayment?' to simulate how much faster you can become debt-free.)*"
                )
            else:
                content = (
                    f"### Debt Standing: Zero Liabilities Recorded\n\n"
                    f"You currently have **₹0 in recorded debt liabilities** (no active loans, credit card balances, or EMIs registered).\n\n"
                    f"- **Total Outstanding Debt**: **₹0.00**\n"
                    f"- **Monthly EMI Outflow**: **₹0.00 / month**\n\n"
                    f"If you have an active loan (such as a Home Loan, Car Loan, Education Loan, or Credit Card balance), "
                    f"you can add it right now by saying:\n"
                    f"- *'Add home loan of ₹25,00,000 at 8.5% for 180 months'*\n"
                    f"- *'Add car loan of ₹6,00,000 at 9.2% for 48 months'*\n\n"
                    f"I will stage the record and ask for your confirmation before adding it to your payoff tracker."
                )

        # Financial Goals Summary Query
        elif any(w in q for w in ["what are my goals", "list my goals", "my financial goals", "tell me my goals", "goals summary", "how are my goals"]):
            goals = ctx.get("active_goals", [])
            total_target = ctx.get("total_goals_target", 0.0)
            total_saved = ctx.get("total_goals_saved", 0.0)
            citations.append("FinPilot Goal Feasibility Engine")

            if goals:
                content = (
                    f"### Your Active Financial Goals\n\n"
                    f"- **Total Target Across All Goals**: **₹{total_target:,.0f}**\n"
                    f"- **Total Amount Saved So Far**: **₹{total_saved:,.0f}** "
                    f"({(total_saved / total_target * 100) if total_target > 0 else 0:.1f}% overall progress)\n"
                    f"- **Active Goals Count**: **{len(goals)}**\n\n"
                    f"**Goal Progress Breakdown**:\n\n"
                )
                for idx, g in enumerate(goals, 1):
                    t_amt = float(g.get("target_amount", 0.0))
                    c_amt = float(g.get("current_amount", 0.0))
                    prog = float(g.get("progress_pct", 0.0))
                    req_sip = float(g.get("required_monthly_savings", 0.0))
                    t_date = g.get("target_date", "Not set")
                    content += (
                        f"**{idx}. {g.get('name')}**\n"
                        f"- **Target Amount**: ₹{t_amt:,.0f} by {t_date}\n"
                        f"- **Current Saved**: ₹{c_amt:,.0f} ({prog:.1f}% reached)\n"
                        f"- **Monthly Savings Needed**: **₹{req_sip:,.0f} / month**\n\n"
                    )
                content += "*(Tip: You can say 'Add financial goal of ₹2,00,000 for vacation by 2027' to create a new goal.)*"
            else:
                content = (
                    f"### Financial Goals: No Active Goals Set\n\n"
                    f"You have not set any tracked financial goals yet.\n\n"
                    f"Setting clear goals helps FinPilot calculate exactly how much you need to save each month. "
                    f"You can create one by saying:\n"
                    f"- *'Add financial goal of ₹5,00,000 for emergency fund by 2026'*\n"
                    f"- *'Create vacation goal of ₹1,50,000 by December 2026'*\n\n"
                    f"I will prepare the proposal and ask for your confirmation."
                )

        # Overall Multi-Tab Financial Summary: "overall summary", "summary of everything", "tell me everything"
        elif any(w in q for w in ["overall summary", "tell me overall summary", "give me overall summary", "financial summary", "complete summary", "summary of everything", "tell me everything", "summary of my finances", "all tabs summary"]):
            res_ov = AVAILABLE_TOOLS["get_financial_overview"](ctx)
            res_nw = AVAILABLE_TOOLS["get_net_worth"](ctx)
            accounts = ctx.get("bank_accounts", [])
            liabilities = ctx.get("liabilities_list", [])
            recurring = ctx.get("recurring_commitments", [])
            goals = ctx.get("active_goals", [])

            tool_results.append({
                "tool": "get_financial_overview",
                "summary": res_ov["summary"]
            })
            tool_results.append({
                "tool": "get_net_worth",
                "summary": res_nw["summary"]
            })
            citations.append("FinPilot Unified Multi-Domain Intelligence Engine")

            content = (
                f"### Complete Overall Financial Summary\n\n"
                f"Here is your high-level financial overview across all connected accounts, budgets, debts, and goals:\n\n"
                f"#### 1. Net Worth & Assets\n"
                f"- **Estimated Net Worth**: **₹{res_nw['net_worth']:,.0f}**\n"
                f"- **Total Assets**: ₹{res_nw['total_assets']:,.0f} (Liquid Bank Reserves: ₹{ctx.get('verified_bank_balance', 0.0):,.0f} across {len(accounts)} accounts | Investments: ₹{ctx.get('manual_assets_total', 0.0):,.0f})\n"
                f"- **Total Liabilities (Debt)**: **₹{res_nw['total_liabilities']:,.0f}** across {len(liabilities)} loans\n\n"
                f"#### 2. Monthly Cash Flow & Burn\n"
                f"- **Monthly Income**: ₹{res_ov['monthly_income']:,.0f}\n"
                f"- **Monthly Living Expenses**: ₹{res_ov['monthly_expenses']:,.0f}\n"
                f"- **Monthly Loan EMIs**: ₹{res_ov['monthly_emi']:,.0f}\n"
                f"- **Net Monthly Surplus Left Over**: **₹{res_ov['net_monthly_surplus']:,.0f} / month**\n"
                f"- **Savings Rate**: **{res_ov['savings_rate_pct']}%** (Target: ≥ 20%)\n"
                f"- **Emergency Cushion**: **{res_ov['emergency_runway_months']:.1f} months** of living expenses covered\n\n"
                f"#### 3. Debts & Who You Owe\n"
            )
            if liabilities:
                content += f"- **Outstanding Debt**: ₹{res_nw['total_liabilities']:,.0f} ({len(liabilities)} loans, ₹{res_ov['monthly_emi']:,.0f}/mo EMI)\n"
                for l_item in liabilities[:3]:
                    content += f"  • **{l_item.get('name')}**: ₹{float(l_item.get('principal', 0)):,.0f} balance (EMI: ₹{float(l_item.get('monthly_emi', 0)):,.0f}/mo @ {float(l_item.get('interest_rate_pct', 0)):.1f}%)\n"
            else:
                content += "- **Zero Debts**: You have no active loans or debt liabilities recorded.\n"

            content += f"\n#### 4. Recurring Bills & Subscriptions\n"
            if recurring:
                content += f"- **Monthly Commitments**: ₹{ctx.get('recurring_monthly_expenses', 0.0):,.0f}/month across {len(recurring)} active subscriptions and bills.\n"
            else:
                content += "- No recurring subscriptions detected yet.\n"

            content += f"\n#### 5. Tracked Financial Goals\n"
            if goals:
                content += f"- **Active Goals**: {len(goals)} goals (Total target: ₹{ctx.get('total_goals_target', 0.0):,.0f} | Saved: ₹{ctx.get('total_goals_saved', 0.0):,.0f})\n"
            else:
                content += "- No active goals set yet. Say *'Add financial goal'* to start tracking one.\n"

            content += (
                f"\n**Health Status**: **{res_ov['status']}**.\n\n"
                f"*(Tip: Ask 'Can I afford a ₹25,000 monthly EMI?' or 'How do I optimize my taxes?' to explore further.)*"
            )

        # Net Worth & Financial Health Overview (e.g. "What is my net worth?", "Financial health overview")
        elif any(w in q for w in ["net worth", "financial health", "financial overview", "my standing"]):
            res_ov = AVAILABLE_TOOLS["get_financial_overview"](ctx)
            res_nw = AVAILABLE_TOOLS["get_net_worth"](ctx)
            tool_results.append({
                "tool": "get_financial_overview",
                "summary": res_ov["summary"]
            })
            tool_results.append({
                "tool": "get_net_worth",
                "summary": res_nw["summary"]
            })
            content = (
                f"### Financial Standing & Net Worth Overview\n\n"
                f"- **Estimated Net Worth (What You Own Minus What You Owe)**: **₹{res_nw['net_worth']:,.0f}** (Assets: ₹{res_nw['total_assets']:,.0f} | Debts: ₹{res_nw['total_liabilities']:,.0f})\n"
                f"- **Monthly Take-Home Income**: ₹{res_ov['monthly_income']:,.0f}\n"
                f"- **Monthly Living Costs**: ₹{res_ov['monthly_expenses']:,.0f}\n"
                f"- **Money Left Over Each Month (Surplus)**: **₹{res_ov['net_monthly_surplus']:,.0f}** (Savings Rate: **{res_ov['savings_rate_pct']}%**)\n"
                f"- **Emergency Savings Available**: ₹{res_ov['liquid_savings']:,.0f} ({res_ov['emergency_runway_months']:.1f} months covered)\n"
                f"- **Debt-to-Income Share**: {res_ov['debt_to_income_pct']}%\n\n"
                f"**Health Summary**: **{res_ov['status']}**.\n"
                f"Your foundation is solid. Keeping an emergency cushion while steadily investing surplus ensures steady financial growth.\n\n"
                f"*(Tip: Ask 'Explain this simply' if you would like any of these numbers explained in plain English.)*"
            )

        # Bank Accounts & Liquid Balances Query (e.g. "what is the current account balance", "what is my balance", "how much money do i have")
        elif any(w in q for w in [
            "balance", "balence", "curent account", "current account", "bank account", "bank balance",
            "account balance", "in my account", "in my bank", "liquid balance", "liquid cash",
            "how much money", "my cash", "savings balance", "how much in bank"
        ]):
            target_bank = None
            for b_name in ["canara", "sbi", "state bank", "hdfc", "icici", "axis", "kotak", "pnb"]:
                if b_name in q:
                    target_bank = b_name
                    break

            res_tool = execute_core_tool("get_account_balances", {"bank_name": target_bank}, user=user, db=db, user_context=ctx)
            accounts = res_tool.get("accounts", [])
            total_verified = float(res_tool.get("total_liquid_balance", 0.0))
            if not accounts and ctx.get("bank_accounts"):
                accounts = ctx.get("bank_accounts", [])
                total_verified = sum(float(a.get("balance", 0.0)) for a in accounts)
            current_savings = float(ctx.get("verified_bank_balance", 0.0) or ctx.get("current_savings", 0.0))
            effective_balance = total_verified if total_verified > 0 else current_savings

            tool_results.append({
                "tool": "get_account_balances",
                "summary": f"Retrieved verified bank holdings: {len(accounts)} accounts totaling ₹{effective_balance:,.0f}."
            })
            citations.append("Deposit Insurance and Credit Guarantee Corporation (DICGC) Act, 1961 (Coverage up to ₹5,00,000 per depositor)")

            display_accounts = accounts
            if target_bank and accounts:
                matched_accs = [a for a in accounts if target_bank in a.get("institution", "").lower()]
                if matched_accs:
                    display_accounts = matched_accs

            if display_accounts:
                target_title = f"{target_bank.upper()} " if target_bank else ""
                content = (
                    f"### Verified {target_title}Bank Account Balance\n\n"
                    f"**Available Liquid Balance**: **₹{sum(float(a.get('balance', 0.0)) for a in display_accounts):,.2f}** "
                    f"across **{len(display_accounts)}** account(s).\n\n"
                    f"**Account Breakdown**:\n"
                )
                for idx, acc in enumerate(display_accounts, 1):
                    bal = float(acc.get("balance", 0.0))
                    inst = acc.get("institution", "Bank Account")
                    mask = acc.get("account_masked", "XXXX")
                    acc_type = (acc.get("account_type") or "Savings").replace("_", " ").title()
                    status = acc.get("status", "synced").title()
                    content += f"**{idx}. {inst}** ({acc_type} ••{mask[-4:] if len(mask) >= 4 else mask})\n"
                    content += f"- **Closing / Current Balance**: **₹{bal:,.2f}**\n"
                    content += f"- **Status**: {status}\n\n"
            else:
                content = (
                    f"### Account Balance Summary\n\n"
                    f"**Current Liquid Reserves**: **₹{effective_balance:,.0f}**\n\n"
                    f"*(Note: You currently have no linked bank accounts via Account Aggregator or uploaded statements. You can link your bank or upload a bank statement PDF in the Dashboard to track your real-time verified live balances.)*\n\n"
                )

            content += (
                f"**Safety & Protection Note**:\n"
                f"Under the **DICGC Act (RBI)**, each depositor in an insured bank is protected up to **₹5,00,000** for both principal and interest.\n\n"
                f"*(Tip: Ask 'What bills or subscriptions do I have coming up?' or 'Can I afford a purchase?' to plan your spending!)*"
            )

        # Statutory Ground Truth / RAG Query (Tax slabs, liquid funds, regulations, deductions)
        elif retrieved_docs:
            primary_doc = retrieved_docs[0]
            fy_str = primary_doc.get("fy") or "2025-26"
            content = (
                f"### {primary_doc['title']}\n\n"
                f"{primary_doc['content']}\n\n"
                f"*Source: {primary_doc['source']} ({primary_doc['citation']}) | Applicable FY: {fy_str}*"
            )
            return {
                "content": content,
                "citations": [f"{d['title']} ({d['citation']})" for d in retrieved_docs],
                "tool_invocations": tool_results,
                "found": True,
                "used": list(range(1, len(retrieved_docs) + 1))
            }

        # General Financial Greeting or Missing Statutory Record
        else:
            is_greeting = any(w in q for w in ["hi", "hello", "hey", "greetings", "good morning", "good evening", "who are you", "what can you do", "help"])
            if is_greeting or not q:
                content = (
                    f"Hello! I am your **FinPilot AI Financial Assistant**.\n\n"
                    f"I connect directly to your verified financial information (bank accounts, regular bills, budgets, and tax profile) "
                    f"to help you plan, save, and make smart money decisions—in plain, simple English.\n\n"
                    f"**Here are a few things you can ask me**:\n"
                    f"1. *'Can I afford a ₹25,000 monthly car EMI?'*\n"
                    f"2. *'What bills or subscriptions do I have coming up next month?'*\n"
                    f"3. *'Why am I overspending, and where did my money go?'*\n"
                    f"4. *'What is my net worth and how healthy are my finances?'*\n"
                    f"5. *'Compare the New vs Old Tax Regime for a 15 LPA salary.'*\n"
                    f"6. *'How much do I need to invest each month to buy a home in 3 years?'*\n\n"
                    f"*(If any term ever feels technical, just reply 'Explain this simply'!)*\n\n"
                    f"What financial decision can we explore today?"
                )
            else:
                content = (
                    "### Statutory Knowledge Search: No Record Found\n\n"
                    "I do not have verified statutory documents or personal transaction records covering this inquiry in my regulatory database. "
                    "FinPilot strictly grounds financial advice in official Indian Income Tax, RBI, and SEBI regulations and does not answer from pre-training memory or invent policies.\n\n"
                    "Please consult official regulatory portals (such as [incometaxindia.gov.in](https://incometaxindia.gov.in) or [rbi.org.in](https://rbi.org.in)) or a licensed Chartered Accountant."
                )

        return {
            "content": content,
            "citations": citations,
            "tool_invocations": tool_results
        }

    def _extract_amount_after_keywords(self, text: str, keywords: List[str]) -> Optional[float]:
        for kw in keywords:
            m = re.search(rf"{kw}\s*(?:of|is|around|about)?\s*₹?\s*(\d+(?:\.\d+)?)\s*(?:lakhs?|lakh|lpa|lac|lacs)", text)
            if m:
                return float(m.group(1)) * 100000.0
            m2 = re.search(rf"{kw}\s*(?:of|is|around|about)?\s*₹?\s*(\d+(?:,\d{{2,3}})*(?:\.\d+)?)", text)
            if m2:
                raw = m2.group(1).replace(",", "")
                try:
                    val = float(raw)
                    if val >= 500:
                        return val
                except ValueError:
                    pass
        return None

    def _extract_amount(self, text: str) -> Optional[float]:
        # 1. Lakhs and Crores
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:lakhs?|lakh|lpa|lac|lacs|cr|crores?)", text, re.IGNORECASE)
        if m:
            mult = 10000000.0 if "cr" in m.group(0).lower() else 100000.0
            return float(m.group(1)) * mult

        # 2. Currency symbol / code prefixed
        m_curr = re.search(r"(?:₹|rs\.?|inr)\s*(\d+(?:,\d{2,3})*(?:\.\d+)?)", text, re.IGNORECASE)
        if m_curr:
            try:
                return float(m_curr.group(1).replace(",", ""))
            except ValueError:
                pass

        # 3. Comma-separated numeric amounts (e.g. 50,000 or 1,50,000)
        m_comma = re.search(r"\b(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?)\b", text)
        if m_comma:
            try:
                return float(m_comma.group(1).replace(",", ""))
            except ValueError:
                pass

        # 4. Action verb + amount e.g. 'costing 50000', 'price 8000', 'budget 25000', 'save 10000', 'investment of 75000'
        m_verb = re.search(r"(?:costing|cost|price|budget|worth|target|save|saving|spend|spending|earn|earning|loan|debt|deposit|received?|paid|invest|investment|invested|amount)\s+(?:of\s+)?(\d+(?:\.\d+)?)\b(?!\s*(?:years?|yrs?|months?|mos?|days?|hours?|%|am\b|pm\b))", text, re.IGNORECASE)
        if m_verb:
            try:
                val = float(m_verb.group(1))
                if not (2000 <= val <= 2099):
                    return val
            except ValueError:
                pass

        # 5. Standalone 4+ digit numeric amount fallback (e.g. 75000)
        m_standalone = re.search(r"\b(\d{4,9}(?:\.\d+)?)\b(?!\s*(?:years?|yrs?|months?|mos?|days?|hours?|%|am\b|pm\b))", text)
        if m_standalone:
            try:
                val = float(m_standalone.group(1))
                if not (2000 <= val <= 2099):
                    return val
            except ValueError:
                pass

        return None

    def _extract_months(self, text: str) -> Optional[int]:
        m_yr = re.search(r"(\d+)\s*(?:years?|yrs?)", text)
        if m_yr:
            return int(m_yr.group(1)) * 12
        m_mo = re.search(r"(\d+)\s*(?:months?|mos?)", text)
        if m_mo:
            return int(m_mo.group(1))
        return None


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
            user_id = user_context.get("user_id") if user_context else None
            rag_top_k = getattr(settings, "RAG_TOP_K", 4)
            retrieved_docs = KnowledgeRetriever.search(query, top_k=rag_top_k, use_reranker=True, user_id=user_id)

            is_user_finance_query = (
                bool(user_context and (
                    user_context.get("bank_accounts") or
                    user_context.get("statement_batches") or
                    user_context.get("monthly_income") or
                    user_context.get("total_debt") or
                    user_context.get("recent_transactions_count") or
                    user_context.get("statement_summary")
                )) and any(w in query.lower() for w in [
                    "balance", "statement", "canara", "sbi", "hdfc", "icici", "axis", "bank", "account",
                    "spend", "spent", "spending", "income", "salary", "expense", "expenses", "transaction",
                    "transactions", "debt", "emi", "afford", "budget", "save", "saving", "net worth", "surplus",
                    "receive", "received", "send", "sent", "pay", "paid", "transfer", "transferred", "credit", "credited",
                    "debit", "debited", "got", "from", "to", "amount", "last"
                ])
            )

            is_financial_inquiry = is_user_finance_query or any(w in query.lower() for w in [
                "nps", "pension", "hra", "gold", "sgb", "ppf", "insurance", "lic",
                "liquid fund", "bond", "fixed deposit", "fd", "tax", "salary", "slab", "80c", "115bac",
                "regime", "invest", "investment", "yield", "fire", "retire", "retirement", "afford", "emi", "loan", "debt",
                "borrow", "borrowed", "lent", "lend", "goal", "goals", "summary", "overall", "holding", "asset", "assets",
                "transaction", "transactions", "record", "add", "create", "balance", "spend", "expense", "pay", "payment",
                "recurring", "reccuring", "recuring", "subscription", "subcription", "subscriptions", "bill", "bills", "cancel", "cancle", "pause", "delete", "delet", "remove", "clear", "clearr", "payent", "payents",
                "repay", "settle", "due", "upcoming", "receive", "received", "send", "sent", "paid", "amount", "transfer", "transferred"
            ])

            # If nothing passes threshold and not a financial query, short-circuit
            if not retrieved_docs and not is_financial_inquiry:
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
                "2. Ground your response STRICTLY in the provided numbered chunks and verified User Financial Context.\n"
                "3. If a chunk's Financial Year differs from the year asked, state which year the figure applies to.\n"
                "4. When answering questions about user bank accounts, statements, balances, or transactions, cite the verified figures from the provided chunks and User Financial Context.\n"
                "5. Return a valid JSON object matching this schema:\n"
                "{\n"
                '  "found": true,\n'
                '  "answer": "your factual response in clear plain English",\n'
                '  "used": [1, 2]\n'
                "}\n"
            )

            context_str = f"User Financial Context: {user_context}" if user_context else ""
            date_context = (
                f"\n\nCURRENT DATE GROUNDING:\n"
                f"Today is {date.today().strftime('%B %d, %Y')} (Current Year: {date.today().year}). "
                f"Compute all goal horizons and timelines strictly relative to today. For example, a target in 2027 is approximately 12 to 14 months away, NOT 48 months or 4 years.\n"
            )

            system_instruction = FINPILOT_SYSTEM_INSTRUCTION + date_context + statutory_context
            prompt = f"{context_str}\nUser Question: {query}" if context_str else f"User Question: {query}"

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

            # 1. Retrieve-First Statutory Context
            user_id = user_context.get("user_id") if user_context else None
            rag_top_k = getattr(settings, "RAG_TOP_K", 4)
            retrieved_docs = KnowledgeRetriever.search(query, top_k=rag_top_k, use_reranker=True, user_id=user_id)

            is_user_finance_query = (
                bool(user_context and (
                    user_context.get("bank_accounts") or
                    user_context.get("statement_batches") or
                    user_context.get("monthly_income") or
                    user_context.get("total_debt") or
                    user_context.get("recent_transactions_count") or
                    user_context.get("statement_summary")
                )) and any(w in query.lower() for w in [
                    "balance", "statement", "canara", "sbi", "hdfc", "icici", "axis", "bank", "account",
                    "spend", "spent", "spending", "income", "salary", "expense", "expenses", "transaction",
                    "transactions", "debt", "emi", "afford", "budget", "save", "saving", "net worth", "surplus",
                    "receive", "received", "send", "sent", "pay", "paid", "transfer", "transferred", "credit", "credited",
                    "debit", "debited", "got", "from", "to", "amount", "last"
                ])
            )

            is_financial_inquiry = is_user_finance_query or any(w in query.lower() for w in [
                "nps", "pension", "hra", "gold", "sgb", "ppf", "insurance", "lic",
                "liquid fund", "bond", "fixed deposit", "fd", "tax", "salary", "slab", "80c", "115bac",
                "regime", "invest", "investment", "yield", "fire", "retire", "retirement", "afford", "emi", "loan", "debt",
                "borrow", "borrowed", "lent", "lend", "goal", "goals", "summary", "overall", "holding", "asset", "assets",
                "transaction", "transactions", "record", "add", "create", "balance", "spend", "expense", "pay", "payment",
                "recurring", "reccuring", "recuring", "subscription", "subcription", "subscriptions", "bill", "bills", "cancel", "cancle", "pause", "delete", "delet", "remove", "clear", "clearr", "payent", "payents",
                "repay", "settle", "due", "upcoming", "receive", "received", "send", "sent", "paid", "amount", "transfer", "transferred"
            ])

            # If nothing passes threshold and not a financial query, short-circuit
            if not retrieved_docs and not is_financial_inquiry:
                return {
                    "content": "I could not find official statutory or regulatory documentation covering this inquiry. As an AI financial assistant, I only provide verified financial information grounded in official Income Tax Act, RBI, SEBI, or PFRDA sources.",
                    "citations": [],
                    "tool_invocations": [],
                    "provider": "groq",
                    "model": self.model_name,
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
                "2. When answering user questions about bank accounts, balances, transactions, debts, tax, or affordability, call the provided tools.\n"
                "3. Ground all calculations strictly in tool responses or verified context; NEVER invent numbers, rates, or default assumptions.\n"
                "4. If required user data (such as monthly income or expenses) is missing, ask the user directly to provide it.\n"
                "5. Present your final answer in clear, empathetic everyday English using markdown formatting.\n"
            )

            # Clean Prompt Architecture: Do not paste raw database dumps into prompt.
            # Instead, instruct the model to query live database records via tools.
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
                f"you MUST call the corresponding tool (search_knowledge_base, get_account_balances, search_transactions, get_debt_and_liabilities, "
                f"get_recurring_commitments, calculate_tax, calculate_fire_plan, run_affordability, or propose_financial_action)."
            )

            date_context = (
                f"\n\nCURRENT DATE GROUNDING:\n"
                f"Today is {date.today().strftime('%B %d, %Y')} (Current Year: {date.today().year}). "
                f"Compute all goal horizons and timelines strictly relative to today. For example, a target in 2027 is approximately 12 to 14 months away, NOT 48 months or 4 years.\n"
            )

            system_instruction = FINPILOT_SYSTEM_INSTRUCTION + date_context + statutory_context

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
            last_err = None
            tool_invocations = []
            pending_action_data = None
            last_tool_res = None

            for m in candidate_models:
                try:
                    payload = {
                        "model": m,
                        "messages": messages,
                        "temperature": 0.1,
                        "max_tokens": 2048,
                        "tools": CORE_TOOLS_JSON_SCHEMA,
                        "tool_choice": "auto"
                    }
                    with httpx.Client(timeout=self.timeout_seconds) as client:
                        r = client.post(
                            "https://api.groq.com/openai/v1/chat/completions",
                            headers=headers,
                            json=payload
                        )
                    if r.status_code == 200:
                        data = r.json()
                        choice = data["choices"][0]
                        msg = choice.get("message", {})
                        tool_calls = msg.get("tool_calls", [])

                        if tool_calls:
                            # Model requested tool call(s)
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

                            follow_payload = {
                                "model": m,
                                "messages": messages,
                                "temperature": 0.1,
                                "max_tokens": 2048
                            }
                            follow_success = False
                            for attempt in range(3):
                                try:
                                    with httpx.Client(timeout=self.timeout_seconds) as client:
                                        r2 = client.post(
                                            "https://api.groq.com/openai/v1/chat/completions",
                                            headers=headers,
                                            json=follow_payload
                                        )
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
                                        used_model = m
                                        follow_success = True
                                        break
                                    elif r2.status_code == 429:
                                        try:
                                            from app.ai.gateway import RateLimitManager
                                            RateLimitManager.mark_provider_rate_limited("groq", duration=60.0)
                                        except Exception:
                                            pass
                                        retry_after_hdr = r2.headers.get("Retry-After")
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

                            if not follow_success:
                                raise ProviderUnavailable("The assistant is busy, please try again in a minute")
                            break
                        else:
                            resp_text = msg.get("content")
                            used_model = m
                            break
                    elif r.status_code in [404, 400, 429]:
                        last_err = Exception(f"Groq model {m} error: {r.status_code} {r.text}")
                        continue
                    else:
                        raise Exception(f"Groq API returned HTTP {r.status_code}: {r.text}")
                except ProviderUnavailable:
                    raise
                except Exception as ex:
                    last_err = ex
                    continue

            if not resp_text:
                raise last_err or ValueError("Received empty content from Groq API")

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

            if pending_action_data and pending_action_data.get("preview"):
                prev = pending_action_data.get("preview", {})
                items_str = "\n".join([f"- **{it['label']}**: {it['value']}" for it in prev.get("items", [])])
                action_type = pending_action_data.get("action_type", "action")
                summary_line = f"{prev.get('summary', '').strip()}\n\n" if prev.get('summary') and prev.get('summary').strip() != prev.get('title', '').strip() else ""
                review_block = (
                    f"### Action Proposal: {prev.get('title', action_type)}\n\n"
                    f"{summary_line}"
                    f"**Review Details**:\n"
                    f"{items_str}\n\n"
                    f"> [!IMPORTANT]\n"
                    f"> {prev.get('disclaimer', '')}\n\n"
                    f"This action is prepared and awaiting your confirmation. Would you like me to confirm and execute this change, or cancel? Please review the details and click the **Confirm** button on the card above to execute this change, or click Cancel."
                )
                if "Action Proposal:" not in final_answer:
                    cleaned_intro = clean_action_response(final_answer, prev)
                    if cleaned_intro:
                        final_answer = f"{cleaned_intro}\n\n{review_block}"
                    else:
                        final_answer = review_block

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

    # Explicit mock requested or test environment
    is_pytest = "pytest" in sys.modules or getattr(settings, "ENV", "").lower() == "test"
    if provider in ["mock", "mock_only"]:
        return MockAIProvider()
    if is_pytest and provider not in ["groq", "gemini", "gateway", "openrouter"]:
        return MockAIProvider()

    # Safe Gateway provider (Dynamic Multi-Model Failover & Rate Limiting Manager)
    if provider in ["gateway", "auto", "openrouter"] or (openrouter_key and provider not in ["groq", "gemini", "mock", "mock_only"]):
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

    # Gemini provider (configured explicitly via LLM_PROVIDER="gemini")
    if (provider == "gemini" or not provider or provider == "auto") and gemini_key:
        model_name = getattr(settings, "LLM_MODEL_MAIN", settings.LLM_MODEL)
        if not model_name or "2.5" in str(model_name) or "qwen" in model_name or "llama" in model_name:
            model_name = "gemini-1.5-flash"
        return GeminiAIProvider(
            api_key=gemini_key,
            model_name=model_name,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS
        )

    # Fallback to Mock provider for local offline operation
    return MockAIProvider()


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
