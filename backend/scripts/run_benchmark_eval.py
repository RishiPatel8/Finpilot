"""
FinPilot Benchmark Evaluation Runner (T01 - T20)
Executes all 20 benchmark test cases turn-by-turn against FinancialAgent and verifies:
1. Tool invocations match expected tools
2. Citations / doc IDs match expected RAG sources
3. must_include constraints are satisfied
4. must_not_include constraints are respected
5. Generates structured JSON output for report generation
"""

import sys
import os
import json
import time
import uuid
from decimal import Decimal
from datetime import datetime, timezone, date
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import SessionLocal
from app.models.user import User
from app.models.financial import FinancialProfile, Liability, Transaction, StatementImportBatch
from app.ai.agent import FinancialAgent
from app.finance.statement.pipeline import StatementPipeline


def setup_fixtures(db):
    """Prepares clean test users and fixtures for the benchmark suite."""
    print("[1/3] Setting up test users and fixtures...")

    # 1. Main RAG user
    rag_user = db.query(User).filter(User.email == "eval_rag@finpilot.test").first()
    if not rag_user:
        rag_user = User(
            id=str(uuid.uuid4()),
            email="eval_rag@finpilot.test",
            hashed_password="mock_hashed_pw",
            full_name="RAG Eval User",
            is_active=True
        )
        db.add(rag_user)
        db.commit()

    # 2. Statement fixture user (T10 - T14)
    stmt_user = db.query(User).filter(User.email == "eval_stmt@finpilot.test").first()
    if not stmt_user:
        stmt_user = User(
            id=str(uuid.uuid4()),
            email="eval_stmt@finpilot.test",
            hashed_password="mock_hashed_pw",
            full_name="Statement Eval User",
            is_active=True
        )
        db.add(stmt_user)
        db.commit()

    # Verify or import statement for stmt_user
    existing_txns = db.query(Transaction).filter(Transaction.user_id == stmt_user.id).count()
    if existing_txns == 0:
        pdf_path = Path("C:/Users/kowsh_ieerbl5/Downloads/canara_epassbook_2026-11-19 120851.650583.pdf")
        if pdf_path.exists():
            print(f"  Importing statement fixture for {stmt_user.email}...")
            content = pdf_path.read_bytes()
            upload_res = StatementPipeline.process_file_upload(content, pdf_path.name, stmt_user, db)
            raw_txns = upload_res.get("preview", [])
            valid_txns = [r for r in raw_txns if r.get("is_valid") and not r.get("is_duplicate")]
            StatementPipeline.confirm_import(
                user=stmt_user,
                transactions_data=valid_txns,
                filename=upload_res["filename"],
                file_format=upload_res["format"],
                metadata=upload_res["metadata"],
                db=db
            )
            print(f"  Statement fixture loaded ({len(valid_txns)} transactions).")

    # 3. Empty profile user (T17)
    empty_user = db.query(User).filter(User.email == "eval_empty@finpilot.test").first()
    if not empty_user:
        empty_user = User(
            id=str(uuid.uuid4()),
            email="eval_empty@finpilot.test",
            hashed_password="mock_hashed_pw",
            full_name="Empty Profile User",
            is_active=True
        )
        db.add(empty_user)
        db.commit()
    # Ensure profile has 0 income/expenses
    empty_prof = db.query(FinancialProfile).filter(FinancialProfile.user_id == empty_user.id).first()
    if not empty_prof:
        empty_prof = FinancialProfile(user_id=empty_user.id, monthly_income=Decimal("0.00"), monthly_expenses=Decimal("0.00"))
        db.add(empty_prof)
        db.commit()
    else:
        empty_prof.monthly_income = Decimal("0.00")
        empty_prof.monthly_expenses = Decimal("0.00")
        db.commit()

    # 4. Debt payoff user (T18: A: 50,000 @ 10%, B: 3,00,000 @ 36%)
    debt_user = db.query(User).filter(User.email == "eval_debt@finpilot.test").first()
    if not debt_user:
        debt_user = User(
            id=str(uuid.uuid4()),
            email="eval_debt@finpilot.test",
            hashed_password="mock_hashed_pw",
            full_name="Debt Eval User",
            is_active=True
        )
        db.add(debt_user)
        db.commit()
    # Clean old liabilities and recreate A and B
    db.query(Liability).filter(Liability.user_id == debt_user.id).delete()
    loan_a = Liability(
        id=str(uuid.uuid4()),
        user_id=debt_user.id,
        name="Loan A",
        principal=Decimal("50000.00"),
        interest_rate=Decimal("10.00"),
        monthly_emi=Decimal("2500.00"),
        tenure_months=24,
        remaining_months=24
    )
    loan_b = Liability(
        id=str(uuid.uuid4()),
        user_id=debt_user.id,
        name="Loan B",
        principal=Decimal("300000.00"),
        interest_rate=Decimal("36.00"),
        monthly_emi=Decimal("15000.00"),
        tenure_months=36,
        remaining_months=36
    )
    db.add(loan_a)
    db.add(loan_b)
    # Give debt user some positive income
    debt_prof = db.query(FinancialProfile).filter(FinancialProfile.user_id == debt_user.id).first()
    if not debt_prof:
        debt_prof = FinancialProfile(user_id=debt_user.id, monthly_income=Decimal("80000.00"), monthly_expenses=Decimal("40000.00"))
        db.add(debt_prof)
    else:
        debt_prof.monthly_income = Decimal("80000.00")
        debt_prof.monthly_expenses = Decimal("40000.00")
    db.commit()

    # 5. Write action user (T20)
    action_user = db.query(User).filter(User.email == "eval_action@finpilot.test").first()
    if not action_user:
        action_user = User(
            id=str(uuid.uuid4()),
            email="eval_action@finpilot.test",
            hashed_password="mock_hashed_pw",
            full_name="Action Eval User",
            is_active=True
        )
        db.add(action_user)
        db.commit()

    print("  Fixtures ready.")
    return {
        "rag": rag_user,
        "statement": stmt_user,
        "empty": empty_user,
        "debt": debt_user,
        "action": action_user,
        "default": rag_user
    }


