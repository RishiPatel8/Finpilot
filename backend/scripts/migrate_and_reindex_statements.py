import sys
from pathlib import Path
import sqlite3
import hashlib
from datetime import date
from decimal import Decimal

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from app.db.session import SessionLocal
from app.models.financial import StatementImportBatch, Transaction
from app.models.user import User
from app.models.rag import RAGChunk
from app.rag.store import rag_store

# 1. Migrate SQLite columns
conn = sqlite3.connect(backend_dir / 'finpilot.db')
c = conn.cursor()
c.execute("PRAGMA table_info(rag_chunks)")
existing_cols = {row[1] for row in c.fetchall()}

cols_to_add = [
    ("source_type", "VARCHAR(32) DEFAULT 'statute'"),
    ("review_by", "VARCHAR(32)"),
    ("valid_from", "VARCHAR(32)"),
    ("verification", "VARCHAR(64)")
]

for col_name, col_type in cols_to_add:
    if col_name not in existing_cols:
        c.execute(f"ALTER TABLE rag_chunks ADD COLUMN {col_name} {col_type}")
        print(f"Added column {col_name} to rag_chunks in finpilot.db")

conn.commit()
conn.close()
print("Database schema migration verified.")

# 2. Re-index all existing StatementImportBatch records
db = SessionLocal()
batches = db.query(StatementImportBatch).all()
print(f"\nFound {len(batches)} statement batches to index into RAG.")

if not rag_store._is_ingested:
    rag_store.ingest_corpus()

total_statement_chunks_created = 0

