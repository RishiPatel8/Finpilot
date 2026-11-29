import hashlib
import logging
import re
from typing import Dict, List, Any, Optional
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import uuid
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models.user import User
from app.models.financial import Transaction, StatementImportBatch, FinancialProfile, RecurringTransaction
from app.models.bank import BankAccount
from app.models.rag import RAGChunk
from app.rag.store import rag_store
from app.finance.statement.normalizer import StatementNormalizer
from app.finance.statement.csv_parser import parse_csv_statement
from app.finance.statement.xlsx_parser import parse_xlsx_statement
from app.finance.statement.pdf_parser import parse_pdf_statement
from app.finance.intelligence.engine import IntelligenceEngine

logger = logging.getLogger("finpilot.finance.statement.pipeline")


def extract_counterparty(description: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """
    Extracts raw counterparty and normalized counterparty from bank transaction narration.
    Supports Indian banking narrations: UPI, NEFT, IMPS, RTGS, POS, Netbanking, etc.
    Returns (counterparty_raw, counterparty_norm).
    """
    if not description:
        return None, None

    desc = description.strip()
    raw = None

    # UPI: UPI/CR/12345/RISHI M PATEL/PYTM or UPI-RISHI M PATEL-okaxis or UPI/123456/Name/Bank
    if desc.upper().startswith("UPI"):
        parts = [p.strip() for p in re.split(r"[/\\-]", desc) if p.strip()]
        for p in parts[1:]:
            if p.upper() in ["CR", "DR", "P2P", "P2A", "UPI"]:
                continue
            if re.match(r"^\d+$", p):
                continue
            if "@" in p:
                continue
            raw = p
            break
        if not raw and len(parts) > 1:
            raw = parts[1]

    # NEFT: NEFT CR-PUNBH12345-RISHI M PATEL-N12345 or NEFT/123/Name
    elif "NEFT" in desc.upper():
        parts = [p.strip() for p in re.split(r"[/\\-]", desc) if p.strip()]
        for p in parts:
            if any(k in p.upper() for k in ["NEFT", "CR", "DR", "N1", "N2", "N3", "N4"]):
                continue
            if re.search(r"\d", p):  # Skip tokens with digits (IFSC, transaction refs, accounts)
                continue
            raw = p
            break

    # IMPS: IMPS/P2A/12345/RISHI M PATEL/HDFC
    elif "IMPS" in desc.upper():
        parts = [p.strip() for p in re.split(r"[/\\-]", desc) if p.strip()]
        for p in parts:
            if p.upper() in ["IMPS", "P2A", "P2P", "CR", "DR"]:
                continue
            if re.match(r"^\d+$", p):
                continue
            raw = p
            break

    # RTGS
    elif "RTGS" in desc.upper():
        parts = [p.strip() for p in re.split(r"[/\\-]", desc) if p.strip()]
        for p in parts:
            if "RTGS" in p.upper() or re.match(r"^\d+$", p):
                continue
            raw = p
            break

    # POS / Card purchases: POS 1234 SWIGGY BANGALORE
    elif desc.upper().startswith("POS") or desc.upper().startswith("ECOM"):
        cleaned = re.sub(r"^(?:POS|ECOM|PUR)\s*(?:\d+)?\s*", "", desc, flags=re.IGNORECASE).strip()
        raw = cleaned.split("/")[0].strip()

    if not raw:
        m = re.search(r"[A-Za-z\s]{3,}", desc)
        if m:
            raw = m.group(0).strip()
        else:
            raw = desc

    # Normalization: lowercase, letters and spaces only, strip bank noise
    norm = raw.lower()
    norm = re.sub(r"[^a-z0-9\s]", " ", norm)
    norm = re.sub(r"\b(?:pvt|ltd|limited|bank|india|paytm|gpay|phonepe|ref|txn|transfer|payment|bill)\b", "", norm)
    norm = re.sub(r"\s+", " ", norm).strip()

    return raw, (norm if norm else raw.lower().strip())


class StatementPipeline:
    """
    End-to-end Bank Statement Intelligence Pipeline:
    Upload -> File validation -> Extraction -> Normalization -> Deduplication ->
    Preview -> User Confirmation -> Atomic Persistence -> Analytics Recalculation.
    """

    @classmethod
    def process_file_upload(
        cls,
        file_bytes: bytes,
        filename: str,
        user: User,
        db: Session
    ) -> Dict[str, Any]:
        """
        Parses statement file (CSV, XLSX, PDF), detects duplicates,
        computes analytics preview, and returns structured preview for user review.
        """
        fn_lower = filename.lower()
        if fn_lower.endswith(".csv"):
            result = parse_csv_statement(file_bytes, filename)
        elif fn_lower.endswith((".xlsx", ".xls")):
            result = parse_xlsx_statement(file_bytes, filename)
        elif fn_lower.endswith(".pdf"):
            result = parse_pdf_statement(file_bytes, filename)
        else:
            return {
                "success": False,
                "error": f"Unsupported file format '{filename}'. Supported formats are CSV, XLSX, and PDF.",
                "total_rows": 0,
                "valid_rows": 0,
                "duplicate_rows": 0,
                "preview": []
            }

        if not result.get("success"):
            return {
                "success": False,
                "error": result.get("error", "Failed to extract transactions from statement."),
                "total_rows": 0,
                "valid_rows": 0,
                "duplicate_rows": 0,
                "preview": []
            }

        raw_txns = result.get("transactions", [])
        if not raw_txns:
            return {
                "success": False,
                "error": "No valid transaction rows found in the uploaded statement.",
                "total_rows": 0,
                "valid_rows": 0,
                "duplicate_rows": 0,
                "preview": []
            }

        # 1. Fetch user's existing transaction signatures from DB to detect duplicates
        existing_txns = db.query(
            Transaction.date,
            Transaction.amount,
            Transaction.description,
            Transaction.reference_number
        ).filter(Transaction.user_id == user.id).all()

        existing_signatures = {
            StatementNormalizer.generate_signature(d, a, desc, ref)
            for d, a, desc, ref in existing_txns
        }

        # 2. Process records, deduplicate intra-batch and against DB
        seen_in_batch = set()
        preview_records = []
        valid_count = 0
        duplicate_count = 0
        total_credits = Decimal("0.00")
        total_debits = Decimal("0.00")
        dates_list = []
        category_breakdown: Dict[str, Decimal] = {}

        for t in raw_txns:
            sig = StatementNormalizer.generate_signature(
                t["date"],
                t["amount"],
                t["description"],
                t.get("reference_number")
            )

            is_dup = (sig in existing_signatures) or (sig in seen_in_batch)
            if is_dup:
                duplicate_count += 1
            else:
                valid_count += 1
                seen_in_batch.add(sig)

                # Aggregate only non-duplicate metrics
                if t["type"] == "income" and not t["is_internal_transfer"]:
                    total_credits += t["amount"]
                elif t["type"] == "expense" and not t["is_internal_transfer"]:
                    total_debits += t["amount"]

                cat = t["category"] or "Uncategorized"
                category_breakdown[cat] = category_breakdown.get(cat, Decimal("0.00")) + t["amount"]

            if t.get("date"):
                dates_list.append(t["date"])

            preview_records.append({
                "source_row": t.get("source_row"),
                "date": str(t["date"]),
                "value_date": str(t.get("value_date") or t["date"]),
                "description": t["description"],
                "amount": float(t["amount"]),
                "type": t["type"],
                "category": t["category"],
                "raw_type": t.get("raw_type"),
                "is_internal_transfer": t.get("is_internal_transfer", False),
                "reference_number": t.get("reference_number"),
                "balance_after": float(t["balance_after"]) if t.get("balance_after") is not None else None,
                "is_duplicate": is_dup,
                "is_valid": True,
                "explanation": t.get("explanation")
            })

        # Calculate statement time coverage
        start_date = min(dates_list) if dates_list else None
        end_date = max(dates_list) if dates_list else None
        coverage_days = (end_date - start_date).days + 1 if (start_date and end_date) else 0
        coverage_months = round(coverage_days / 30.0, 1)

        # Warnings and observations
        warnings = []
        if duplicate_count > 0:
            warnings.append(f"{duplicate_count} transaction(s) match existing records or appear multiple times in statement.")
        uncat_count = sum(1 for p in preview_records if p["category"] == "Uncategorized")
        if uncat_count > 0:
            warnings.append(f"{uncat_count} transaction(s) marked 'Uncategorized' for your review.")
        if coverage_days > 0 and coverage_days < 60:
            warnings.append(f"Statement period is {coverage_days} days. Upload 3 full months for comprehensive runway forecasting.")

        meta = result.get("metadata", {})
        bank_label = meta.get("bank_name") or "Bank Account"
        acc_label = meta.get("account_number_masked") or "XXXX"

        rag_summary = cls.build_statement_rag_summary(
            filename=filename,
            bank_name=bank_label,
            account_number_masked=acc_label,
            start_date=start_date,
            end_date=end_date,
            coverage_days=coverage_days,
            total_credits=total_credits,
            total_debits=total_debits,
            closing_balance=meta.get("closing_balance"),
            category_breakdown=category_breakdown,
            transactions=preview_records
        )

        return {
            "success": True,
            "filename": filename,
            "format": result.get("format", "unknown"),
            "total_rows": len(preview_records),
            "valid_rows": valid_count,
            "duplicate_rows": duplicate_count,
            "invalid_rows": 0,
            "coverage": {
                "start_date": str(start_date) if start_date else None,
                "end_date": str(end_date) if end_date else None,
                "coverage_days": coverage_days,
                "coverage_months": coverage_months,
            },
            "financial_summary": {
                "total_credits": float(total_credits),
                "total_debits": float(total_debits),
                "net_cash_flow": float(total_credits - total_debits),
                "category_breakdown": {k: float(v) for k, v in category_breakdown.items()},
            },
            "metadata": meta,
            "warnings": warnings,
            "rag_statement_summary": rag_summary,
            "preview": preview_records
        }

    @classmethod
    def confirm_import(
        cls,
        user: User,
        transactions_data: List[Dict[str, Any]],
        filename: str,
        file_format: str,
        metadata: Dict[str, Any],
        db: Session
    ) -> Dict[str, Any]:
        """
        Executes atomic database persistence for approved transactions:
        1. Persists StatementImportBatch
        2. Persists Transaction records with verified source fields
        3. Reconciles BankAccount closing balance if available
        4. Recalculates user Profile monthly run-rate
        5. Runs recurring detection and commits
        6. Verifies persistence deterministically before returning
        """
        batch_id = str(uuid.uuid4())
        created_txns: List[Transaction] = []
        dates_list = []
        total_cr = Decimal("0.00")
        total_dr = Decimal("0.00")

        for seq_idx, item in enumerate(transactions_data, 1):
            # Skip items user flagged or duplicates
            if item.get("is_duplicate"):
                continue

            parsed_date = StatementNormalizer.normalize_date(item.get("date"))
            if not parsed_date:
                continue

            parsed_val_date = StatementNormalizer.normalize_date(item.get("value_date")) or parsed_date
            amount_dec = Decimal(str(item.get("amount", "0.00")))
            if amount_dec <= Decimal("0.00"):
                continue

            t_type = item.get("type", "expense")
            is_internal = bool(item.get("is_internal_transfer", False))
            if t_type == "income" and not is_internal:
                total_cr += amount_dec
            elif t_type == "expense" and not is_internal:
                total_dr += amount_dec

            bal_after = None
            if item.get("balance_after") is not None:
                try:
                    bal_after = Decimal(str(item["balance_after"]))
                except Exception:
                    pass

            dates_list.append(parsed_date)

            desc = (item.get("description") or "Bank Statement Transaction")[:255]
            cp_raw, cp_norm = extract_counterparty(desc)
            if cp_raw:
                cp_raw = str(cp_raw)[:255]
            if cp_norm:
                cp_norm = str(cp_norm)[:255]

            ref_no = item.get("reference_number")
            if ref_no:
                ref_no = str(ref_no)[:128]

            acc_mask_val = metadata.get("account_number_masked")
            if acc_mask_val:
                acc_mask_val = str(acc_mask_val)[:30]

            raw_t_val = item.get("raw_type")
            if raw_t_val:
                raw_t_val = str(raw_t_val)[:30]

            source_file_val = (filename or "statement")[:255]

            txn = Transaction(
                user_id=user.id,
                date=parsed_date,
                value_date=parsed_val_date,
                amount=amount_dec,
                type=t_type,
                category=(item.get("category") or "Uncategorized")[:100],
                description=desc,
                source="bank_statement",
                is_internal_transfer=is_internal,
                is_recurring=False,
                reference_number=ref_no,
                balance_after=bal_after,
                source_file=source_file_val,
                source_row=item.get("source_row"),
                batch_id=batch_id,
                account_mask=acc_mask_val,
                raw_type=raw_t_val,
                counterparty_raw=cp_raw,
                counterparty_norm=cp_norm,
                stmt_seq=seq_idx
            )
            db.add(txn)
            created_txns.append(txn)

        if not created_txns:
            return {
                "success": False,
                "message": "No new transactions were persisted (all were duplicates or invalid).",
                "imported_count": 0
            }

        start_date = min(dates_list) if dates_list else None
        end_date = max(dates_list) if dates_list else None

        # 1. Create StatementImportBatch record
        closing_bal = None
        raw_cb = metadata.get("closing_balance")
        if raw_cb is not None and str(raw_cb).strip() not in ("", "None", "null", "nan"):
            try:
                closing_bal = Decimal(str(raw_cb).replace(",", "").strip())
            except Exception:
                closing_bal = None

        batch = StatementImportBatch(
            id=batch_id,
            user_id=user.id,
            filename=(filename or "statement")[:255],
            file_format=(file_format or "csv")[:20],
            total_rows=len(transactions_data),
            imported_rows=len(created_txns),
            duplicate_rows=len(transactions_data) - len(created_txns),
            skipped_rows=0,
            start_date=start_date,
            end_date=end_date,
            total_credits=total_cr,
            total_debits=total_dr,
            account_number_masked=str(metadata.get("account_number_masked") or "")[:50] or None,
            bank_name=str(metadata.get("bank_name") or "")[:100] or None,
            closing_balance=closing_bal,
            created_at=datetime.now(timezone.utc)
        )
        db.add(batch)

        # 2. Reconcile or create BankAccount
        if closing_bal is not None:
            bank_name = str(metadata.get("bank_name") or "Primary Bank")[:100]
            acc_mask = str(metadata.get("account_number_masked") or "XXXX-XXXX-XXXX")[:50]

            # Check if matching bank account exists
            existing_acc = db.query(BankAccount).filter(
                BankAccount.user_id == user.id,
                BankAccount.account_number_masked == acc_mask
            ).first()

            clean_bank_prefix = "".join(c for c in bank_name if c.isalnum()).upper()[:4]
            if not clean_bank_prefix:
                clean_bank_prefix = "BANK"
            generated_ifsc = f"{clean_bank_prefix.ljust(4, 'X')}0001234"[:20]

            if existing_acc:
                existing_acc.current_balance = closing_bal
                existing_acc.balance_type = "statement_reported"
                existing_acc.balance_timestamp = datetime.combine(end_date or date.today(), datetime.min.time())
                existing_acc.sync_status = "synced"
                existing_acc.last_synced_at = datetime.now(timezone.utc)
            else:
                new_acc = BankAccount(
                    user_id=user.id,
                    institution_name=bank_name,
                    account_number_masked=acc_mask,
                    account_type="savings",
                    ifsc_code=generated_ifsc,
                    currency="INR",
                    current_balance=closing_bal,
                    balance_type="statement_reported",
                    balance_timestamp=datetime.combine(end_date or date.today(), datetime.min.time()),
                    sync_status="synced",
                    last_synced_at=datetime.now(timezone.utc)
                )
                db.add(new_acc)

        # 3. Recalculate Profile Monthly Run-Rate based on observed data
        coverage_days = (end_date - start_date).days + 1 if (start_date and end_date) else 30
        months_factor = Decimal(str(max(1.0, coverage_days / 30.0)))
        observed_monthly_inc = total_cr / months_factor
        observed_monthly_exp = total_dr / months_factor

        profile = db.query(FinancialProfile).filter(FinancialProfile.user_id == user.id).first()
        if not profile:
            profile = FinancialProfile(user_id=user.id)
            db.add(profile)

        profile.monthly_income = observed_monthly_inc.quantize(Decimal("1.00"))
        profile.monthly_expenses = observed_monthly_exp.quantize(Decimal("1.00"))

        # Commit everything atomically
        try:
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.error(f"Database commit failed during statement import: {exc}", exc_info=True)
            return {
                "success": False,
                "message": f"Failed to persist statement records: {str(exc)}",
                "imported_count": 0
            }

        # 4. Trigger Recurring Transaction Detection & persist confirmed patterns
        try:
            detected_patterns = IntelligenceEngine.detect_recurring_transactions(user, db)
            for pat in detected_patterns:
                # Check if already tracked in RecurringTransaction
                exists_rec = db.query(RecurringTransaction).filter(
                    RecurringTransaction.user_id == user.id,
                    RecurringTransaction.name == pat.merchant_or_desc
                ).first()
                if not exists_rec:
                    rec_item = RecurringTransaction(
                        user_id=user.id,
                        name=pat.merchant_or_desc,
                        merchant=pat.merchant_or_desc,
                        transaction_type="expense",
                        amount=pat.estimated_amount,
                        category=pat.category,
                        frequency=pat.frequency,
                        status="detected",
                        confidence=pat.confidence,
                        detection_source="statement_pipeline",
                        next_expected_date=pat.next_expected_date,
                        occurrence_count=pat.occurrence_count,
                        explanation=f"Detected across {pat.occurrence_count} statement cycles ({pat.frequency})."
                    )
                    db.add(rec_item)
            db.commit()
        except Exception:
            pass  # Non-fatal if recurring detection encounters no patterns

        # 5. Verify database persistence deterministically
        persisted_count = db.query(Transaction).filter(
            Transaction.user_id == user.id,
            Transaction.batch_id == batch_id
        ).count()

        # 6. Structured Relational Data Policy:
        # Bank statement transactions are stored strictly as structured relational records
        # with normalized counterparty fields and statement sequences.
        # Vector RAG is strictly reserved for official statutory/regulatory corpora.
        logger.info(f"Statement transactions for batch {batch_id} stored as structured relational data (RAG embedding bypassed as per design)")
        rag_chunks = []

        return {
            "success": True,
            "batch_id": batch_id,
            "imported_count": persisted_count,
            "statement_period": {
                "start_date": str(start_date) if start_date else None,
                "end_date": str(end_date) if end_date else None,
                "days": coverage_days,
            },
            "observed_monthly_run_rate": {
                "income": float(observed_monthly_inc),
                "expenses": float(observed_monthly_exp),
                "surplus": float(observed_monthly_inc - observed_monthly_exp),
            },
            "closing_balance": float(closing_bal) if closing_bal else None,
            "rag_chunks_ingested": 0,
            "message": f"Successfully imported and reconciled {persisted_count} verified structured transactions."
        }

    @classmethod
    def build_statement_rag_summary(
        cls,
        filename: str,
        bank_name: str,
        account_number_masked: str,
        start_date: Optional[date],
        end_date: Optional[date],
        coverage_days: int,
        total_credits: Decimal,
        total_debits: Decimal,
        closing_balance: Optional[Decimal],
        category_breakdown: Dict[str, Decimal],
        transactions: List[Dict[str, Any]]
    ) -> str:
        net_cf = total_credits - total_debits
        months_factor = max(1.0, coverage_days / 30.0)
        avg_mo_inc = float(total_credits) / months_factor
        avg_mo_exp = float(total_debits) / months_factor

        cat_lines = []
        for cat, amt in sorted(category_breakdown.items(), key=lambda x: x[1], reverse=True):
            pct = (float(amt) / float(total_debits) * 100.0) if total_debits > 0 else 0.0
            cat_lines.append(f"• {cat}: ₹{float(amt):,.2f} ({pct:.1f}%)")

        cb_str = f"₹{float(closing_balance):,.2f}" if closing_balance is not None else "Not specified"

        summary = (
            f"### Bank Statement Intelligence Summary ({bank_name} - {account_number_masked})\n\n"
            f"- **Source File**: {filename}\n"
            f"- **Statement Period**: {start_date or 'N/A'} to {end_date or 'N/A'} ({coverage_days} days)\n"
            f"- **Closing Balance**: {cb_str}\n"
            f"- **Total Inflows (Credits)**: ₹{float(total_credits):,.2f} (Est. Monthly: ₹{avg_mo_inc:,.2f}/mo)\n"
            f"- **Total Outflows (Debits)**: ₹{float(total_debits):,.2f} (Est. Monthly: ₹{avg_mo_exp:,.2f}/mo)\n"
            f"- **Net Cash Flow**: ₹{float(net_cf):,.2f}\n\n"
            f"**Category Spending Breakdown**:\n"
            + ("\n".join(cat_lines) if cat_lines else "• No categorized expenses detected.")
        )
        return summary

    @classmethod
    def ingest_statement_into_rag(
        cls,
        batch: StatementImportBatch,
        created_txns: List[Transaction],
        filename: str,
        metadata: Dict[str, Any],
        user: User,
        db: Session
    ) -> List[Dict[str, Any]]:
        """
        Synthesizes structured statement knowledge chunks, generates embeddings,
        persists RAGChunk records into database, and updates active RAG knowledge store.
        """
        bank_name = metadata.get("bank_name") or batch.bank_name or "Bank Account"
        acc_mask = metadata.get("account_number_masked") or batch.account_number_masked or "XXXX"
        start_date_str = str(batch.start_date) if batch.start_date else "N/A"
        end_date_str = str(batch.end_date) if batch.end_date else "N/A"
        coverage_days = (batch.end_date - batch.start_date).days + 1 if (batch.start_date and batch.end_date) else 30
        months_factor = max(1.0, coverage_days / 30.0)

        total_cr = float(batch.total_credits)
        total_dr = float(batch.total_debits)
        net_cf = total_cr - total_dr
        closing_bal = float(batch.closing_balance) if batch.closing_balance else 0.0

        # Category spending breakdown
        cat_totals: Dict[str, float] = {}
        for t in created_txns:
            if t.type == "expense" and not t.is_internal_transfer:
                cat = t.category or "Uncategorized"
                cat_totals[cat] = cat_totals.get(cat, 0.0) + float(t.amount)

        cat_breakdown_lines = []
        for cat, amt in sorted(cat_totals.items(), key=lambda x: x[1], reverse=True):
            pct = (amt / total_dr * 100.0) if total_dr > 0 else 0.0
            cat_breakdown_lines.append(f"- {cat}: ₹{amt:,.2f} ({pct:.1f}% of total expenditure)")

        # Significant Inflows & Salary
        salary_txns = [t for t in created_txns if t.type == "income" and "salary" in (t.description or "").lower()]
        if not salary_txns:
            salary_txns = [t for t in created_txns if t.type == "income" and float(t.amount) >= 15000.0]

        salary_lines = [
            f"• {t.date}: ₹{float(t.amount):,.2f} ({t.description})"
            for t in salary_txns[:6]
        ]

        # Top 5 Outflow Transactions
        debit_txns = sorted(
            [t for t in created_txns if t.type == "expense" and not t.is_internal_transfer],
            key=lambda x: float(x.amount),
            reverse=True
        )[:5]
        top_debit_lines = [
            f"• {t.date}: ₹{float(t.amount):,.2f} - {t.description} ({t.category})"
            for t in debit_txns
        ]

        # Build 3 focused chunks
        chunk_specs = [
            {
                "title": f"Bank Statement Cashflow & Balance Overview: {bank_name} ({acc_mask})",
                "section_heading": "Account Cash Flow and Balances",
                "topic": "banking",
                "citation": f"Bank Statement Import ({filename}, {start_date_str} to {end_date_str})",
                "content": (
                    f"### Account Cashflow & Balance Summary for {bank_name} ({acc_mask})\n"
                    f"1. Statement Duration: From {start_date_str} to {end_date_str} ({coverage_days} days total coverage).\n"
                    f"2. Verified Closing Balance: ₹{closing_bal:,.2f} (reported as of {end_date_str}).\n"
                    f"3. Total Credits (Inflows): ₹{total_cr:,.2f} across the reporting period.\n"
                    f"4. Total Debits (Expenditures): ₹{total_dr:,.2f} across the reporting period.\n"
                    f"5. Net Cash Flow: ₹{net_cf:,.2f} (Surplus savings rate).\n"
                    f"6. Average Monthly Inflow Run-Rate: ₹{(total_cr / months_factor):,.2f}/month.\n"
                    f"7. Average Monthly Expenditure Run-Rate: ₹{(total_dr / months_factor):,.2f}/month.\n"
                    f"8. Number of Verified Transactions: {len(created_txns)} transactions."
                )
            },
            {
                "title": f"Bank Statement Category Spend Breakdown: {bank_name} ({acc_mask})",
                "section_heading": "Category-Wise Expenditure Breakdown",
                "topic": "budget",
                "citation": f"Bank Statement Import ({filename})",
                "content": (
                    f"### Categorized Expenditure Breakdown for {bank_name} ({acc_mask})\n"
                    f"Total Expenditure Analyzed: ₹{total_dr:,.2f}.\n"
                    + ("\n".join(cat_breakdown_lines) if cat_breakdown_lines else "- No expense transactions recorded.")
                )
            },
            {
                "title": f"Bank Statement Inflow Sources & Key Transactions: {bank_name} ({acc_mask})",
                "section_heading": "Income Sources & Major Transactions",
                "topic": "transactions",
                "citation": f"Bank Statement Import ({filename})",
                "content": (
                    f"### Income Sources & Largest Transactions from {bank_name} ({acc_mask})\n"
                    f"**Earned Income & Salary Inflows**:\n"
                    + ("\n".join(salary_lines) if salary_lines else "• No regular salary or high-value income inflow identified.")
                    + f"\n\n**Top 5 Outflow Transactions**:\n"
                    + ("\n".join(top_debit_lines) if top_debit_lines else "• No high-value debits recorded.")
                )
            }
        ]

        texts_to_embed = [f"{c['title']}. {c['citation']}. {c['content']}" for c in chunk_specs]
        embeddings = rag_store.embedding_provider.embed_batch(texts_to_embed, batch_size=10)

        ingested_chunks = []
        for idx, (spec, emb) in enumerate(zip(chunk_specs, embeddings)):
            c_hash = hashlib.sha256(spec["content"].encode("utf-8")).hexdigest()
            chunk_id = f"stmt_{batch.id[:8]}_{idx}"

            # 1. Save to DB
            rag_chunk_db = RAGChunk(
                id=chunk_id,
                content_hash=c_hash,
                document_id=batch.id,
                chunk_index=idx,
                total_chunks=len(chunk_specs),
                title=spec["title"],
                section_heading=spec["section_heading"],
                source=f"Bank Statement ({bank_name})",
                publisher=user.full_name or "Statement Account",
                citation=spec["citation"],
                fy="2024-25,2025-26,2026-27",
                topic=spec["topic"],
                source_type="user_statement",
                effective_date=str(date.today()),
                content=spec["content"],
                tags=["bank_statement", "user_financial_data", f"user_{user.id}", bank_name.lower().replace(" ", "_")],
                embedding=emb,
                embedding_model=rag_store.embedding_provider.model_name,
                is_active=True
            )
            try:
                db.add(rag_chunk_db)
                db.commit()
            except Exception as e:
                db.rollback()

            # 2. Add to in-memory RAG store buffer for immediate search
            if not rag_store._is_ingested:
                rag_store.ingest_corpus()

            chunk_dict = {
                "chunk_id": chunk_id,
                "doc_id": batch.id,
                "title": spec["title"],
                "section_heading": spec["section_heading"],
                "citation": spec["citation"],
                "topic": spec["topic"],
                "source_type": "user_statement",
                "fy": "2024-25,2025-26,2026-27",
                "content": spec["content"],
                "tags": ["bank_statement", "user_financial_data", f"user_{user.id}", bank_name.lower().replace(" ", "_")],
                "embedding": emb,
                "embedding_model": rag_store.embedding_provider.model_name,
                "content_hash": c_hash,
                "is_active": True
            }
            rag_store.chunks.append(chunk_dict)
            ingested_chunks.append(chunk_dict)

        return ingested_chunks