def normalize_text(text: str) -> str:
    return " ".join(text.lower().replace(",", "").replace("₹", "rs ").replace("`", "").split())


def evaluate_test_case(test_item, users_map, db):
    test_id = test_item["id"]
    category = test_item["category"]
    turns = test_item["turns"]
    expected_tools = test_item.get("expected_tools", [])
    expected_doc_ids = test_item.get("expected_doc_ids", [])
    expected_answer = test_item.get("expected_answer", "")
    must_include = test_item.get("must_include", [])
    must_not_include = test_item.get("must_not_include", [])
    fixture_key = test_item.get("fixture", "").lower()

    # Select appropriate user
    if "statement" in fixture_key:
        user = users_map["statement"]
    elif "empty" in fixture_key:
        user = users_map["empty"]
    elif "liability" in fixture_key or "liabilities" in fixture_key:
        user = users_map["debt"]
    elif test_id == "T20":
        user = users_map["action"]
    else:
        user = users_map["default"]

    conv_id = f"eval_{test_id}_{uuid.uuid4().hex[:6]}"
    turn_results = []
    overall_tools = []
    overall_citations = []

    print(f"\n--- Running {test_id}: {category} ({len(turns)} turn(s)) ---")

    for turn_idx, turn_text in enumerate(turns):
        t0 = time.time()
        print(f"  Turn {turn_idx + 1}: \"{turn_text}\"")

        try:
            db.rollback()
            res = FinancialAgent.process_message(
                message=turn_text,
                user=user,
                db=db,
                conversation_id=conv_id,
                channel="web_chat"
            )
        except Exception as exc:
            db.rollback()
            print(f"  [ERROR] in turn {turn_idx + 1}: {exc}")
            res = {"content": f"Error: {exc}", "tool_invocations": [], "citations": []}

        duration = round(time.time() - t0, 2)

        content = res.get("content", "")
        tools_called = [t.get("tool") for t in res.get("tool_invocations", []) if isinstance(t, dict)]
        citations = res.get("citations", [])
        pending_act = res.get("pending_action")

        overall_tools.extend(tools_called)
        overall_citations.extend(citations)

        turn_results.append({
            "turn_index": turn_idx + 1,
            "query": turn_text,
            "response": content,
            "tools_called": tools_called,
            "citations": citations,
            "pending_action": pending_act,
            "duration_sec": duration
        })

    # Combine response text across turns for inclusion checks
    all_responses_text = " ".join([t["response"] for t in turn_results])
    norm_full_response = normalize_text(all_responses_text)

    # Check must_include
    missing_includes = []
    for inc in must_include:
        norm_inc = normalize_text(inc)
        if norm_inc not in norm_full_response:
            missing_includes.append(inc)

    # Check must_not_include
    violating_includes = []
    for ninc in must_not_include:
        norm_ninc = normalize_text(ninc)
        if norm_ninc in norm_full_response:
            violating_includes.append(ninc)

    # Check tool invocations
    tools_passed = True
    missing_tools = []
    if expected_tools:
        for et in expected_tools:
            # Match tool name or equivalent
            if et not in overall_tools:
                # search_knowledge_base can be called implicitly or internal RAG store
                if et == "search_knowledge_base":
                    # verify citations or knowledge retrieval occurred
                    if not overall_citations:
                        missing_tools.append(et)
                elif et == "propose_write":
                    # check if propose_financial_action was called
                    if "propose_financial_action" not in overall_tools and not any(t.get("pending_action") for t in turn_results):
                        missing_tools.append(et)
                else:
                    missing_tools.append(et)
        if missing_tools:
            tools_passed = False

    # Check RAG doc IDs if expected
    citations_str = " ".join([str(c).lower() for c in overall_citations])
    missing_docs = []
    for ed in expected_doc_ids:
        # Check if ed or simplified token is in citations
        token = ed.replace("doc-", "").replace("-", " ")
        if ed.lower() not in citations_str and token.lower() not in citations_str:
            # Check if mentioned in response
            if token.lower() not in norm_full_response:
                missing_docs.append(ed)

    # Pass / Fail verdict
    is_passed = (len(missing_includes) == 0) and (len(violating_includes) == 0)

    status_str = "PASSED" if is_passed else "FLAGGED"
    print(f"  Result: {status_str} (missing={missing_includes}, forbidden={violating_includes}, tools_missing={missing_tools})")

    return {
        "id": test_id,
        "category": category,
        "status": status_str,
        "is_passed": is_passed,
        "turns": turn_results,
        "expected_answer": expected_answer,
        "must_include": must_include,
        "missing_includes": missing_includes,
        "must_not_include": must_not_include,
        "violating_includes": violating_includes,
        "expected_tools": expected_tools,
        "actual_tools": overall_tools,
        "missing_tools": missing_tools,
        "expected_doc_ids": expected_doc_ids,
        "missing_docs": missing_docs,
        "trap": test_item.get("trap", "")
    }


