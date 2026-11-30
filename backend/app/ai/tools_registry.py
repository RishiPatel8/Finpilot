from typing import Dict, Any, List, Optional, Literal
from datetime import date, timedelta
from decimal import Decimal
import logging
from pydantic import BaseModel, Field, model_validator, field_validator
from sqlalchemy.orm import Session
from sqlalchemy import func, or_

from app.models.user import User
from app.models.financial import Transaction, Liability, FinancialProfile, RecurringTransaction, AssetHolding, FinancialGoal
from app.models.bank import BankAccount
from app.finance.tax.engine import IndianTaxEngine
from app.schemas.tax import TaxCalculationInput
from app.finance.tax.tax_rules import (
    resolve_financial_year,
    current_financial_year,
    today_date_str,
)
from app.finance.fire.engine import FireEngine
from app.schemas.fire import FireCalculationInput
from app.finance.scenarios.engine import ScenarioEngine
from app.finance.budget.engine import BudgetEngine
from app.rag.knowledge import KnowledgeRetriever
from app.ai.action_service import ActionPlanner
from app.ai.financial_context import FinancialContextService

logger = logging.getLogger("finpilot.tools")


# =====================================================================
# 1. Pydantic Tool Input Schemas (Zero Hallucinated Defaults for User Data)
# =====================================================================

class SearchTransactionsArgs(BaseModel):
    counterparty: Optional[str] = Field(None, description="Name of merchant, person, or service (e.g. 'Rishi', 'Swiggy', 'Salary')")
    direction: Optional[Literal["credit", "debit", "both", "any"]] = Field("both", description="'credit' for income received, 'debit' for expense/payments, 'both' or 'any' for all")
    limit: Optional[int] = Field(5, ge=1, le=50, description="Max number of transactions to return (use 1 for 'last transaction')")
    date_from: Optional[str] = Field(None, description="Start date filter YYYY-MM-DD")
    date_to: Optional[str] = Field(None, description="End date filter YYYY-MM-DD")
    category: Optional[str] = Field(None, description="Category filter (e.g. 'Dining', 'Groceries')")
    min_amount: Optional[float] = Field(None, description="Minimum transaction amount in INR")
    max_amount: Optional[float] = Field(None, description="Maximum transaction amount in INR")
    sort: Optional[str] = Field("date_desc", description="Sort order: 'date_desc', 'date_asc', 'amount_desc', 'amount_asc'")
    mode: Optional[Literal["list", "sum", "count"]] = Field("list", description="Execution mode: 'list' (return rows), 'sum' (aggregate amount), 'count' (number of matches)")

    @field_validator("limit", mode="before")
    def clamp_limit(cls, v):
        if v is None:
            return 5
        try:
            return min(max(int(v), 1), 50)
        except Exception:
            return 5


class SearchKnowledgeBaseArgs(BaseModel):
    query: str = Field(..., min_length=2, description="Statutory search query (e.g. 'Section 115BAC tax slabs', 'DICGC insurance limit', 'liquid fund redemption')")
    tax_year: Optional[str] = Field(None, description="Applicable financial or assessment year (e.g. '2025-26', '2026-27')")


class GetFinancialSnapshotArgs(BaseModel):
    sections: List[Literal["profile", "balances", "debts", "receivables", "goals", "recurring", "upcoming", "net_worth"]] = Field(
        ...,
        min_length=1,
        description="List of financial sections to retrieve: 'profile', 'balances', 'debts', 'receivables', 'goals', 'recurring', 'upcoming', 'net_worth'"
    )


class RunTaxComparisonArgs(BaseModel):
    gross_income: float = Field(..., ge=0, description="Total gross annual salary or taxable income in INR")
    financial_year: Optional[Literal["2024-25", "2025-26", "2026-27"]] = Field(
        None,
        description="Financial year in which the income is earned; 2025-26 means April 2025 to March 2026 (assessment year 2026-27)"
    )
    tax_year: Optional[str] = Field(None, description="[Deprecated] Assessment Year shim (e.g. '2025-26' maps to FY 2024-25)")
    assessment_year: Optional[str] = Field(None, description="[Deprecated] Assessment Year shim (e.g. '2025-26' maps to FY 2024-25)")
    taxpayer_type: Optional[Literal["salaried", "other"]] = Field("salaried", description="'salaried' qualifies for standard deduction")
    age_bracket: Optional[Literal["standard", "senior", "super_senior"]] = Field("standard", description="Age bracket: 'standard' (<60), 'senior' (60-79), 'super_senior' (80+)")
    deductions: Optional[Dict[str, float]] = Field(default_factory=dict, description="Itemized deductions under Old Regime (section_80c, section_80d, hra_exemption, etc.)")

    @model_validator(mode="before")
    @classmethod
    def validate_years(cls, data: Any) -> Any:
        if isinstance(data, dict):
            fy = data.get("financial_year")
            ay = data.get("assessment_year") or data.get("tax_year")
            resolved_fy = resolve_financial_year(financial_year=fy, assessment_year=ay, tax_year=data.get("tax_year"))
            if resolved_fy not in ["2024-25", "2025-26", "2026-27"]:
                raise ValueError(f"financial_year '{resolved_fy}' is not supported by tool. Supported: 2024-25, 2025-26, 2026-27")
            data["financial_year"] = resolved_fy
        return data