for batch in batches:
    txns = db.query(Transaction).filter(Transaction.batch_id == batch.id).all()
    if not txns:
        print(f"Skipping empty batch {batch.id[:8]} ({batch.filename})")
        continue

    user = db.query(User).filter(User.id == batch.user_id).first()
    user_name = user.full_name if user else "User"

    bank_name = batch.bank_name or "Bank Account"
    acc_mask = batch.account_number_masked or "XXXX"
    start_date_str = str(batch.start_date) if batch.start_date else "N/A"
    end_date_str = str(batch.end_date) if batch.end_date else "N/A"
    coverage_days = (batch.end_date - batch.start_date).days + 1 if (batch.start_date and batch.end_date) else 30
    months_factor = max(1.0, coverage_days / 30.0)

    total_cr = float(batch.total_credits or 0)
    total_dr = float(batch.total_debits or 0)
    net_cf = total_cr - total_dr
    closing_bal = float(batch.closing_balance) if batch.closing_balance else 0.0

    # Category totals
    cat_totals = {}
    for t in txns:
        if t.type == "expense" and not t.is_internal_transfer:
            cat = t.category or "Uncategorized"
            cat_totals[cat] = cat_totals.get(cat, 0.0) + float(t.amount)

    cat_lines = []
    for cat, amt in sorted(cat_totals.items(), key=lambda x: x[1], reverse=True):
        pct = (amt / total_dr * 100.0) if total_dr > 0 else 0.0
        cat_lines.append(f"- {cat}: ₹{amt:,.2f} ({pct:.1f}% of total outflow)")

    # Salary / Inflows
    salary_txns = [t for t in txns if t.type == "income" and "salary" in (t.description or "").lower()]
    if not salary_txns:
        salary_txns = [t for t in txns if t.type == "income" and float(t.amount) >= 15000.0]
    salary_lines = [f"• {t.date}: ₹{float(t.amount):,.2f} ({t.description})" for t in salary_txns[:8]]

    # Top expenses
    debit_txns = sorted([t for t in txns if t.type == "expense" and not t.is_internal_transfer], key=lambda x: float(x.amount), reverse=True)[:8]
    top_debit_lines = [f"• {t.date}: ₹{float(t.amount):,.2f} - {t.description} [{t.category}]" for t in debit_txns]

    chunk_specs = [
        {
            "title": f"Bank Statement Cashflow & Balance Overview: {bank_name} ({acc_mask})",
            "section_heading": "Account Cash Flow and Balances",
            "topic": "banking",
            "citation": f"Bank Statement Import ({batch.filename}, {start_date_str} to {end_date_str})",
            "content": (
                f"### Account Cashflow & Balance Summary for {bank_name} ({acc_mask})\n"
                f"1. Statement Source: {batch.filename} ({batch.file_format.upper()}).\n"
                f"2. Reporting Period: {start_date_str} to {end_date_str} (Duration: {coverage_days} days).\n"
                f"3. Verified Closing Balance: ₹{closing_bal:,.2f} (Reported as of {end_date_str}).\n"
                f"4. Total Inflows (Deposits/Credits): ₹{total_cr:,.2f} across the period.\n"
                f"5. Total Outflows (Expenditures/Debits): ₹{total_dr:,.2f} across the period.\n"
                f"6. Net Cash Flow: ₹{net_cf:,.2f} (Savings surplus across period).\n"
                f"7. Average Monthly Inflow Run-Rate: ₹{(total_cr / months_factor):,.2f}/month.\n"
                f"8. Average Monthly Expenditure Run-Rate: ₹{(total_dr / months_factor):,.2f}/month.\n"
                f"9. Total Verified Transactions: {len(txns)} transactions parsed and reconciled."
            )
        },
        {
            "title": f"Bank Statement Category Spend Breakdown: {bank_name} ({acc_mask})",
            "section_heading": "Category-Wise Expenditure Breakdown",
            "topic": "budget",
            "citation": f"Bank Statement Import ({batch.filename})",
            "content": (
                f"### Categorized Expenditure Breakdown for {bank_name} ({acc_mask})\n"
                f"Total Outflows Analyzed: ₹{total_dr:,.2f} across {coverage_days} days.\n"
                + ("\n".join(cat_lines) if cat_lines else "- No expense transactions recorded.")
            )
        },
        {
            "title": f"Bank Statement Inflow Sources & Key Transactions: {bank_name} ({acc_mask})",
            "section_heading": "Income Sources & Major Transactions",
            "topic": "transactions",
            "citation": f"Bank Statement Import ({batch.filename})",
            "content": (
                f"### Income Sources & Largest Transactions from {bank_name} ({acc_mask})\n"
                f"**Earned Income & Major Credits**:\n"
                + ("\n".join(salary_lines) if salary_lines else "• No high-value salary deposits found.")
                + f"\n\n**Largest 8 Outflow Transactions**:\n"
                + ("\n".join(top_debit_lines) if top_debit_lines else "• No debit transactions recorded.")
            )
        }
    ]

    texts_to_embed = [f"{c['title']}. {c['citation']}. {c['content']}" for c in chunk_specs]
    embeddings = rag_store.embedding_provider.embed_batch(texts_to_embed, batch_size=10)

    for idx, (spec, emb) in enumerate(zip(chunk_specs, embeddings)):
        c_hash = hashlib.sha256(spec["content"].encode("utf-8")).hexdigest()
        chunk_id = f"stmt_{batch.id[:8]}_{idx}"

        existing_chunk = db.query(RAGChunk).filter(RAGChunk.id == chunk_id).first()
        if existing_chunk:
            existing_chunk.content = spec["content"]
            existing_chunk.embedding = emb
            existing_chunk.content_hash = c_hash
            existing_chunk.is_active = True
        else:
            rag_chunk_db = RAGChunk(
                id=chunk_id,
                content_hash=c_hash,
                document_id=batch.id,
                chunk_index=idx,
                total_chunks=len(chunk_specs),
                title=spec["title"],
                section_heading=spec["section_heading"],
                source=f"Bank Statement ({bank_name})",
                publisher=user_name,
                citation=spec["citation"],
                fy="2024-25,2025-26,2026-27",
                topic=spec["topic"],
                source_type="user_statement",
                effective_date=str(date.today()),
                content=spec["content"],
                tags=["bank_statement", "user_financial_data", f"user_{batch.user_id}", bank_name.lower().replace(" ", "_")],
                embedding=emb,
                embedding_model=rag_store.embedding_provider.model_name,
                is_active=True
            )
            db.add(rag_chunk_db)

        # Update in-memory rag_store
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
            "tags": ["bank_statement", f"user_{batch.user_id}"],
            "embedding": emb,
            "embedding_model": rag_store.embedding_provider.model_name,
            "content_hash": c_hash,
            "is_active": True
        }
        rag_store.chunks.append(chunk_dict)
        total_statement_chunks_created += 1

    db.commit()
    print(f"Indexed batch {batch.id[:8]} ({bank_name}, {len(txns)} txns) -> 3 RAG chunks.")

db.close()
print(f"\nSuccessfully created and indexed {total_statement_chunks_created} statement RAG chunks!")
