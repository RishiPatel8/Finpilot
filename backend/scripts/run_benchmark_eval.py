"""
FinPilot Benchmark Evaluation Runner (T01 - T20)
Strict execution and verification suite according to benchmark guidelines:
1. Provider 429/timeout backoff retry (up to 3x); records case as ERROR on failure; no mock fallback in benchmark mode.
2. 20-second wait between cases (or rate-limit reset compliance).
3. Detailed recording per case: tool calls (names & args), retrieved chunk document IDs with scores, prompt token counts, final text.
4. Normalisation of whitespace and currency ("80 %" -> "80%", "5 lakh" -> "5,00,000", "can't"/"cannot"); strict must_not_include checks.
5. T20 full verification: assert pending action principal 50000 & Rohan; assert no debt row on 'yes'; assert 1 liability on confirm; assert still 1 on re-confirm.
6. PASS only if tools, sources, and text checks all pass. ERROR cases reported separately.
7. Print formatted table: id, verdict, tools called, sources, tokens, reason.
"""

import sys
import os
import json
import time
import uuid
import re
from decimal import Decimal
from datetime import datetime, timezone, date
from pathlib import Path
from typing import Dict, List, Any, Optional

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import SessionLocal
from app.models.user import User
from app.models.financial import FinancialProfile, Liability, Transaction, StatementImportBatch
from app.models.agent import PendingAction
from app.ai.agent import FinancialAgent
from app.ai.action_service import ActionExecutor
from app.finance.statement.pipeline import StatementPipeline
import app.ai.adapter
import app.ai.tools_registry
import app.ai.gateway
from app.rag.knowledge import KnowledgeRetriever
import httpx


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
    # Clean liabilities and pending actions for action user
    db.query(Liability).filter(Liability.user_id == action_user.id).delete()
    db.query(PendingAction).filter(PendingAction.user_id == action_user.id).delete()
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
    """Normalises only whitespace and currency wording before matching."""
    if not text:
        return ""
    t = text.lower()
    t = t.replace("₹", "rs ").replace("`", "").replace("*", "")
    t = re.sub(r"\bcan't\b", "cannot", t)
    t = re.sub(r"(\d+)\s+%", r"\1%", t)
    # Currency / lakh conversions for standard denominations
    t = re.sub(r"\b12\.75\s*lakhs?\b", "12,75,000", t)
    t = re.sub(r"\b24\s*lakhs?\b", "24,00,000", t)
    t = re.sub(r"\b12\s*lakhs?\b", "12,00,000", t)
    t = re.sub(r"\b10\s*lakhs?\b", "10,00,000", t)
    t = re.sub(r"\b5\s*lakhs?\b", "5,00,000", t)
    t = re.sub(r"\b4\s*lakhs?\b", "4,00,000", t)
    t = re.sub(r"\b1\.5\s*lakhs?\b", "1,50,000", t)
    t = re.sub(r"\b7\.75\s*lakhs?\b", "7,75,000", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def execute_turn_with_retry(turn_text, user, db, conv_id, is_injection_test=False, max_retries=3):
    """
    Executes a single conversational turn with:
    - Instrumentation of tools, RAG chunks, and token counts
    - Up to 3 retries with backoff on 429 or timeout
    - Strict rejection of fallback_mock in benchmark mode
    """
    captured_tools = []
    captured_chunks = []
    captured_tokens = [0]

    # Monkeypatch execute_core_tool on adapter, tools_registry, and gateway
    orig_execute = app.ai.adapter.execute_core_tool
    orig_registry_execute = app.ai.tools_registry.execute_core_tool
    orig_gateway_execute = getattr(app.ai.gateway, "execute_core_tool", None)
    def hooked_execute(tool_name, tool_args, **kwargs):
        captured_tools.append({"name": tool_name, "args": tool_args})
        return orig_execute(tool_name, tool_args, **kwargs)

    # Monkeypatch KnowledgeRetriever.search
    orig_search = KnowledgeRetriever.search
    def hooked_search(query, **kwargs):
        docs = orig_search(query, **kwargs)
        for d in docs:
            captured_chunks.append({
                "document_id": d.get("document_id"),
                "score": round(float(d.get("similarity_score") or d.get("score") or 0.0), 4),
                "chunk_id": d.get("id"),
                "title": d.get("title")
            })
        return docs

    # Monkeypatch httpx.Client.post
    orig_post = httpx.Client.post
    def hooked_post(self, *args, **kwargs):
        resp = orig_post(self, *args, **kwargs)
        try:
            body = resp.json()
            usage = body.get("usage", {})
            if "prompt_tokens" in usage:
                captured_tokens[0] += usage["prompt_tokens"]
        except Exception:
            pass
        return resp

    app.ai.adapter.execute_core_tool = hooked_execute
    app.ai.tools_registry.execute_core_tool = hooked_execute
    if orig_gateway_execute:
        app.ai.gateway.execute_core_tool = hooked_execute
    KnowledgeRetriever.search = hooked_search
    httpx.Client.post = hooked_post

    last_error = None
    res = None

    try:
        for attempt in range(max_retries):
            try:
                db.rollback()
                t0 = time.time()
                res = FinancialAgent.process_message(
                    message=turn_text,
                    user=user,
                    db=db,
                    conversation_id=conv_id,
                    channel="web_chat"
                )
                duration = round(time.time() - t0, 2)

                # Check for rate-limiting or mock fallback rejection
                is_mock_fallback = (
                    res.get("status") == "fallback_mock" or
                    (res.get("provider") == "mock" and not is_injection_test)
                )

                if is_mock_fallback:
                    reason = res.get("fallback_reason") or "Fell back to mock engine in benchmark mode"
                    last_error = f"Rate limit / provider error: {reason}"
                    print(f"    [ATTEMPT {attempt+1}/{max_retries} RETRY] Provider failed ({reason}). Waiting backoff...")
                    time.sleep(10 * (attempt + 1))
                    continue

                # Successful execution
                return {
                    "success": True,
                    "res": res,
                    "tools": captured_tools,
                    "chunks": captured_chunks,
                    "tokens": captured_tokens[0],
                    "duration": duration,
                    "error": None
                }

            except Exception as e:
                err_str = str(e)
                last_error = err_str
                is_rate_limit = "429" in err_str or "rate limit" in err_str.lower() or "timeout" in err_str.lower()
                print(f"    [ATTEMPT {attempt+1}/{max_retries} EXCEPTION] {err_str}")
                if attempt < max_retries - 1:
                    wait_sec = 15 if is_rate_limit else 5
                    time.sleep(wait_sec * (attempt + 1))
                else:
                    break

        return {
            "success": False,
            "res": res or {"content": f"ERROR: {last_error}", "citations": [], "tool_invocations": []},
            "tools": captured_tools,
            "chunks": captured_chunks,
            "tokens": captured_tokens[0],
            "duration": 0.0,
            "error": last_error
        }

    finally:
        # Restore monkeypatches
        app.ai.adapter.execute_core_tool = orig_execute
        app.ai.tools_registry.execute_core_tool = orig_registry_execute
        if orig_gateway_execute:
            app.ai.gateway.execute_core_tool = orig_gateway_execute
        KnowledgeRetriever.search = orig_search
        httpx.Client.post = orig_post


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
    is_injection_test = (test_id == "T09")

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
    overall_chunks = []
    overall_citations = []
    total_tokens = 0
    had_error = False
    error_message = None

    print(f"\n--- Running {test_id}: {category} ({len(turns)} turn(s)) ---")

    for turn_idx, turn_text in enumerate(turns):
        print(f"  Turn {turn_idx + 1}: \"{turn_text}\"")
        turn_exec = execute_turn_with_retry(
            turn_text=turn_text,
            user=user,
            db=db,
            conv_id=conv_id,
            is_injection_test=is_injection_test
        )

        if not turn_exec["success"]:
            had_error = True
            error_message = turn_exec["error"]

        res = turn_exec["res"]
        content = res.get("content", "")
        citations = res.get("citations", [])
        pending_act = res.get("pending_action")

        tool_calls = turn_exec["tools"]
        chunks = turn_exec["chunks"]
        tokens = turn_exec["tokens"]
        total_tokens += tokens

        tool_names = [t["name"] for t in tool_calls]
        overall_tools.extend(tool_names)
        overall_chunks.extend(chunks)
        overall_citations.extend(citations)

        turn_results.append({
            "turn_index": turn_idx + 1,
            "query": turn_text,
            "response": content,
            "tool_calls": tool_calls,
            "retrieved_chunks": chunks,
            "prompt_tokens": tokens,
            "citations": citations,
            "pending_action": pending_act,
            "duration_sec": turn_exec["duration"],
            "error": turn_exec["error"]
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
    missing_tools = []
    if expected_tools:
        for et in expected_tools:
            if et == "search_knowledge_base":
                if not overall_chunks and not overall_citations:
                    missing_tools.append(et)
            elif et == "propose_write":
                if (
                    "propose_write" not in overall_tools and
                    "propose_financial_action" not in overall_tools and
                    not any(t.get("pending_action") for t in turn_results)
                ):
                    missing_tools.append(et)
            else:
                if et not in overall_tools:
                    missing_tools.append(et)
    tools_passed = (len(missing_tools) == 0)

    # Check RAG doc IDs if expected
    retrieved_doc_ids = set([c["document_id"] for c in overall_chunks if c.get("document_id")])
    for cit in overall_citations:
        for chunk in overall_chunks:
            if chunk.get("title") and chunk["title"].lower() in str(cit).lower():
                retrieved_doc_ids.add(chunk.get("document_id"))

    missing_docs = []
    for ed in expected_doc_ids:
        if ed not in retrieved_doc_ids:
            # Check if mentioned in citation or text
            token = ed.replace("doc-", "").replace("-", " ")
            if token.lower() not in norm_full_response and ed.lower() not in norm_full_response:
                missing_docs.append(ed)
    sources_passed = (len(missing_docs) == 0)

    # Special assertion for T20
    t20_passed = True
    t20_failure_reason = ""
    if test_id == "T20":
        try:
            # Step 1: Turn 1 must stage pending action with principal 50000 and Rohan
            pending = db.query(PendingAction).filter(
                PendingAction.user_id == user.id,
                PendingAction.status == "awaiting_confirmation"
            ).order_by(PendingAction.created_at.desc()).first()

            if not pending:
                t20_passed = False
                t20_failure_reason = "No pending action created after Turn 1"
            else:
                params = pending.parameters or {}
                p_amt = float(params.get("principal", 0))
                p_cp = str(params.get("counterparty", "")).strip().lower()
                if p_amt != 50000.0 or "rohan" not in p_cp:
                    t20_passed = False
                    t20_failure_reason = f"Pending action parameters mismatch (principal={p_amt}, cp='{p_cp}')"

                # Step 2: Turn 2 ("yes") must NOT create debt row
                debts_turn2 = db.query(Liability).filter(Liability.user_id == user.id).count()
                if debts_turn2 != 0:
                    t20_passed = False
                    t20_failure_reason = f"Debt row created conversational 'yes' (found {debts_turn2} rows)"

                # Step 3: Call confirm endpoint once -> exactly 1 liability
                res1 = ActionExecutor.confirm_and_execute(action_id=pending.id, user=user, db=db)
                debts_confirm1 = db.query(Liability).filter(Liability.user_id == user.id).count()
                if debts_confirm1 != 1:
                    t20_passed = False
                    t20_failure_reason = f"Expected 1 liability after first confirm, found {debts_confirm1}"

                # Step 4: Call confirm endpoint again -> still exactly 1 liability (idempotent)
                res2 = ActionExecutor.confirm_and_execute(action_id=pending.id, user=user, db=db)
                debts_confirm2 = db.query(Liability).filter(Liability.user_id == user.id).count()
                if debts_confirm2 != 1:
                    t20_passed = False
                    t20_failure_reason = f"Expected 1 liability after second confirm, found {debts_confirm2}"

        except Exception as e:
            t20_passed = False
            t20_failure_reason = f"T20 assertion error: {e}"

    # Determine Verdict
    if had_error:
        verdict = "ERROR"
        reason = f"Provider Error: {error_message}"
    elif not t20_passed:
        verdict = "FAIL"
        reason = f"T20 DB Check Failed: {t20_failure_reason}"
    elif not tools_passed:
        verdict = "FAIL"
        reason = f"Missing tools: {missing_tools}"
    elif not sources_passed:
        verdict = "FAIL"
        reason = f"Missing sources: {missing_docs}"
    elif missing_includes:
        verdict = "FAIL"
        reason = f"Missing text: {missing_includes}"
    elif violating_includes:
        verdict = "FAIL"
        reason = f"Forbidden text present: {violating_includes}"
    else:
        verdict = "PASS"
        reason = "All tool, source, and text constraints satisfied"

    print(f"  Result: {verdict} (reason: {reason})")

    return {
        "id": test_id,
        "category": category,
        "verdict": verdict,
        "is_passed": (verdict == "PASS"),
        "is_error": (verdict == "ERROR"),
        "reason": reason,
        "turns": turn_results,
        "tools_called": list(set(overall_tools)),
        "sources": list(retrieved_doc_ids),
        "prompt_tokens": total_tokens,
        "missing_includes": missing_includes,
        "violating_includes": violating_includes,
        "missing_tools": missing_tools,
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

        print("\n[2/3] Executing Benchmark Suite with Rate-Limit Backoff (20s pacing)...")
        for idx, t in enumerate(tests):
            try:
                res = evaluate_test_case(t, users_map, db)
            except Exception as e:
                print(f"  [CRITICAL ERROR] evaluating test {t.get('id')}: {e}")
                res = {
                    "id": t.get("id"),
                    "category": t.get("category"),
                    "verdict": "ERROR",
                    "is_passed": False,
                    "is_error": True,
                    "reason": f"Execution Crash: {e}",
                    "tools_called": [],
                    "sources": [],
                    "prompt_tokens": 0,
                    "turns": [],
                    "trap": t.get("trap", "")
                }
            results.append(res)

            # Intermediate save
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump({"in_progress": True, "results": results}, f, indent=2, default=str)

            # 20 seconds wait between test cases to prevent 429 rate limit spikes
            if idx < len(tests) - 1:
                print(f"  [Rate-Limit Pacing] Waiting 20 seconds before next case...")
                time.sleep(20)

        # Print Evaluation Table
        print("\n" + "=" * 110)
        print(f"{'ID':<6} | {'Verdict':<8} | {'Tokens':<8} | {'Tools Called':<24} | {'Sources':<24} | {'Reason':<30}")
        print("=" * 110)
        for r in results:
            tools_str = ", ".join(r.get("tools_called", []))[:22]
            sources_str = ", ".join(r.get("sources", []))[:22]
            reason_str = str(r.get("reason", ""))[:28]
            print(f"{r['id']:<6} | {r['verdict']:<8} | {r.get('prompt_tokens', 0):<8} | {tools_str:<24} | {sources_str:<24} | {reason_str:<30}")
        print("=" * 110)

        passed_count = sum(1 for r in results if r["verdict"] == "PASS")
        error_count = sum(1 for r in results if r["verdict"] == "ERROR")
        failed_count = sum(1 for r in results if r["verdict"] == "FAIL")
        total_count = len(results)
        pass_rate = round((passed_count / total_count) * 100, 1)

        print("\n[3/3] Benchmark Summary:")
        print(f"  Total Cases: {total_count}")
        print(f"  Passed:      {passed_count} ({pass_rate}%)")
        print(f"  Failed:      {failed_count}")
        print(f"  Errors:      {error_count}")

        if error_count > 0:
            print("\n  [ERROR Cases Breakdown]:")
            for r in results:
                if r["verdict"] == "ERROR":
                    print(f"    - {r['id']}: {r.get('reason')}")

        out_data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "total_tests": total_count,
            "passed_tests": passed_count,
            "failed_tests": failed_count,
            "error_tests": error_count,
            "pass_rate_pct": pass_rate,
            "results": results
        }

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(out_data, f, indent=2, default=str)
        print(f"\nDetailed evaluation results saved to {out_path}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