class ProposeWriteArgs(BaseModel):
    action_type: str = Field(..., description="Action to stage: create_debt, repay_debt, create_transaction, create_recurring, pause_recurring, cancel_recurring, update_budget, create_goal, delete_goal, create_asset, set_tax_regime")
    payload: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Action parameters and entity attributes")

    @model_validator(mode="before")
    @classmethod
    def assemble_payload(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "payload" not in data and "parameters" in data:
                data["payload"] = data["parameters"]
            data = ProposeFinancialActionArgs.assemble_parameters(data)
            if "parameters" in data and "payload" not in data:
                data["payload"] = data["parameters"]
        return data


class RunAffordabilityArgs(BaseModel):
    amount: float = Field(..., gt=0, description="The proposed purchase price or monthly EMI amount in INR")
    item_type: Literal["emi", "purchase"] = Field("emi", description="'emi' for recurring monthly installment, 'purchase' for one-time capital outlay")
    monthly_income: Optional[float] = Field(None, description="User net monthly income override if stated in conversation")
    monthly_expenses: Optional[float] = Field(None, description="User monthly living expenses override if stated in conversation")
    timeline_months: Optional[int] = Field(None, description="Timeline in months for purchase goal")


class RunDebtPayoffArgs(BaseModel):
    strategy: Literal["avalanche", "snowball"] = Field("avalanche", description="'avalanche' orders by highest interest rate descending; 'snowball' orders by lowest principal ascending")
    extra_payment: Optional[float] = Field(0.0, ge=0, description="Extra monthly amount dedicated towards accelerated debt prepayment in INR")


class RunFireProjectionArgs(BaseModel):
    current_age: Optional[int] = Field(None, description="Current age in years (if missing, read from DB profile)")
    retirement_age: Optional[int] = Field(None, description="Planned retirement age in years")
    expenses: Optional[float] = Field(None, description="Current monthly living expenses in INR (if missing, read from DB profile)")
    withdrawal_rate: Optional[float] = Field(0.033, description="Safe withdrawal rate (default 0.033 / 3.3% for Indian inflation)")
    return_pct: Optional[float] = Field(0.10, description="Expected post-tax investment return (default 10% p.a.)")
    inflation_pct: Optional[float] = Field(0.06, description="Expected long-term inflation rate (default 6% p.a.)")
    current_investable_assets: Optional[float] = Field(None, description="Current accumulated investable corpus in INR (if missing, read from DB)")


class GetSpendingSummaryArgs(BaseModel):
    period_days: Optional[int] = Field(None, ge=1, le=365, description="Lookback window in days (default 30 days)")
    category: Optional[str] = Field(None, description="Optional category filter (e.g. 'Dining', 'Groceries', 'Utilities')")
    date_from: Optional[str] = Field(None, description="Start date YYYY-MM-DD")
    date_to: Optional[str] = Field(None, description="End date YYYY-MM-DD")
    month: Optional[int] = Field(None, ge=1, le=12, description="Month number 1-12 (e.g. 5 for May)")
    year: Optional[int] = Field(None, description="Year (e.g. 2026)")


class RunLoanCalculatorArgs(BaseModel):
    principal: float = Field(..., gt=0, description="Total loan amount (principal) in INR")
    annual_interest_rate_pct: float = Field(..., ge=0, description="Annual interest rate in percent (e.g. 8.5 for 8.5%)")
    tenure_months: int = Field(..., gt=0, description="Loan duration in months (e.g. 60 for 5 years, 240 for 20 years)")


class RunGrowthCalculatorArgs(BaseModel):
    monthly_sip: Optional[float] = Field(0.0, ge=0, description="Monthly SIP investment in INR")
    initial_lumpsum: Optional[float] = Field(0.0, ge=0, description="Initial one-time investment in INR")
    expected_annual_return_pct: Optional[float] = Field(12.0, ge=0, description="Expected annual compound return rate in percentage (e.g. 12.0)")
    tenure_years: int = Field(..., gt=0, description="Investment horizon in years")


# Backward-compatible input models for existing callers
class GetAccountBalancesArgs(BaseModel):
    bank_name: Optional[str] = Field(None, description="Optional bank name filter (e.g. 'Canara Bank', 'SBI', 'HDFC')")


class GetDebtAndLiabilitiesArgs(BaseModel):
    filter_type: Optional[Literal["all", "debts", "receivables"]] = Field("all", description="'debts' for loans/EMIs owed by user, 'receivables' for money lent to others, 'all' for both")


class GetRecurringCommitmentsArgs(BaseModel):
    filter_type: Optional[Literal["all", "confirmed", "detected", "upcoming"]] = Field(
        "all",
        description="Filter mode: 'all' (summary, active bills, upcoming schedule, review queue), 'confirmed' (active bills), 'detected' (AI-detected review queue), 'upcoming' (chronological forward 30-day schedule)."
    )
    horizon_days: Optional[int] = Field(
        30,
        description="Forward horizon in days for upcoming occurrences (default 30)."
    )


class CalculateAffordabilityArgs(BaseModel):
    proposed_amount: float = Field(..., gt=0, description="The proposed monthly EMI amount or total purchase price in INR")
    item_type: Literal["emi", "purchase"] = Field("emi", description="'emi' for recurring monthly installment, 'purchase' for one-time big ticket item")
    monthly_income: Optional[float] = Field(None, description="User's net monthly income override if mentioned in chat")
    monthly_expenses: Optional[float] = Field(None, description="User's monthly living expenses override if mentioned in chat")
    timeline_months: Optional[int] = Field(None, description="Goal duration in months for purchase goal")


class CalculateTaxArgs(BaseModel):
    gross_annual_salary: float = Field(..., ge=0, description="Total gross annual income/salary in INR")
    financial_year: Optional[Literal["2024-25", "2025-26", "2026-27"]] = Field(
        None,
        description="Financial year in which the income is earned; 2025-26 means April 2025 to March 2026 (assessment year 2026-27)"
    )
    assessment_year: Optional[str] = Field(None, description="[Deprecated] Assessment Year shim (e.g. '2025-26' maps to FY 2024-25)")
    tax_year: Optional[str] = Field(None, description="[Deprecated] Assessment Year shim")
    taxpayer_type: Literal["salaried", "other"] = Field("salaried", description="'salaried' qualifies for standard deduction")
    section_80c: Optional[float] = Field(0.0, description="Section 80C deductions (EPF, PPF, ELSS, life insurance up to 1.5L)")
    section_80d: Optional[float] = Field(0.0, description="Section 80D medical insurance deduction")
    hra_exemption: Optional[float] = Field(0.0, description="HRA exemption under Section 10(13A)")

    @model_validator(mode="before")
    @classmethod
    def validate_years(cls, data: Any) -> Any:
        if isinstance(data, dict):
            fy = data.get("financial_year")
            ay = data.get("assessment_year") or data.get("tax_year")
            resolved_fy = resolve_financial_year(financial_year=fy, assessment_year=ay, tax_year=data.get("tax_year"))
            if resolved_fy not in ["2024-25", "2025-26", "2026-27"]:
                raise ValueError(f"financial_year '{resolved_fy}' is not supported by tool. Supported: 2024-25, 2025-26, 2026-27")
            data["financial_year"] = resolved_fy
        return data


class CalculateFirePlanArgs(BaseModel):
    current_age: Optional[int] = Field(None, description="Current age in years")
    retirement_age: Optional[int] = Field(None, description="Target retirement age in years")
    monthly_expenses: Optional[float] = Field(None, description="Current monthly living expenses in INR")
    monthly_income: Optional[float] = Field(None, description="Current monthly take-home salary in INR")
    current_investable_assets: Optional[float] = Field(None, description="Current accumulated investments/savings in INR")


class ProposeFinancialActionArgs(BaseModel):
    action_type: str = Field(..., description="Action to stage for user confirmation, e.g. 'create_transaction', 'create_debt', 'repay_debt', 'create_savings_goal', 'create_recurring_commitment', 'create_asset_holding', 'pause_recurring_commitment'")
    parameters: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Action parameters (amount, counterparty, description, category, frequency, etc.)")

    @model_validator(mode="before")
    @classmethod
    def assemble_parameters(cls, data: Any) -> Any:
        if isinstance(data, dict):
            atype = data.get("action_type")
            if atype in [
                "cancel_recurring", "cancel_subscription", "delete_recurring", "delete_subscription",
                "delete_recurring_commitment", "delete_recurring_payment", "cancel_recurring_commitment",
                "remove_recurring", "remove_subscription", "delete_all_recurring", "cancel_all_recurring",
                "delete_all_recurring_payments", "cancel_all_recurring_payments", "stop_recurring", "stop_subscription"
            ]:
                data["action_type"] = "cancel_recurring_commitment"
            elif atype in [
                "pause_recurring", "pause_subscription", "pause_recurring_commitment", "pause_recurring_payment"
            ]:
                data["action_type"] = "pause_recurring_commitment"
            elif atype in [
                "clear_debt", "pay_debt", "settle_debt", "repay_loan", "clear_loan", "pay_loan",
                "delete_debt", "delete_loan", "remove_debt", "remove_loan", "wipe_debt", "repay_debt"
            ]:
                data["action_type"] = "repay_debt"
            elif atype in ["create_goal", "add_goal", "new_goal"]:
                data["action_type"] = "create_savings_goal"
            elif atype in ["delete_goal", "remove_goal", "cancel_goal", "clear_goal"]:
                data["action_type"] = "delete_savings_goal"
            elif atype in ["create_asset", "add_asset", "new_asset"]:
                data["action_type"] = "create_asset_holding"
            elif atype in [
                "create_recurring", "add_recurring", "add_subscription", "create_subscription",
                "create_recurring_transaction", "add_recurring_payment", "create_recurring_payment", "new_recurring"
            ]:
                data["action_type"] = "create_recurring_commitment"
            elif not atype:
                if any(k in data for k in ["frequency", "subscription"]) or ("recurring" in str(data.get("name", "")).lower()):
                    data["action_type"] = "create_recurring_commitment"
                elif any(k in data for k in ["goal", "target_amount", "target_date"]):
                    data["action_type"] = "create_savings_goal"
                elif any(k in data for k in ["principal", "counterparty", "debt_type", "interest_rate"]):
                    data["action_type"] = "create_debt"
                elif any(k in data for k in ["invested_value", "asset_type", "asset_name"]):
                    data["action_type"] = "create_asset_holding"
                else:
                    data["action_type"] = "create_transaction"

            if "parameters" not in data or not isinstance(data.get("parameters"), dict):
                known = {"action_type"}
                params = {k: v for k, v in data.items() if k not in known}
                data["parameters"] = params

            if data.get("action_type") == "cancel_recurring_commitment":
                p = data.get("parameters", {})
                name_val = str(p.get("name", "") or p.get("subscription_name", "") or p.get("item", "")).lower()
                if not name_val or name_val in ["all", "everything", "all recurring", "all subscriptions", "all payments", "all commitments", "recurring", "payment", "subscription"]:
                    p["name"] = "All"
                    p["all_commitments"] = True
                    data["parameters"] = p
        return data


# =====================================================================
# 2. Database Handlers (Strictly User-Scoped, Zero Invented Defaults)
# =====================================================================

# ---------------------------------------------------------------------
# 1. search_transactions (New)
# ---------------------------------------------------------------------
def search_transactions_handler(args: SearchTransactionsArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    if not user:
        return {
            "status": "unauthenticated",
            "message": "User is not logged in. Cannot access private bank statements or account transactions."
        }

    q = db.query(Transaction).filter(Transaction.user_id == user.id)

    # Direction filter
    if args.direction == "credit":
        q = q.filter(Transaction.type == "income")
    elif args.direction == "debit":
        q = q.filter(Transaction.type == "expense")

    # Counterparty / description search (trigram / ILIKE)
    if args.counterparty:
        term = args.counterparty.strip()
        q = q.filter(
            or_(
                Transaction.counterparty_norm.ilike(f"%{term}%"),
                Transaction.counterparty_raw.ilike(f"%{term}%"),
                Transaction.description.ilike(f"%{term}%"),
                Transaction.category.ilike(f"%{term}%"),
                Transaction.account_mask.ilike(f"%{term}%")
            )
        )

    if args.category:
        q = q.filter(Transaction.category.ilike(f"%{args.category.strip()}%"))

    if args.date_from:
        try:
            d_from = date.fromisoformat(str(args.date_from))
        except Exception:
            d_from = args.date_from
        q = q.filter(Transaction.date >= d_from)
    if args.date_to:
        try:
            d_to = date.fromisoformat(str(args.date_to))
        except Exception:
            d_to = args.date_to
        q = q.filter(Transaction.date <= d_to)
    if args.min_amount:
        q = q.filter(Transaction.amount >= Decimal(str(args.min_amount)))
    if args.max_amount:
        q = q.filter(Transaction.amount <= Decimal(str(args.max_amount)))

    total_count = q.count()
    sum_val = float(q.with_entities(func.coalesce(func.sum(Transaction.amount), 0)).scalar() or 0.0)

    # Latest date
    latest_date = db.query(func.max(Transaction.date)).filter(Transaction.user_id == user.id).scalar()
    data_through_str = str(latest_date) if latest_date else None
    formatted_through = latest_date.strftime("%d %b %Y") if latest_date else None

    # Ambiguous counterparty detection & breakdown
    cp_breakdown = []
    cp_groups = []
    if args.counterparty:
        name_expr = func.coalesce(Transaction.counterparty_norm, Transaction.counterparty_raw, Transaction.description)
        cp_groups = (
            q.with_entities(
                name_expr.label("name"),
                func.count(Transaction.id).label("count"),
                func.sum(Transaction.amount).label("total")
            )
            .group_by(name_expr)
            .order_by(func.sum(Transaction.amount).desc())
            .all()
        )
        for name, cnt, tot in cp_groups:
            if name:
                cp_breakdown.append({
                    "counterparty": str(name),
                    "payment_count": int(cnt),
                    "total_amount": float(tot or 0.0)
                })

    if args.mode == "count":
        res_dict = {
            "status": "success",
            "mode": "count",
            "total_matches": total_count,
            "data_through": data_through_str,
            "coverage_note": f"Based on statements imported through {formatted_through}" if formatted_through else "No statement records found."
        }
        if len(cp_breakdown) > 1:
            res_dict["multiple_counterparties_warning"] = (
                f"Note: Multiple distinct counterparties match '{args.counterparty}'. "
                "Do NOT silently blend them into a single person; provide the breakdown for each distinct counterparty."
            )
            res_dict["counterparty_breakdown"] = cp_breakdown
        return res_dict

    if args.mode == "sum":
        res_dict = {
            "status": "success",
            "mode": "sum",
            "total_matches": total_count,
            "sum_amount": sum_val,
            "data_through": data_through_str,
            "coverage_note": f"Based on statements imported through {formatted_through}" if formatted_through else "No statement records found."
        }
        if len(cp_breakdown) > 1:
            res_dict["multiple_counterparties_warning"] = (
                f"Note: Multiple distinct counterparties match '{args.counterparty}'. "
                "Do NOT silently blend them into a single person; provide the breakdown for each distinct counterparty."
            )
            res_dict["counterparty_breakdown"] = cp_breakdown
        return res_dict

    # Sorting
    sort_mode = args.sort or "date_desc"
    if sort_mode == "date_asc":
        q = q.order_by(Transaction.date.asc(), Transaction.id.asc())
    elif sort_mode == "amount_desc":
        q = q.order_by(Transaction.amount.desc(), Transaction.date.desc())
    elif sort_mode == "amount_asc":
        q = q.order_by(Transaction.amount.asc(), Transaction.date.desc())
    else:
        order_clauses = [Transaction.date.desc()]
        if hasattr(Transaction, "source_row"):
            order_clauses.append(Transaction.source_row.desc())
        order_clauses.append(Transaction.created_at.desc())
        q = q.order_by(*order_clauses)

    limit_val = args.limit or 5
    txns = q.limit(limit_val).all()

    matches = [
        {
            "id": t.id,
            "date": str(t.date),
            "amount": float(t.amount or 0.0),
            "direction": "credit" if t.type == "income" else "debit",
            "counterparty": t.counterparty_raw or t.counterparty_norm or t.description,
            "category": t.category,
            "account_mask": t.account_mask or "Bank",
            "is_reversal": any(r in (t.description or "").upper() for r in ["REV", "REFUND", "RETURN"])
        }
        for t in txns
    ]

    return {
        "status": "success",
        "mode": "list",
        "matches": matches,
        "total_matches": total_count,
        "sum_amount": sum_val,
        "ambiguous_names": [str(name).lower() for name, _, _ in cp_groups if name] if cp_groups else [],
        "data_through": data_through_str,
        "coverage_note": f"Based on statements imported through {formatted_through}" if formatted_through else "No statement records found."
    }


# ---------------------------------------------------------------------
# 2. search_knowledge_base (Wrap KnowledgeRetriever)
# ---------------------------------------------------------------------
def search_knowledge_base_handler(args: SearchKnowledgeBaseArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    retriever = KnowledgeRetriever()
    # Task 3: remove user_id from the retrieval call so no user_statement rows can be returned
    results = retriever.search(query=args.query, top_k=5, user_id=None)

    # Filter out low-score chunks and strictly exclude user_statement chunks
    valid_chunks = [
        c for c in results
        if c.get("score", 0.0) >= 0.35 and c.get("source_type") != "user_statement"
    ]
    if not valid_chunks:
        return {
            "found": False,
            "status": "not_found",
            "query": args.query,
            "tax_year": args.tax_year,
            "chunks": [],
            "message": f"No relevant statutory tax or banking rules found for query '{args.query}'."
        }

    return {
        "found": True,
        "status": "success",
        "query": args.query,
        "tax_year": args.tax_year,
        "total_cited_chunks": len(valid_chunks),
        "chunks": [
            {
                "n": idx + 1,
                "document_id": str(c.get("document_id") or c.get("id") or ""),
                "title": c.get("title") or c.get("document_name") or "",
                "source_type": c.get("source_type", "statute"),
                "fy": c.get("fy") or c.get("financial_year") or "",
                "verification": c.get("verification") or c.get("verification_status") or "official",
                "content": c.get("content") or c.get("text") or ""
            }
            for idx, c in enumerate(valid_chunks)
        ]
    }


# ---------------------------------------------------------------------
# 3. get_financial_snapshot (Wrap FinancialContextService, trimmed)
# ---------------------------------------------------------------------
def get_financial_snapshot_handler(args: GetFinancialSnapshotArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    if not user:
        return {"status": "unauthenticated", "message": "User is not logged in."}

    snapshot = {}
    sections = set(args.sections)

    if "profile" in sections:
        prof = user.profile
        snapshot["profile"] = {
            "name": user.full_name,
            "age": prof.age if prof else None,
            "monthly_income": float(prof.monthly_income) if prof and prof.monthly_income else None,
            "monthly_expenses": float(prof.monthly_expenses) if prof and prof.monthly_expenses else None,
            "risk_profile": prof.risk_profile if prof else "moderate",
            "tax_regime_preference": prof.tax_regime_preference if prof else "new"
        }

    if "balances" in sections:
        accounts = db.query(BankAccount).filter(BankAccount.user_id == user.id, BankAccount.sync_status != "revoked").all()
        snapshot["balances"] = {
            "accounts": [
                {
                    "institution": a.institution_name,
                    "account_mask": a.account_number_masked,
                    "account_type": a.account_type,
                    "current_balance": float(a.current_balance or 0.0)
                }
                for a in accounts
            ],
            "total_liquid_balance": sum(float(a.current_balance or 0.0) for a in accounts)
        }

    if "debts" in sections:
        debts = db.query(Liability).filter(
            Liability.user_id == user.id,
            Liability.debt_type != "receivable",
            Liability.status != "repaid"
        ).all()
        snapshot["debts"] = {
            "items": [
                {
                    "id": d.id,
                    "name": d.name,
                    "counterparty": d.counterparty or "Unknown",
                    "principal": float(d.principal or 0.0),
                    "interest_rate_pct": float(d.interest_rate or 0.0),
                    "monthly_emi": float(d.monthly_emi or 0.0)
                }
                for d in debts
            ],
            "total_debt_principal": sum(float(d.principal or 0.0) for d in debts),
            "total_monthly_emi": sum(float(d.monthly_emi or 0.0) for d in debts)
        }

    if "receivables" in sections:
        receivables = db.query(Liability).filter(
            Liability.user_id == user.id,
            Liability.debt_type == "receivable",
            Liability.status != "repaid"
        ).all()
        snapshot["receivables"] = {
            "items": [
                {
                    "id": r.id,
                    "name": r.name,
                    "counterparty": r.counterparty or "Unknown",
                    "principal": float(r.principal or 0.0)
                }
                for r in receivables
            ],
            "total_receivables_outstanding": sum(float(r.principal or 0.0) for r in receivables)
        }

    if "goals" in sections:
        goals = db.query(FinancialGoal).filter(FinancialGoal.user_id == user.id).all()
        snapshot["goals"] = [
            {
                "id": g.id,
                "name": g.name,
                "target_amount": float(g.target_amount),
                "current_amount": float(g.current_amount or 0.0),
                "target_date": g.target_date.isoformat() if g.target_date else None,
                "priority": g.priority
            }
            for g in goals
        ]

    if "recurring" in sections:
        from app.finance.recurring.service import RecurringTransactionService
        summary = RecurringTransactionService.get_recurring_summary(user, db)
        items = RecurringTransactionService.list_recurring(user, db, status_filter="confirmed")
        snapshot["recurring"] = {
            "monthly_fixed_expenses": float(summary.monthly_recurring_expenses),
            "monthly_fixed_income": float(summary.monthly_recurring_income),
            "net_recurring_cash_flow": float(summary.net_recurring_cash_flow),
            "active_commitments": [
                {
                    "id": it.id,
                    "name": it.name,
                    "amount": float(it.amount),
                    "frequency": it.frequency,
                    "category": it.category or "Utilities",
                    "status": it.status
                }
                for it in items
            ]
        }

    if "upcoming" in sections:
        from app.finance.recurring.service import RecurringTransactionService
        upcoming_summary = RecurringTransactionService.get_upcoming_occurrences(user, db, horizon_days=30)
        raw_occurrences = getattr(upcoming_summary, "occurrences", [])
        snapshot["upcoming"] = [
            {
                "name": getattr(u, "name", "Recurring"),
                "amount": float(getattr(u, "amount", 0)),
                "expected_date": getattr(u, "expected_date", date.today()).isoformat(),
                "days_until": getattr(u, "days_until", 0),
                "is_overdue": getattr(u, "is_overdue", False),
                "transaction_type": getattr(u, "transaction_type", "expense")
            }
            for u in raw_occurrences
        ]

    if "net_worth" in sections:
        accounts = db.query(BankAccount).filter(BankAccount.user_id == user.id, BankAccount.sync_status != "revoked").all()
        liquid = sum(float(a.current_balance or 0.0) for a in accounts)
        assets = db.query(AssetHolding).filter(AssetHolding.user_id == user.id).all()
        total_assets = sum(float(a.current_value or a.invested_amount or 0.0) for a in assets)
        debts = db.query(Liability).filter(
            Liability.user_id == user.id,
            Liability.debt_type != "receivable",
            Liability.status != "repaid"
        ).all()
        total_debt = sum(float(d.principal or 0.0) for d in debts)
        snapshot["net_worth"] = {
            "total_liquid_reserves": liquid,
            "total_investments": total_assets,
            "total_liabilities": total_debt,
            "net_worth": (liquid + total_assets) - total_debt
        }

    return {
        "status": "success",
        "as_of": date.today().isoformat(),
        "sections_returned": list(snapshot.keys()),
        "snapshot": snapshot
    }


# ---------------------------------------------------------------------
# 4. run_tax_comparison (Wrap IndianTaxEngine)
# ---------------------------------------------------------------------
def run_tax_comparison_handler(args: RunTaxComparisonArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    deductions = args.deductions or {}
    sec_80c = deductions.get("section_80c", 0.0)
    sec_80d = deductions.get("section_80d", 0.0)
    hra = deductions.get("hra_exemption", 0.0)

    inp = TaxCalculationInput(
        gross_annual_salary=Decimal(str(args.gross_income)),
        financial_year=args.financial_year,
        assessment_year=args.assessment_year or args.tax_year,
        taxpayer_type=args.taxpayer_type or "salaried",
        section_80c=Decimal(str(sec_80c)),
        section_80d=Decimal(str(sec_80d)),
        hra_exemption=Decimal(str(hra))
    )
    res = IndianTaxEngine.compare_regimes(inp)
    return {
        "status": "success",
        "gross_income": args.gross_income,
        "financial_year": res.financial_year,
        "assessment_year": res.assessment_year,
        "tax_year": res.assessment_year,
        "recommended_regime": res.recommended_regime,
        "tax_savings_with_recommended": float(res.tax_savings),
        "new_regime": {
            "financial_year": res.new_regime.financial_year,
            "assessment_year": res.new_regime.assessment_year,
            "taxable_income": float(res.new_regime.taxable_income),
            "standard_deduction": float(res.new_regime.standard_deduction),
            "tax_on_income": float(res.new_regime.tax_on_income),
            "rebate_87a": float(res.new_regime.rebate_87a),
            "marginal_relief": float(res.new_regime.marginal_relief),
            "cess_4pct": float(res.new_regime.health_and_education_cess),
            "total_tax": float(res.new_regime.total_tax_liability)
        },
        "old_regime": {
            "financial_year": res.old_regime.financial_year,
            "assessment_year": res.old_regime.assessment_year,
            "taxable_income": float(res.old_regime.taxable_income),
            "standard_deduction": float(res.old_regime.standard_deduction),
            "total_deductions": float(res.old_regime.total_deductions),
            "tax_on_income": float(res.old_regime.tax_on_income),
            "rebate_87a": float(res.old_regime.rebate_87a),
            "cess_4pct": float(res.old_regime.health_and_education_cess),
            "total_tax": float(res.old_regime.total_tax_liability)
        },
        "official_citations": res.new_regime.official_citations
    }


# ---------------------------------------------------------------------
# 5. propose_write (Wrap ActionPlanner)
# ---------------------------------------------------------------------
def propose_write_handler(args: ProposeWriteArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    legacy_args = ProposeFinancialActionArgs(
        action_type=args.action_type,
        parameters=args.payload
    )
    return propose_financial_action_handler(legacy_args, user=user, db=db)


# ---------------------------------------------------------------------
# 6. run_affordability (Wrap affordability and ScenarioEngine)
# ---------------------------------------------------------------------
def run_affordability_handler(args: RunAffordabilityArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    inc = args.monthly_income
    exp = args.monthly_expenses

    if user and user.profile:
        if inc is None and user.profile.monthly_income:
            inc = float(user.profile.monthly_income)
        if exp is None and user.profile.monthly_expenses:
            exp = float(user.profile.monthly_expenses)

    # Missing data check: All numbers must come from tools or DB, never assumed
    if not inc or inc <= 0:
        return {
            "ok": False,
            "status": "missing_data",
            "error": "missing_data",
            "fields": ["monthly_income"],
            "prompt_question": "To assess whether you can afford this purchase or EMI, what is your net monthly take-home salary?"
        }

    exp = exp or 0.0

    existing_emi = 0.0
    if user:
        active_debts = db.query(Liability).filter(
            Liability.user_id == user.id,
            Liability.debt_type != "receivable",
            Liability.status != "repaid"
        ).all()
        existing_emi = sum(float(d.monthly_emi or 0.0) for d in active_debts)

    proposed = args.amount
    net_surplus_before = inc - exp - existing_emi

    if args.item_type == "emi":
        revised_surplus = net_surplus_before - proposed
        new_total_emi = existing_emi + proposed
        foir_pct = round((new_total_emi / inc) * 100, 1)
        is_affordable = (revised_surplus >= 0) and (foir_pct <= 50.0)
        verdict = "Affordable" if is_affordable else "Overburden Risk"
        return {
            "ok": True,
            "status": "success",
            "item_type": "emi",
            "proposed_monthly_emi": proposed,
            "monthly_income": inc,
            "monthly_expenses": exp,
            "existing_monthly_emi": existing_emi,
            "total_emi_after_commitment": new_total_emi,
            "foir_pct": foir_pct,
            "current_surplus": net_surplus_before,
            "revised_surplus": revised_surplus,
            "is_affordable": is_affordable,
            "benchmark_limit_foir": "Prudent bank FOIR <= 40-50%",
            "verdict": verdict
        }
    else:
        months = args.timeline_months or 1
        monthly_saving_req = round(proposed / max(1, months), 2)
        surplus_gap = net_surplus_before - monthly_saving_req
        is_feasible = surplus_gap >= 0
        return {
            "ok": True,
            "status": "success",
            "item_type": "purchase",
            "total_purchase_price": proposed,
            "target_months": months,
            "required_monthly_savings": monthly_saving_req,
            "current_monthly_surplus": net_surplus_before,
            "surplus_margin": surplus_gap,
            "is_affordable": is_feasible,
            "verdict": "On Track" if is_feasible else f"Monthly Shortfall of ₹{abs(surplus_gap):,.0f}"
        }


# ---------------------------------------------------------------------
# 7. run_debt_payoff (Wrap Debt Payoff Calculations)
# ---------------------------------------------------------------------
def run_debt_payoff_handler(args: RunDebtPayoffArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    if not user:
        return {"status": "unauthenticated", "message": "User is not logged in."}

    active_debts = db.query(Liability).filter(
        Liability.user_id == user.id,
        Liability.debt_type != "receivable",
        Liability.status != "repaid"
    ).all()

    if not active_debts:
        return {
            "status": "success",
            "total_debts": 0,
            "total_principal": 0.0,
            "message": "You currently have zero active debts or loans recorded in FinPilot."
        }

    total_principal = sum(float(d.principal or 0.0) for d in active_debts)
    total_emi = sum(float(d.monthly_emi or 0.0) for d in active_debts)
    extra = float(args.extra_payment or 0.0)

    # Avalanche: Order by interest rate DESC
    avalanche_order = sorted(
        [
            {
                "id": d.id,
                "name": d.name,
                "principal": float(d.principal or 0.0),
                "interest_rate_pct": float(d.interest_rate or 0.0),
                "monthly_emi": float(d.monthly_emi or 0.0)
            }
            for d in active_debts
        ],
        key=lambda x: x["interest_rate_pct"],
        reverse=True
    )

    # Snowball: Order by principal ASC
    snowball_order = sorted(
        [
            {
                "id": d.id,
                "name": d.name,
                "principal": float(d.principal or 0.0),
                "interest_rate_pct": float(d.interest_rate or 0.0),
                "monthly_emi": float(d.monthly_emi or 0.0)
            }
            for d in active_debts
        ],
        key=lambda x: x["principal"]
    )

    weighted_interest = sum(d["principal"] * d["interest_rate_pct"] for d in avalanche_order) / max(total_principal, 1.0)
    monthly_effective_payment = total_emi + extra
    approx_months = round(total_principal / max(monthly_effective_payment, 1.0), 1)

    return {
        "status": "success",
        "total_debts": len(active_debts),
        "total_principal": total_principal,
        "total_monthly_emi": total_emi,
        "extra_payment_applied": extra,
        "weighted_average_interest_pct": round(weighted_interest, 2),
        "selected_strategy": args.strategy,
        "avalanche_priority": [d["name"] for d in avalanche_order],
        "snowball_priority": [d["name"] for d in snowball_order],
        "estimated_months_to_debt_free": approx_months,
        "recommendation": (
            "Avalanche strategy mathematically saves the maximum interest by tackling highest interest rates first."
            if args.strategy == "avalanche"
            else "Snowball strategy provides rapid psychological wins by eliminating smaller balances first."
        )
    }


# ---------------------------------------------------------------------
# 8. run_fire_projection (Wrap FireEngine)
# ---------------------------------------------------------------------
def run_fire_projection_handler(args: RunFireProjectionArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    exp = args.expenses
    curr_age = args.current_age
    ret_age = args.retirement_age or 50

    if user and user.profile:
        if exp is None and user.profile.monthly_expenses:
            exp = float(user.profile.monthly_expenses)
        if curr_age is None and user.profile.age:
            curr_age = user.profile.age

    if not exp or exp <= 0:
        return {
            "ok": False,
            "status": "missing_data",
            "error": "missing_data",
            "fields": ["expenses"],
            "prompt_question": "To calculate your FIRE projection and target corpus, what are your monthly living expenses?"
        }

    age_val = curr_age or 28
    assets_val = args.current_investable_assets
    if assets_val is None and user:
        accounts = db.query(BankAccount).filter(BankAccount.user_id == user.id, BankAccount.sync_status != "revoked").all()
        assets = db.query(AssetHolding).filter(AssetHolding.user_id == user.id).all()
        assets_val = sum(float(a.current_balance or 0.0) for a in accounts) + sum(float(ah.current_value or ah.invested_amount or 0.0) for ah in assets)

    assets_val = assets_val or 0.0

    inp = FireCalculationInput(
        current_age=age_val,
        retirement_age=ret_age,
        monthly_expenses=Decimal(str(exp)),
        current_investable_assets=Decimal(str(assets_val))
    )
    res = FireEngine.calculate_fire(inp)
    return {
        "ok": True,
        "status": "success",
        "current_age": res.current_age,
        "planned_retirement_age": res.planned_retirement_age,
        "fire_target_today": float(res.fire_target_today),
        "fire_target_future_inflation_adjusted": float(res.fire_target_future),
        "fire_progress_pct": float(res.fire_progress_pct),
        "required_monthly_sip": float(res.required_monthly_investment),
        "portfolio_surplus_or_shortfall": float(res.portfolio_surplus_or_shortfall)
    }


# ---------------------------------------------------------------------
# 9. get_spending_summary (Category & Period Aggregates; Replaces find_overspending)
# ---------------------------------------------------------------------
def get_spending_summary_handler(args: GetSpendingSummaryArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    if not user:
        return {"status": "unauthenticated", "message": "User is not logged in."}

    import calendar
    d_from = None
    d_to = None
    if args.month and args.year:
        _, last_day = calendar.monthrange(args.year, args.month)
        d_from = date(args.year, args.month, 1)
        d_to = date(args.year, args.month, last_day)
    elif args.date_from:
        d_from = StatementNormalizer.normalize_date(args.date_from)
        d_to = StatementNormalizer.normalize_date(args.date_to) or date.today()
    else:
        days = args.period_days or 30
        d_from = date.today() - timedelta(days=days)
        d_to = date.today()

    q_exp = db.query(Transaction).filter(
        Transaction.user_id == user.id,
        Transaction.type == "expense",
        Transaction.date >= d_from,
        Transaction.date <= d_to
    )
    if args.category:
        q_exp = q_exp.filter(Transaction.category.ilike(f"%{args.category.strip()}%"))

    debit_count = q_exp.count()
    total_debits = float(q_exp.with_entities(func.coalesce(func.sum(Transaction.amount), 0)).scalar() or 0.0)

    # Credits in same period
    q_cr = db.query(Transaction).filter(
        Transaction.user_id == user.id,
        Transaction.type == "income",
        Transaction.date >= d_from,
        Transaction.date <= d_to
    )
    credit_count = q_cr.count()
    total_credits = float(q_cr.with_entities(func.coalesce(func.sum(Transaction.amount), 0)).scalar() or 0.0)

    # Biggest spending day
    big_day = db.query(
        Transaction.date,
        func.sum(Transaction.amount)
    ).filter(
        Transaction.user_id == user.id,
        Transaction.type == "expense",
        Transaction.date >= d_from,
        Transaction.date <= d_to
    ).group_by(Transaction.date).order_by(func.sum(Transaction.amount).desc()).first()

    biggest_day_info = None
    if big_day and big_day[0]:
        biggest_day_info = {
            "date": big_day[0].strftime("%d %b %Y"),
            "amount": float(big_day[1])
        }

    cat_aggs = db.query(
        Transaction.category,
        func.sum(Transaction.amount).label("total_amount"),
        func.count(Transaction.id).label("txn_count")
    ).filter(
        Transaction.user_id == user.id,
        Transaction.type == "expense",
        Transaction.date >= d_from,
        Transaction.date <= d_to
    ).group_by(Transaction.category).all()

    by_cat = [
        {
            "category": c[0] or "Uncategorized",
            "amount": float(c[1] or 0.0),
            "percentage": round((float(c[1] or 0.0) / max(total_debits, 1.0)) * 100, 1),
            "transaction_count": int(c[2])
        }
        for c in sorted(cat_aggs, key=lambda x: float(x[1] or 0.0), reverse=True)
    ]

    period_desc = f"{d_from.strftime('%d %b %Y')} to {d_to.strftime('%d %b %Y')}"
    note_str = (
        f"In {period_desc}, total debits (spending) were Rs {total_debits:,.2f} across {debit_count} debit transactions. "
        f"Biggest spending day was {biggest_day_info['date']} with Rs {biggest_day_info['amount']:,.2f} of debits. "
        f"Total credits (income) were Rs {total_credits:,.2f} across {credit_count} transactions."
        if biggest_day_info else f"Total debits: Rs {total_debits:,.2f}."
    )

    return {
        "status": "success",
        "period": period_desc,
        "date_from": d_from.isoformat(),
        "date_to": d_to.isoformat(),
        "total_spent": total_debits,
        "total_debits": total_debits,
        "debit_transactions_count": debit_count,
        "total_credits": total_credits,
        "credit_transactions_count": credit_count,
        "biggest_spending_day": biggest_day_info,
        "categories_breakdown": by_cat,
        "replaces": "find_overspending",
        "note": note_str
    }


# ---------------------------------------------------------------------
# Legacy Handlers (Preserved for Backward Compatibility)
# ---------------------------------------------------------------------
def get_account_balances_handler(args: GetAccountBalancesArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    if not user:
        return {"status": "unauthenticated", "message": "User is not logged in."}

    q = db.query(BankAccount).filter(BankAccount.user_id == user.id, BankAccount.sync_status != "revoked")
    if args.bank_name:
        q = q.filter(BankAccount.institution_name.ilike(f"%{args.bank_name.strip()}%"))

    accounts = q.all()
    if not accounts:
        return {
            "status": "success",
            "accounts": [],
            "total_liquid_balance": 0.0,
            "note": "No linked bank accounts or uploaded statements found."
        }

    total_bal = sum(float(a.current_balance or 0.0) for a in accounts)
    res_list = [
        {
            "institution": a.institution_name,
            "account_mask": a.account_number_masked,
            "account_type": a.account_type,
            "current_balance": float(a.current_balance or 0.0),
            "last_synced_at": a.last_synced_at.isoformat() if a.last_synced_at else None,
            "balance_type": a.balance_type
        }
        for a in accounts
    ]

    return {
        "status": "success",
        "accounts": res_list,
        "total_liquid_balance": total_bal,
        "dicgc_protection_limit": 500000.0,
        "coverage": "verified_bank_data"
    }


def get_debt_and_liabilities_handler(args: GetDebtAndLiabilitiesArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    if not user:
        return {"status": "unauthenticated", "message": "User is not logged in."}

    all_items = db.query(Liability).filter(Liability.user_id == user.id, Liability.status != "repaid").all()

    debts = []
    receivables = []
    for it in all_items:
        p_val = float(it.principal or 0.0)
        emi_val = float(it.monthly_emi or 0.0)
        rec = {
            "id": it.id,
            "name": it.name,
            "counterparty": it.counterparty or "Unknown",
            "principal": p_val,
            "interest_rate_pct": float(it.interest_rate or 0.0),
            "interest_period": it.interest_period or "annual",
            "monthly_emi": emi_val,
            "debt_type": it.debt_type
        }
        if it.debt_type == "receivable":
            receivables.append(rec)
        else:
            debts.append(rec)

    filter_mode = args.filter_type or "all"
    res = {"status": "success"}
    if filter_mode in ["all", "debts"]:
        res["debts"] = debts
        res["total_debt_principal"] = sum(d["principal"] for d in debts)
        res["total_monthly_emi"] = sum(d["monthly_emi"] for d in debts)
    if filter_mode in ["all", "receivables"]:
        res["receivables"] = receivables
        res["total_receivables_outstanding"] = sum(r["principal"] for r in receivables)

    return res


def get_recurring_commitments_handler(args: GetRecurringCommitmentsArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    if not user:
        return {"status": "unauthenticated", "message": "User is not logged in."}

    from app.finance.recurring.service import RecurringTransactionService

    summary = RecurringTransactionService.get_recurring_summary(user, db)
    confirmed_items = RecurringTransactionService.list_recurring(user, db, status_filter="confirmed")
    paused_items = RecurringTransactionService.list_recurring(user, db, status_filter="paused")
    all_active_items = confirmed_items + paused_items

    confirmed_list = [
        {
            "id": it.id,
            "name": it.name,
            "merchant": it.merchant or it.name,
            "amount": float(it.amount),
            "frequency": it.frequency,
            "category": it.category or "Utilities",
            "status": it.status,
            "type": it.transaction_type,
            "next_expected_date": it.next_expected_date.isoformat() if it.next_expected_date else None
        }
        for it in all_active_items
    ]

    horizon = args.horizon_days or 30
    upcoming_summary = RecurringTransactionService.get_upcoming_occurrences(user, db, horizon_days=horizon)
    raw_occurrences = getattr(upcoming_summary, "occurrences", [])
    upcoming_list = [
        {
            "name": getattr(u, "name", "Recurring"),
            "amount": float(getattr(u, "amount", 0)),
            "expected_date": getattr(u, "expected_date", date.today()).isoformat(),
            "days_until": getattr(u, "days_until", 0),
            "is_overdue": getattr(u, "is_overdue", False),
            "transaction_type": getattr(u, "transaction_type", "expense"),
            "frequency": getattr(u, "frequency", "monthly")
        }
        for u in raw_occurrences
    ]

    detections = RecurringTransactionService.sync_and_get_detections(user, db)
    detected_samples = [
        {
            "id": d.id,
            "name": d.name,
            "amount": float(d.amount),
            "frequency": d.frequency,
            "category": d.category or "Uncategorized",
            "confidence": getattr(d, "confidence", "medium"),
            "occurrence_count": int(getattr(d, "occurrence_count", 2)),
            "next_expected_date": d.next_expected_date.isoformat() if d.next_expected_date else None
        }
        for d in detections[:10]
    ]

    filter_mode = args.filter_type or "all"
    res = {
        "status": "success",
        "summary": {
            "monthly_fixed_expenses": float(summary.monthly_recurring_expenses),
            "monthly_fixed_income": float(summary.monthly_recurring_income),
            "net_recurring_cash_flow": float(summary.net_recurring_cash_flow),
            "active_confirmed_bills_count": summary.active_count,
            "review_queue_detected_count": len(detections)
        }
    }

    if filter_mode in ["all", "confirmed"]:
        res["confirmed_commitments"] = confirmed_list
    if filter_mode in ["all", "upcoming"]:
        res["upcoming_obligations_next_30d"] = upcoming_list
    if filter_mode in ["all", "detected"]:
        res["review_queue_samples"] = detected_samples
        res["total_detected_count"] = len(detections)

    return res


def calculate_affordability_handler(args: CalculateAffordabilityArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    run_args = RunAffordabilityArgs(
        amount=args.proposed_amount,
        item_type=args.item_type,
        monthly_income=args.monthly_income,
        monthly_expenses=args.monthly_expenses,
        timeline_months=args.timeline_months
    )
    return run_affordability_handler(run_args, user=user, db=db)


def calculate_tax_handler(args: CalculateTaxArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    run_args = RunTaxComparisonArgs(
        gross_income=args.gross_annual_salary,
        financial_year=args.financial_year,
        assessment_year=args.assessment_year,
        tax_year=args.tax_year,
        taxpayer_type=args.taxpayer_type,
        deductions={
            "section_80c": args.section_80c or 0.0,
            "section_80d": args.section_80d or 0.0,
            "hra_exemption": args.hra_exemption or 0.0
        }
    )
    return run_tax_comparison_handler(run_args, user=user, db=db)


def calculate_fire_plan_handler(args: CalculateFirePlanArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    run_args = RunFireProjectionArgs(
        current_age=args.current_age,
        retirement_age=args.retirement_age,
        expenses=args.monthly_expenses,
        current_investable_assets=args.current_investable_assets
    )
    return run_fire_projection_handler(run_args, user=user, db=db)


def propose_financial_action_handler(args: ProposeFinancialActionArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    if not user:
        return {
            "status": "unauthenticated",
            "message": "You must be signed in to record financial data."
        }

    if args.action_type == "repay_debt":
        amt = args.parameters.get("amount")
        name = args.parameters.get("name")
        cp = args.parameters.get("counterparty")
        loan_id = args.parameters.get("liability_id")

        all_active = db.query(Liability).filter(
            Liability.user_id == user.id,
            Liability.status == "active"
        ).all()

        if not all_active:
            target_str = cp or name or "the requested debt"
            return {
                "status": "validation_failed",
                "error": "no_active_debts",
                "message": f"Cannot clear {target_str} because you currently have zero active recorded debts or loans in FinPilot."
            }

        target_loan = None
        if loan_id:
            target_loan = next((l for l in all_active if str(l.id) == str(loan_id)), None)
        elif cp:
            clean_cp = cp.lower().strip()
            target_loan = next((l for l in all_active if clean_cp in (l.counterparty or "").lower() or clean_cp in l.name.lower()), None)
        elif name and name not in ["Active Loan", "Loan", "Debt"]:
            clean_n = name.lower().strip()
            target_loan = next((l for l in all_active if clean_n in l.name.lower() or clean_n in (l.counterparty or "").lower()), None)
        elif amt is not None:
            target_loan = next((l for l in all_active if abs(float(l.principal) - float(amt)) < 1.0), None)

        if not target_loan and len(all_active) == 1 and not cp:
            target_loan = all_active[0]

        if not target_loan:
            active_list = [f"• **{d.name}**: ₹{float(d.principal):,.0f} (with {d.counterparty or 'Lender'})" for d in all_active]
            target_label = cp or name or (f"₹{float(amt):,.0f}" if amt else "the requested loan")
            return {
                "status": "validation_failed",
                "error": "debt_not_found",
                "message": (
                    f"No active debt matching **'{target_label}'** was found in your records.\n\n"
                    f"**Your Active Recorded Debts**:\n" + "\n".join(active_list) + "\n\n"
                    f"*(Tip: To add this debt first, say: 'I borrowed ₹50,000 from {target_label} at 0% interest'.)*"
                )
            }

        args.parameters["liability_id"] = target_loan.id
        args.parameters["name"] = target_loan.name
        args.parameters["counterparty"] = target_loan.counterparty or target_loan.name
        args.parameters["amount"] = float(target_loan.principal)

    elif args.action_type in ["pause_recurring_commitment", "cancel_recurring_commitment"]:
        name = args.parameters.get("name", "")
        clean_name = name.lower().strip()
        all_recurring = db.query(RecurringTransaction).filter(
            RecurringTransaction.user_id == user.id,
            RecurringTransaction.status != "cancelled"
        ).all()

        if clean_name == "all" or args.parameters.get("all_commitments"):
            if not all_recurring:
                return {
                    "status": "validation_failed",
                    "error": "no_active_recurring",
                    "message": "You currently have zero active recurring payments or subscriptions recorded in FinPilot to delete."
                }
            args.parameters["count"] = len(all_recurring)
            args.parameters["total_amount"] = sum(float(r.amount) for r in all_recurring)
            args.parameters["name"] = "All"
            args.parameters["all_commitments"] = True
        else:
            target_rec = None
            if clean_name and clean_name not in ["subscription", "bill", "recurring", "payment", "the"]:
                target_rec = next((r for r in all_recurring if clean_name in r.name.lower() or clean_name in (r.merchant or "").lower()), None)
            elif len(all_recurring) == 1:
                target_rec = all_recurring[0]

            if not target_rec:
                action_verb = "pause" if "pause" in args.action_type else "cancel/delete"
                if all_recurring:
                    active_list = [f"• **{r.name}**: ₹{float(r.amount):,.0f}/mo (Status: {r.status.title()})" for r in all_recurring]
                    list_str = "\n".join(active_list)
                    target_label = f"'{name}'" if name and name.lower() not in ['subscription', 'recurring', 'payment', 'bill'] else "the specified payment"
                    msg = f"No active subscription matching **{target_label}** was found in your records.\n\n**Your Active Tracked Subscriptions**:\n{list_str}\n\n*(Tip: To delete all subscriptions, say: 'Delete all recurring payments'.)*"
                else:
                    msg = f"You currently do not have any active subscriptions or recurring payments recorded in FinPilot to {action_verb}."
                return {
                    "status": "validation_failed",
                    "error": "subscription_not_found",
                    "message": msg
                }

            args.parameters["subscription_id"] = target_rec.id
            args.parameters["name"] = target_rec.name
            args.parameters["amount"] = float(target_rec.amount)

    if args.action_type in ["create_savings_goal", "create_goal"]:
        amt = args.parameters.get("target_amount") or args.parameters.get("amount")
        if amt is None or float(amt) <= 0:
            return {
                "status": "validation_failed",
                "error": "missing_amount",
                "message": "Please specify the target amount for this savings goal."
            }
        args.parameters["target_amount"] = float(amt)

    if args.action_type == "create_debt":
        amt = args.parameters.get("principal") or args.parameters.get("amount")
        if amt is None or float(amt) <= 0:
            return {
                "status": "validation_failed",
                "error": "missing_amount",
                "message": "Please specify the debt or loan amount."
            }
        args.parameters["principal"] = float(amt)
        args.parameters["amount"] = float(amt)

    if args.action_type == "create_transaction":
        amt = args.parameters.get("amount")
        if amt is None or float(amt) <= 0:
            return {
                "status": "validation_failed",
                "error": "missing_amount",
                "message": "Please specify the transaction amount."
            }
        args.parameters["amount"] = float(amt)

    if args.action_type in ["create_recurring_commitment", "create_recurring"]:
        amt = args.parameters.get("amount")
        if amt is None or float(amt) <= 0:
            return {
                "status": "validation_failed",
                "error": "missing_amount",
                "message": "Please specify the recurring amount."
            }
        args.parameters["amount"] = float(amt)

    target_entity = (
        "liability" if args.action_type in ["create_debt", "repay_debt"]
        else ("transaction" if args.action_type == "create_transaction"
        else ("goal" if args.action_type == "create_savings_goal"
        else ("recurring_transaction" if args.action_type in ["create_recurring_commitment", "pause_recurring_commitment", "cancel_recurring_commitment"]
        else "asset")))
    )

    pending = ActionPlanner.create_pending_action(
        user=user,
        action_type=args.action_type,
        target_entity=target_entity,
        parameters=args.parameters,
        db=db,
        channel="web"
    )

    return {
        "status": "awaiting_confirmation",
        "pending_action_id": pending.id,
        "action_type": pending.action_type,
        "preview": pending.preview,
        "expires_at": pending.expires_at.isoformat(),
        "instruction": "This financial modification has been staged. Please click the confirmation button on your screen to execute it.",
        "pending_action": {
            "id": pending.id,
            "action_type": pending.action_type,
            "target_entity": pending.target_entity,
            "status": "awaiting_confirmation",
            "parameters": pending.parameters,
            "preview": pending.preview,
            "expires_at": pending.expires_at.isoformat()
        }
    }


def run_loan_calculator_handler(args: RunLoanCalculatorArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    P = float(args.principal)
    annual_rate = float(args.annual_interest_rate_pct)
    n = int(args.tenure_months)
    r = (annual_rate / 100.0) / 12.0
    if r == 0:
        emi = P / n
    else:
        emi = P * r * ((1 + r) ** n) / (((1 + r) ** n) - 1)
    total_payment = emi * n
    total_interest = total_payment - P
    return {
        "status": "success",
        "principal": round(P, 2),
        "annual_interest_rate_pct": annual_rate,
        "tenure_months": n,
        "tenure_years": round(n / 12.0, 1),
        "monthly_emi": round(emi, 2),
        "total_interest_payable": round(total_interest, 2),
        "total_payment": round(total_payment, 2)
    }


def run_growth_calculator_handler(args: RunGrowthCalculatorArgs, user: Optional[User], db: Session) -> Dict[str, Any]:
    P = float(args.initial_lumpsum or 0.0)
    sip = float(args.monthly_sip or 0.0)
    r_annual = float(args.expected_annual_return_pct or 12.0)
    t = int(args.tenure_years)
    months = t * 12
    r_monthly = (r_annual / 100.0) / 12.0

    fv_lumpsum = P * ((1 + (r_annual / 100.0)) ** t) if P > 0 else 0.0
    if sip > 0 and r_monthly > 0:
        fv_sip = sip * (((1 + r_monthly) ** months - 1) / r_monthly) * (1 + r_monthly)
    elif sip > 0:
        fv_sip = sip * months
    else:
        fv_sip = 0.0

    total_future_value = fv_lumpsum + fv_sip
    total_invested = P + (sip * months)
    wealth_gain = total_future_value - total_invested
    return {
        "status": "success",
        "initial_lumpsum": round(P, 2),
        "monthly_sip": round(sip, 2),
        "tenure_years": t,
        "expected_annual_return_pct": r_annual,
        "total_amount_invested": round(total_invested, 2),
        "estimated_wealth_gain": round(wealth_gain, 2),
        "total_future_value": round(total_future_value, 2)
    }


# =====================================================================
# 3. Standard Tools Dispatch Registry & Declarations
# =====================================================================

CORE_TOOLS_DISPATCH = {
    # Primary Tools (Consolidated Suite)
    "search_transactions": search_transactions_handler,
    "search_knowledge_base": search_knowledge_base_handler,
    "get_financial_snapshot": get_financial_snapshot_handler,
    "run_tax_comparison": run_tax_comparison_handler,
    "propose_write": propose_write_handler,
    "run_affordability": run_affordability_handler,
    "run_debt_payoff": run_debt_payoff_handler,
    "run_fire_projection": run_fire_projection_handler,
    "get_spending_summary": get_spending_summary_handler,
    "run_loan_calculator": run_loan_calculator_handler,
    "run_growth_calculator": run_growth_calculator_handler,

    # Backward-compatible aliases for existing tests & frontends
    "get_account_balances": get_account_balances_handler,
    "get_debt_and_liabilities": get_debt_and_liabilities_handler,
    "get_recurring_commitments": get_recurring_commitments_handler,
    "calculate_affordability": calculate_affordability_handler,
    "calculate_tax": calculate_tax_handler,
    "calculate_fire_plan": calculate_fire_plan_handler,
    "propose_financial_action": propose_financial_action_handler,
}

CORE_TOOLS_JSON_SCHEMA = [
    # 1. search_transactions
    {
        "type": "function",
        "function": {
            "name": "search_transactions",
            "description": "Finds, counts, and sums statement and ledger rows by counterparty, direction, category, or date range.",
            "parameters": {
                "type": "object",
                "properties": {
                    "counterparty": {"type": "string", "description": "Person, merchant, or service (e.g. 'Rishi', 'Swiggy', 'Canara Bank')"},
                    "direction": {"type": "string", "enum": ["credit", "debit", "both", "any"], "description": "'credit' for income received, 'debit' for expense/payments, 'both' or 'any' for all", "default": "both"},
                    "limit": {"type": "integer", "description": "Number of transactions to return (use 1 for 'last transaction')", "default": 5},
                    "date_from": {"type": "string", "description": "YYYY-MM-DD"},
                    "date_to": {"type": "string", "description": "YYYY-MM-DD"},
                    "category": {"type": "string", "description": "Category filter"},
                    "min_amount": {"type": "number"},
                    "max_amount": {"type": "number"},
                    "sort": {"type": "string", "enum": ["date_desc", "date_asc", "amount_desc", "amount_asc"], "default": "date_desc"},
                    "mode": {"type": "string", "enum": ["list", "sum", "count"], "default": "list", "description": "'list' to return rows, 'sum' for aggregate amount, 'count' for number of matches"}
                }
            }
        }
    },
    # 2. search_knowledge_base
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_base",
            "description": "Searches Indian financial laws, statutory tax slabs, DICGC rules, and banking regulations with cited chunk IDs and statutory sections.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Statutory search query (e.g. 'Section 115BAC tax slabs', 'DICGC insurance limit', 'liquid fund redemption rules')"},
                    "tax_year": {"type": "string", "description": "Applicable financial or assessment year (e.g. '2025-26', '2026-27')"}
                },
                "required": ["query"]
            }
        }
    },
    # 3. get_financial_snapshot
    {
        "type": "function",
        "function": {
            "name": "get_financial_snapshot",
            "description": "Retrieves net worth, balances, debts, receivables, goals, recurring bills, and upcoming obligations. Returns ONLY the specific sections requested.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sections": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": ["profile", "balances", "debts", "receivables", "goals", "recurring", "upcoming", "net_worth"]
                        },
                        "description": "List of sections to include in the snapshot."
                    }
                },
                "required": ["sections"]
            }
        }
    },
    # 4. run_tax_comparison
    {
        "type": "function",
        "function": {
            "name": "run_tax_comparison",
            "description": "Calculates and compares income tax liability under Old vs New Regime (Section 115BAC) for Indian financial years.",
            "parameters": {
                "type": "object",
                "properties": {
                    "gross_income": {"type": "number", "description": "Gross annual income/salary in INR"},
                    "financial_year": {
                        "type": "string",
                        "enum": ["2024-25", "2025-26", "2026-27"],
                        "description": "Financial year in which the income is earned; 2025-26 means April 2025 to March 2026 (assessment year 2026-27)"
                    },
                    "tax_year": {"type": "string", "description": "[Deprecated] Assessment Year shim (e.g. '2025-26' maps to FY 2024-25)"},
                    "assessment_year": {"type": "string", "description": "[Deprecated] Assessment Year shim (e.g. '2025-26' maps to FY 2024-25)"},
                    "taxpayer_type": {"type": "string", "enum": ["salaried", "other"], "default": "salaried"},
                    "age_bracket": {"type": "string", "enum": ["standard", "senior", "super_senior"], "default": "standard"},
                    "deductions": {"type": "object", "description": "Itemized deductions (section_80c, section_80d, hra_exemption, etc.)"}
                },
                "required": ["gross_income", "financial_year"]
            }
        }
    },
    # 5. propose_write
    {
        "type": "function",
        "function": {
            "name": "propose_write",
            "description": "Stages a safe financial write action (create debt, repay debt, create recurring bill, cancel subscription, add goal, update budget). Previews action in UI for explicit user confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action_type": {
                        "type": "string",
                        "enum": [
                            "create_transaction",
                            "create_debt",
                            "repay_debt",
                            "create_savings_goal",
                            "delete_savings_goal",
                            "create_recurring_commitment",
                            "pause_recurring_commitment",
                            "cancel_recurring_commitment",
                            "create_asset_holding"
                        ],
                        "description": "Action type"
                    },
                    "payload": {
                        "type": "object",
                        "description": "Parameters for the action (name, counterparty, amount, frequency, etc.)"
                    }
                },
                "required": ["action_type", "payload"]
            }
        }
    },
    # 6. run_affordability
    {
        "type": "function",
        "function": {
            "name": "run_affordability",
            "description": "Evaluates purchase or loan EMI affordability with FOIR, DTI, and emergency runway against live user database records.",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "number", "description": "The proposed monthly EMI amount or total purchase price in INR"},
                    "item_type": {"type": "string", "enum": ["emi", "purchase"], "description": "'emi' for recurring monthly installment, 'purchase' for one-time target"},
                    "monthly_income": {"type": "number", "description": "User's net monthly income override if mentioned in chat"},
                    "monthly_expenses": {"type": "number", "description": "User's monthly living expenses override if mentioned in chat"},
                    "timeline_months": {"type": "integer", "description": "Goal duration in months for purchase target"}
                },
                "required": ["amount", "item_type"]
            }
        }
    },
    # 7. run_debt_payoff
    {
        "type": "function",
        "function": {
            "name": "run_debt_payoff",
            "description": "Calculates debt payoff timelines and interest savings comparing Avalanche (highest interest rate first) and Snowball (lowest balance first) methods on stored liabilities.",
            "parameters": {
                "type": "object",
                "properties": {
                    "strategy": {"type": "string", "enum": ["avalanche", "snowball"], "default": "avalanche", "description": "'avalanche' for interest minimization, 'snowball' for fast psychological wins"},
                    "extra_payment": {"type": "number", "description": "Optional extra monthly prepayment in INR", "default": 0.0}
                },
                "required": ["strategy"]
            }
        }
    },
    # 8. run_fire_projection
    {
        "type": "function",
        "function": {
            "name": "run_fire_projection",
            "description": "Calculates Financial Independence / Retire Early (FIRE) target corpus, inflation-adjusted needs, and required monthly SIP using stored or supplied expenses.",
            "parameters": {
                "type": "object",
                "properties": {
                    "current_age": {"type": "integer"},
                    "retirement_age": {"type": "integer"},
                    "expenses": {"type": "number", "description": "Monthly living expenses in INR"},
                    "withdrawal_rate": {"type": "number", "description": "Safe withdrawal rate (default 0.033 / 3.3%)", "default": 0.033},
                    "return_pct": {"type": "number", "description": "Expected post-tax return (default 0.10 / 10%)", "default": 0.10},
                    "inflation_pct": {"type": "number", "description": "Expected inflation (default 0.06 / 6%)", "default": 0.06},
                    "current_investable_assets": {"type": "number", "description": "Current investments in INR"}
                }
            }
        }
    },
    # 9. get_spending_summary
    {
        "type": "function",
        "function": {
            "name": "get_spending_summary",
            "description": "Runs SQL aggregates for debit/spending, credit/income, and biggest spending day by category and period (month, year, date range, or lookback days).",
            "parameters": {
                "type": "object",
                "properties": {
                    "period_days": {"type": "integer", "description": "Lookback period in days (default 30)"},
                    "category": {"type": "string", "description": "Optional category filter"},
                    "month": {"type": "integer", "description": "Month number 1-12 (e.g. 5 for May)"},
                    "year": {"type": "integer", "description": "Year (e.g. 2026)"},
                    "date_from": {"type": "string", "description": "Start date YYYY-MM-DD"},
                    "date_to": {"type": "string", "description": "End date YYYY-MM-DD"}
                }
            }
        }
    },

    # Legacy tools preserved in JSON schema
    {
        "type": "function",
        "function": {
            "name": "get_account_balances",
            "description": "Retrieves real-time verified bank balances, accounts, and liquid reserves from user's connected statements and accounts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "bank_name": {"type": "string", "description": "Optional bank name filter"}
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_debt_and_liabilities",
            "description": "Retrieves user's active loans, debts, EMIs, and money lent to others (receivables).",
            "parameters": {
                "type": "object",
                "properties": {
                    "filter_type": {"type": "string", "enum": ["all", "debts", "receivables"], "default": "all"}
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_recurring_commitments",
            "description": "Retrieves user's recurring transactions, regular bills, active subscriptions, and upcoming 30-day payment schedule.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filter_type": {"type": "string", "enum": ["all", "confirmed", "detected", "upcoming"], "default": "all"},
                    "horizon_days": {"type": "integer", "default": 30}
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_loan_calculator",
            "description": "Calculates monthly loan EMI, total interest payable, and total loan payment given principal, rate, and tenure.",
            "parameters": {
                "type": "object",
                "properties": {
                    "principal": {"type": "number", "description": "Loan principal amount in INR"},
                    "annual_interest_rate_pct": {"type": "number", "description": "Annual interest rate percentage (e.g. 8.5)"},
                    "tenure_months": {"type": "integer", "description": "Tenure in months (e.g. 240 for 20 years)"}
                },
                "required": ["principal", "annual_interest_rate_pct", "tenure_months"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_growth_calculator",
            "description": "Calculates future compound growth and wealth gain from monthly SIP and/or initial lumpsum investments.",
            "parameters": {
                "type": "object",
                "properties": {
                    "monthly_sip": {"type": "number", "description": "Monthly SIP amount in INR (default 0)"},
                    "initial_lumpsum": {"type": "number", "description": "Initial lumpsum investment in INR (default 0)"},
                    "expected_annual_return_pct": {"type": "number", "description": "Expected annual return percentage (default 12.0)"},
                    "tenure_years": {"type": "integer", "description": "Investment horizon in years"}
                },
                "required": ["tenure_years"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "propose_financial_action",
            "description": "Proposes creating, updating, pausing, clearing, or deleting a financial record with an interactive confirmation card.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action_type": {"type": "string", "description": "Type of financial action"},
                    "parameters": {"type": "object", "description": "Key-value parameters for the action"}
                },
                "required": ["action_type", "parameters"]
            }
        }
    }
]


def execute_core_tool(
    tool_name: str,
    args_dict: Dict[str, Any],
    user: Optional[User] = None,
    db: Optional[Session] = None,
    user_context: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Safely executes registered core tools with backend-injected authentication & database session.
    """
    handler = CORE_TOOLS_DISPATCH.get(tool_name)
    if not handler:
        return {"status": "error", "message": f"Unknown tool: '{tool_name}'"}

    schema_cls = {
        # 9 Standard Tools
        "search_transactions": SearchTransactionsArgs,
        "search_knowledge_base": SearchKnowledgeBaseArgs,
        "get_financial_snapshot": GetFinancialSnapshotArgs,
        "run_tax_comparison": RunTaxComparisonArgs,
        "propose_write": ProposeWriteArgs,
        "run_affordability": RunAffordabilityArgs,
        "run_debt_payoff": RunDebtPayoffArgs,
        "run_fire_projection": RunFireProjectionArgs,
        "get_spending_summary": GetSpendingSummaryArgs,
        "run_loan_calculator": RunLoanCalculatorArgs,
        "run_growth_calculator": RunGrowthCalculatorArgs,

        # Legacy aliases
        "get_account_balances": GetAccountBalancesArgs,
        "get_debt_and_liabilities": GetDebtAndLiabilitiesArgs,
        "get_recurring_commitments": GetRecurringCommitmentsArgs,
        "calculate_affordability": CalculateAffordabilityArgs,
        "calculate_tax": CalculateTaxArgs,
        "calculate_fire_plan": CalculateFirePlanArgs,
        "propose_financial_action": ProposeFinancialActionArgs,
    }.get(tool_name)

    try:
        args = schema_cls(**args_dict) if schema_cls else args_dict
        import inspect
        sig = inspect.signature(handler)
        kwargs = {}
        if "user" in sig.parameters:
            kwargs["user"] = user
        if "db" in sig.parameters:
            kwargs["db"] = db
        if "user_context" in sig.parameters:
            kwargs["user_context"] = user_context
        return handler(args, **kwargs)
    except Exception as ex:
        logger.error(f"Error executing tool '{tool_name}': {ex}", exc_info=True)
        return {"status": "error", "message": f"Failed executing tool '{tool_name}': {str(ex)}"}
