from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import logging
import asyncio
from typing import Optional, Any

from app.core.config import settings
from app.db.session import engine, Base
import app.models  # ensure all models are registered
from app.api.v1.api import api_router

# Configure logging
logging.basicConfig(
    level=logging.INFO if not settings.DEBUG else logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("finpilot")

# Ensure database tables exist and update schema
try:
    # 1. On PostgreSQL / Neon serverless, enable pgvector extension prior to table creation
    if not engine.url.drivername.startswith("sqlite"):
        try:
            with engine.connect() as ext_conn:
                ext_conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector;")
                ext_conn.commit()
                logger.info("Neon/PostgreSQL 'vector' extension verified.")
        except Exception as ext_err:
            logger.warning(f"Note on 'vector' extension check: {ext_err}")

    # 2. Create tables
    Base.metadata.create_all(bind=engine)

    # 3. Check schema to ensure newly added columns are present in both SQLite and PostgreSQL
    with engine.connect() as conn:
        if engine.url.drivername.startswith("sqlite"):
            result = conn.exec_driver_sql("PRAGMA table_info(transactions);")
            existing_cols = {row[1] for row in result.fetchall()}
            cols_to_add = [
                ("value_date", "DATE"),
                ("reference_number", "VARCHAR(128)"),
                ("balance_after", "NUMERIC(14, 2)"),
                ("source_file", "VARCHAR(255)"),
                ("source_row", "INTEGER"),
                ("batch_id", "VARCHAR(36)"),
                ("account_mask", "VARCHAR(30)"),
                ("raw_type", "VARCHAR(30)"),
            ]
            for col_name, col_type in cols_to_add:
                if col_name not in existing_cols:
                    conn.exec_driver_sql(f"ALTER TABLE transactions ADD COLUMN {col_name} {col_type};")

            liab_result = conn.exec_driver_sql("PRAGMA table_info(liabilities);")
            existing_liab_cols = {row[1] for row in liab_result.fetchall()}
            liab_cols_to_add = [
                ("debt_type", "VARCHAR(32) DEFAULT 'payable'"),
                ("counterparty", "VARCHAR(255)"),
                ("interest_period", "VARCHAR(20) DEFAULT 'annual'"),
                ("status", "VARCHAR(32) DEFAULT 'active'"),
                ("loan_date", "DATE"),
                ("due_date", "DATE"),
                ("repayment_frequency", "VARCHAR(32) DEFAULT 'monthly'"),
                ("notes", "TEXT"),
            ]
            for col_name, col_type in liab_cols_to_add:
                if col_name not in existing_liab_cols:
                    conn.exec_driver_sql(f"ALTER TABLE liabilities ADD COLUMN {col_name} {col_type};")

            rag_result = conn.exec_driver_sql("PRAGMA table_info(rag_chunks);")
            existing_rag_cols = {row[1] for row in rag_result.fetchall()}
            rag_cols_to_add = [
                ("source_type", "VARCHAR(32) DEFAULT 'statute'"),
                ("review_by", "VARCHAR(32)"),
                ("valid_from", "VARCHAR(32)"),
                ("verification", "VARCHAR(64)"),
            ]
            for col_name, col_type in rag_cols_to_add:
                if col_name not in existing_rag_cols:
                    conn.exec_driver_sql(f"ALTER TABLE rag_chunks ADD COLUMN {col_name} {col_type};")

            conn.commit()
        else:
            # PostgreSQL / Neon schema sync
            pg_txn_cols = [
                ("value_date", "DATE"),
                ("reference_number", "VARCHAR(128)"),
                ("balance_after", "NUMERIC(14, 2)"),
                ("source_file", "VARCHAR(255)"),
                ("source_row", "INTEGER"),
                ("batch_id", "VARCHAR(36)"),
                ("account_mask", "VARCHAR(30)"),
                ("raw_type", "VARCHAR(30)"),
                ("counterparty_raw", "VARCHAR(255)"),
                ("counterparty_norm", "VARCHAR(255)"),
                ("stmt_seq", "INTEGER"),
            ]
            for col_name, col_type in pg_txn_cols:
                conn.exec_driver_sql(f"ALTER TABLE transactions ADD COLUMN IF NOT EXISTS {col_name} {col_type};")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_transactions_counterparty_norm ON transactions (counterparty_norm);")

            pg_liab_cols = [
                ("debt_type", "VARCHAR(32) DEFAULT 'payable'"),
                ("counterparty", "VARCHAR(255)"),
                ("interest_period", "VARCHAR(20) DEFAULT 'annual'"),
                ("status", "VARCHAR(32) DEFAULT 'active'"),
                ("loan_date", "DATE"),
                ("due_date", "DATE"),
                ("repayment_frequency", "VARCHAR(32) DEFAULT 'monthly'"),
                ("notes", "TEXT"),
            ]
            for col_name, col_type in pg_liab_cols:
                conn.exec_driver_sql(f"ALTER TABLE liabilities ADD COLUMN IF NOT EXISTS {col_name} {col_type};")

            pg_rag_cols = [
                ("source_type", "VARCHAR(32) DEFAULT 'statute'"),
                ("review_by", "VARCHAR(32)"),
                ("valid_from", "VARCHAR(32)"),
                ("verification", "VARCHAR(64)"),
            ]
            for col_name, col_type in pg_rag_cols:
                conn.exec_driver_sql(f"ALTER TABLE rag_chunks ADD COLUMN IF NOT EXISTS {col_name} {col_type};")

            # 4. Create HNSW vector index and GIN full-text index on rag_chunks
            try:
                conn.exec_driver_sql("""
                    CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding_hnsw
                    ON rag_chunks
                    USING hnsw (embedding vector_cosine_ops)
                    WITH (m = 16, ef_construction = 64);
                """)
                # PostgreSQL Generated TSVector GIN Index
                try:
                    conn.exec_driver_sql("""
                        CREATE INDEX IF NOT EXISTS idx_rag_chunks_tsv_gin
                        ON rag_chunks
                        USING gin(to_tsvector('english', coalesce(title, '') || ' ' || coalesce(citation, '') || ' ' || coalesce(content, '')));
                    """)
                except Exception as gin_err:
                    logger.debug(f"GIN index check: {gin_err}")

                logger.info("Neon/PostgreSQL HNSW vector cosine and GIN full-text indexes verified on rag_chunks.")
            except Exception as idx_err:
                logger.warning(f"RAG indexes creation note: {idx_err}")

            conn.commit()
    logger.info(f"Database tables and schema initialized successfully on {engine.url.drivername} (host={engine.url.host or 'local'}, db={engine.url.database}).")
except Exception as e:
    logger.error(f"Database table initialization failed: {e}", exc_info=True)

# Startup provider logging (Never log credentials or secrets)
selected_bank_provider = getattr(settings, "BANK_PROVIDER", "sandbox").lower().strip()
logger.info(f"Account Aggregator Bank Provider initialized: {selected_bank_provider.upper()}")
if selected_bank_provider == "finvu":
    if not getattr(settings, "BANK_FINVU_CLIENT_ID", "") or not getattr(settings, "BANK_FINVU_CLIENT_SECRET", ""):
        logger.warning(
            "Finvu AA selected (BANK_PROVIDER=finvu) but BANK_FINVU_CLIENT_ID or BANK_FINVU_CLIENT_SECRET is missing. "
            "Consent requests will fail with BankProviderConfigurationError until credentials are configured in backend/.env."
        )

app = FastAPI(
    title=settings.APP_NAME,
    description="Explainable personal finance intelligence platform for Indian users.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json"
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[str(origin) for origin in settings.ALLOWED_ORIGINS],
    allow_origin_regex=r"^https?://([a-zA-Z0-9-]+\.)*(vercel\.app|onrender\.com|localhost)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Security Headers Middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if settings.ENVIRONMENT == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

# Root health endpoint
@app.get("/health", tags=["Health"])
def root_health():
    return {
        "status": "online",
        "app": settings.APP_NAME,
        "version": "1.0.0",
        "environment": settings.ENVIRONMENT
    }

# Mount API V1
app.include_router(api_router, prefix=settings.API_V1_STR)

@app.on_event("startup")
def warmup_rag_store():
    try:
        from app.rag.store import rag_store
        from app.models.rag import RAGChunk
        from app.db.session import SessionLocal

        # In test mode (ENV=test), prime in-memory store using deterministic provider
        env = getattr(settings, "ENV", getattr(settings, "ENVIRONMENT", "")).lower()
        if env == "test":
            from app.rag.embeddings import DeterministicEmbeddingProvider
            rag_store.embedding_provider = DeterministicEmbeddingProvider()
            rag_store.ingest_corpus()
            logger.info(f"RAG store primed for test mode with {len(rag_store.chunks)} chunks.")
            return

        # Production / Normal server start: never call an external embedding API
        has_active_rows = False
        try:
            with SessionLocal() as db:
                active_chunks = db.query(RAGChunk).filter(RAGChunk.is_active.is_(True)).all()
                if active_chunks:
                    has_active_rows = True
                    rag_store.chunks = [c.to_dict() for c in active_chunks]
                    rag_store._is_ingested = True
                    logger.info(f"Loaded {len(rag_store.chunks)} active RAG chunks from database on startup.")
        except Exception as db_err:
            logger.warning(f"Note checking rag_chunks on startup: {db_err}")

        if not has_active_rows:
            logger.warning(
                "WARNING: rag_chunks table is empty. Server started without calling external embedding API. "
                "Please run the offline ingestion script: python scripts/ingest.py (or backend/scripts/ingest.py)."
            )
    except Exception as e:
        logger.warning(f"RAG store startup warmup note: {e}")

telegram_poller_task: Optional[asyncio.Task] = None
telegram_poller_instance: Optional[Any] = None

@app.on_event("startup")
async def start_telegram_service():
    global telegram_poller_task, telegram_poller_instance
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", None)
    if not token:
        logger.info("TELEGRAM_BOT_TOKEN not configured. Telegram bot service inactive.")
        return

    from app.telegram.client import telegram_client

    webhook_url = (getattr(settings, "TELEGRAM_WEBHOOK_URL", "") or "").strip()
    polling_mode = bool(getattr(settings, "TELEGRAM_POLLING_MODE", False))

    if webhook_url:
        full_wh_url = webhook_url if "/api/v1/telegram/webhook" in webhook_url else f"{webhook_url.rstrip('/')}{settings.API_V1_STR}/telegram/webhook"
        secret = getattr(settings, "TELEGRAM_WEBHOOK_SECRET", None) or None
        try:
            res = await telegram_client.set_webhook(url=full_wh_url, secret_token=secret)
            logger.info(f"Telegram bot webhook registered at {full_wh_url}: {res}")
        except Exception as e:
            logger.error(f"Failed to set Telegram webhook: {e}")
    elif polling_mode:
        from app.telegram.polling import TelegramPoller
        telegram_poller_instance = TelegramPoller()
        telegram_poller_task = asyncio.create_task(telegram_poller_instance.start())
        logger.info("Telegram bot long-polling background worker started successfully.")

@app.on_event("shutdown")
async def stop_telegram_service():
    global telegram_poller_task, telegram_poller_instance
    if telegram_poller_instance:
        telegram_poller_instance.stop()
    if telegram_poller_task:
        telegram_poller_task.cancel()
        try:
            await telegram_poller_task
        except (asyncio.CancelledError, Exception):
            pass
    logger.info("Telegram bot service stopped.")

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    origin = request.headers.get("origin")
    headers = {}
    if origin:
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal server error occurred. Please try again."},
        headers=headers
    )