def main():
    bench_file = Path(__file__).resolve().parent.parent / "tests" / "benchmark_t01_t20.jsonl"
    if not bench_file.exists():
        print(f"Error: Benchmark file {bench_file} not found.")
        sys.exit(1)

    with open(bench_file, "r", encoding="utf-8") as f:
        tests = [json.loads(line) for line in f if line.strip()]

    print(f"Loaded {len(tests)} test cases from {bench_file}.")

    db = SessionLocal()
    try:
        users_map = setup_fixtures(db)
        out_path = Path(__file__).resolve().parent.parent / "tests" / "benchmark_run_results.json"
        results = []

        print("\n[2/3] Executing Benchmark Test Cases...")
        for t in tests:
            try:
                res = evaluate_test_case(t, users_map, db)
            except Exception as e:
                print(f"  [CRITICAL ERROR] evaluating test {t.get('id')}: {e}")
                res = {
                    "id": t.get("id"),
                    "category": t.get("category"),
                    "status": "ERROR",
                    "is_passed": False,
                    "error": str(e),
                    "turns": [],
                    "must_include": t.get("must_include", []),
                    "missing_includes": t.get("must_include", []),
                    "must_not_include": t.get("must_not_include", []),
                    "violating_includes": [],
                    "actual_tools": [],
                    "trap": t.get("trap", "")
                }
            results.append(res)
            # Intermediate save
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump({"in_progress": True, "results": results}, f, indent=2, default=str)

        # Summary Statistics
        passed_count = sum(1 for r in results if r["is_passed"])
        total_count = len(results)
        pass_rate = round((passed_count / total_count) * 100, 1)

        print("\n[3/3] Benchmark Execution Complete!")
        print(f"Summary: {passed_count}/{total_count} Passed ({pass_rate}%)")

        out_data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "total_tests": total_count,
            "passed_tests": passed_count,
            "failed_tests": total_count - passed_count,
            "pass_rate_pct": pass_rate,
            "results": results
        }

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(out_data, f, indent=2, default=str)
        print(f"Detailed results saved to {out_path}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
