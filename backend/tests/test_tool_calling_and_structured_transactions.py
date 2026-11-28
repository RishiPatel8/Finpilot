import pytest
import uuid
from datetime import date
from decimal import Decimal
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.financial import Transaction
from app.finance.statement.pipeline import extract_counterparty, StatementPipeline
from app.ai.tools_registry import execute_core_tool
from app.ai.agent import FinancialAgent


@pytest.fixture
def sample_user(db_session: Session):
    unique_id = uuid.uuid4().hex[:8]
    user = User(
        email=f"rishi_{unique_id}@finpilot.io",
        full_name="Kowshik Test",
        hashed_password="fakehashedpassword",
        role="salaried"
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def test_1_extract_counterparty_patterns():
    # 1. UPI format
    raw, norm = extract_counterparty("UPI/CR/123456789/RISHI M PATEL/PYTM/payment")
    assert "RISHI" in raw
    assert "rishi" in norm

    # 2. NEFT format
    raw2, norm2 = extract_counterparty("NEFT CR-PUNBH12345-RISHI M PATEL-N12345")
    assert "RISHI" in raw2
    assert "rishi" in norm2

    # 3. IMPS format
    raw3, norm3 = extract_counterparty("IMPS/P2A/12345/SWIGGY FOOD/HDFC")
    assert "SWIGGY" in raw3
    assert "swiggy" in norm3

    # 4. POS format
    raw4, norm4 = extract_counterparty("POS 9876 AMAZON RETAIL BANGALORE")
    assert "AMAZON" in raw4


def test_2_search_transactions_tool_structured_query(db_session: Session, sample_user: User):
    # Seed transactions for the user
    t1 = Transaction(
        user_id=sample_user.id,
        date=date(2026, 10, 12),
        amount=Decimal("5000.00"),
        type="income",
        category="Transfers",
        description="UPI/CR/123456/RISHI M PATEL/PYTM",
        counterparty_raw="RISHI M PATEL",
        counterparty_norm="rishi m patel",
        stmt_seq=1
    )
    t2 = Transaction(
        user_id=sample_user.id,
        date=date(2026, 10, 20),
        amount=Decimal("450.00"),
        type="expense",
        category="Dining",
        description="POS 1234 SWIGGY BANGALORE",
        counterparty_raw="SWIGGY",
        counterparty_norm="swiggy",
        stmt_seq=2
    )
    t3 = Transaction(
        user_id=sample_user.id,
        date=date(2026, 10, 25),
        amount=Decimal("12000.00"),
        type="income",
        category="Transfers",
        description="UPI/CR/999888/RISHI M PATEL/PYTM",
        counterparty_raw="RISHI M PATEL",
        counterparty_norm="rishi m patel",
        stmt_seq=3
    )
    db_session.add_all([t1, t2, t3])
    db_session.commit()

    # Query for "what was the last amount received from Rishi"
    res = execute_core_tool(
        tool_name="search_transactions",
        args_dict={
            "counterparty": "rishi",
            "direction": "credit",
            "limit": 1
        },
        user=sample_user,
        db=db_session
    )

    assert res["status"] == "success"
    assert len(res["matches"]) == 1
    last_tx = res["matches"][0]
    # The last credit was on 2026-10-25 of 12,000
    assert last_tx["date"] == "2026-10-25"
    assert float(last_tx["amount"]) == 12000.0
    assert "RISHI" in last_tx["counterparty"]
    assert res["data_through"] == "2026-10-25"
    assert res["total_matches"] == 2


def test_3_ambiguous_counterparty_detection(db_session: Session, sample_user: User):
    t_a = Transaction(
        user_id=sample_user.id,
        date=date(2026, 9, 1),
        amount=Decimal("1000.00"),
        type="income",
        category="Transfers",
        description="UPI/CR/111/RISHI SHARMA",
        counterparty_raw="RISHI SHARMA",
        counterparty_norm="rishi sharma",
        stmt_seq=10
    )
    t_b = Transaction(
        user_id=sample_user.id,
        date=date(2026, 9, 2),
        amount=Decimal("2000.00"),
        type="income",
        category="Transfers",
        description="UPI/CR/222/RISHI KUMAR",
        counterparty_raw="RISHI KUMAR",
        counterparty_norm="rishi kumar",
        stmt_seq=11
    )
    db_session.add_all([t_a, t_b])
    db_session.commit()

    res = execute_core_tool(
        tool_name="search_transactions",
        args_dict={
            "counterparty": "rishi",
            "direction": "credit",
            "limit": 5
        },
        user=sample_user,
        db=db_session
    )

    assert res["status"] == "success"
    assert len(res["ambiguous_names"]) >= 2
    assert "rishi sharma" in res["ambiguous_names"]
    assert "rishi kumar" in res["ambiguous_names"]


def test_4_safe_write_actions_block_conversational_ok(db_session: Session, sample_user: User):
    # Propose an action (e.g. record a debt) with unambiguous parameters
    res_stage = FinancialAgent.process_message(
        message="I borrowed 50000 from Rohan at 8.5% annual interest for 24 months",
        user=sample_user,
        db=db_session
    )
    assert res_stage["status"] == "awaiting_confirmation"
    action_id = res_stage["pending_action"]["id"]

    # User types "ok" - MUST be blocked and require explicit button confirmation
    res_ok = FinancialAgent.process_message(
        message="ok",
        user=sample_user,
        db=db_session
    )
    assert res_ok["status"] == "awaiting_confirmation"
    assert "Button Confirmation Required" in res_ok["content"]

    # User types "sure" - MUST also be blocked
    res_sure = FinancialAgent.process_message(
        message="sure, do it",
        user=sample_user,
        db=db_session
    )
    assert res_sure["status"] == "awaiting_confirmation"
    assert "Button Confirmation Required" in res_sure["content"]

    # User confirms via explicit confirmation payload (as sent by button click)
    confirm_payload = f'{{"action": "confirm_pending_action", "action_id": "{action_id}"}}'
    res_confirmed = FinancialAgent.process_message(
        message=confirm_payload,
        user=sample_user,
        db=db_session
    )
    assert res_confirmed["status"] in ["success", "succeeded"]


def test_5_no_invented_defaults_when_user_data_missing(db_session: Session, sample_user: User):
    # Query affordability without profile data or prompt numbers
    res = FinancialAgent.process_message(
        message="Can I afford a new car?",
        user=sample_user,
        db=db_session
    )
    # The agent/model must prompt the user for their income rather than inventing 60,000 / 25,000 defaults
    content_lower = res["content"].lower()
    assert any(term in content_lower for term in ["monthly income", "net monthly income", "your income", "details", "numbers", "budget"])


def test_6_search_transactions_modes(db_session: Session, sample_user: User):
    # Seed a transaction
    t = Transaction(
        user_id=sample_user.id,
        date=date(2026, 11, 1),
        amount=Decimal("1500.00"),
        type="income",
        category="Salary",
        description="Salary credit",
        counterparty_raw="Company",
        counterparty_norm="company"
    )
    db_session.add(t)
    db_session.commit()

    # Test mode="count" and mode="sum"
    res_count = execute_core_tool(
        tool_name="search_transactions",
        args_dict={"direction": "credit", "mode": "count"},
        user=sample_user,
        db=db_session
    )
    assert res_count["status"] == "success"
    assert "total_matches" in res_count
    assert "matches" not in res_count

    res_sum = execute_core_tool(
        tool_name="search_transactions",
        args_dict={"direction": "credit", "mode": "sum"},
        user=sample_user,
        db=db_session
    )
    assert res_sum["status"] == "success"
    assert "sum_amount" in res_sum
    assert res_sum["sum_amount"] >= 1500.0


def test_7_get_financial_snapshot(db_session: Session, sample_user: User):
    res = execute_core_tool(
        tool_name="get_financial_snapshot",
        args_dict={"sections": ["balances", "debts", "net_worth"]},
        user=sample_user,
        db=db_session
    )
    assert res["status"] == "success"
    assert "snapshot" in res
    assert "balances" in res["snapshot"]
    assert "debts" in res["snapshot"]
    assert "net_worth" in res["snapshot"]
    # Unrequested sections should not be returned
    assert "goals" not in res["snapshot"]


def test_8_run_tax_comparison(db_session: Session, sample_user: User):
    res = execute_core_tool(
        tool_name="run_tax_comparison",
        args_dict={
            "gross_income": 1200000.0,
            "tax_year": "2025-26",
            "deductions": {"section_80c": 150000.0}
        },
        user=sample_user,
        db=db_session
    )
    assert res["status"] == "success"
    assert "recommended_regime" in res
    assert "new_regime" in res
    assert "old_regime" in res
    assert res["new_regime"]["total_tax"] >= 0


def test_9_run_affordability_and_missing_data(db_session: Session, sample_user: User):
    # Without income
    res_missing = execute_core_tool(
        tool_name="run_affordability",
        args_dict={"amount": 25000.0, "item_type": "emi"},
        user=sample_user,
        db=db_session
    )
    assert res_missing["ok"] is False
    assert res_missing["error"] == "missing_data"

    # With explicit income
    res_ok = execute_core_tool(
        tool_name="run_affordability",
        args_dict={"amount": 15000.0, "item_type": "emi", "monthly_income": 80000.0},
        user=sample_user,
        db=db_session
    )
    assert res_ok["ok"] is True
    assert res_ok["status"] == "success"
    assert "foir_pct" in res_ok
    assert res_ok["is_affordable"] is True


def test_10_run_debt_payoff_and_fire(db_session: Session, sample_user: User):
    # Debt payoff
    res_debt = execute_core_tool(
        tool_name="run_debt_payoff",
        args_dict={"strategy": "avalanche", "extra_payment": 5000.0},
        user=sample_user,
        db=db_session
    )
    assert res_debt["status"] == "success"

    # FIRE projection
    res_fire = execute_core_tool(
        tool_name="run_fire_projection",
        args_dict={"current_age": 28, "retirement_age": 50, "expenses": 40000.0},
        user=sample_user,
        db=db_session
    )
    assert res_fire["ok"] is True
    assert res_fire["fire_target_today"] > 0


def test_11_get_spending_summary(db_session: Session, sample_user: User):
    res_spend = execute_core_tool(
        tool_name="get_spending_summary",
        args_dict={"period_days": 60},
        user=sample_user,
        db=db_session
    )
    assert res_spend["status"] == "success"
    assert "total_spent" in res_spend
    assert "categories_breakdown" in res_spend
    assert res_spend["replaces"] == "find_overspending"

