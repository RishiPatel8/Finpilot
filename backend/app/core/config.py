from pathlib import Path
from typing import List, Union
from pydantic import AnyHttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    ENV: str = "development"
    DEBUG: bool = True
    APP_NAME: str = "FinPilot AI"
    API_V1_STR: str = "/api/v1"
    
    # Security
    SECRET_KEY: str = "change-this-in-production-to-a-secure-random-32-char-key"
    JWT_SECRET: str = "change-this-in-production-to-a-secure-random-32-char-key"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 1 day

    # Database & Redis
    DATABASE_URL: str = "sqlite:///./finpilot.db"
    REDIS_URL: str = "redis://localhost:6379/0"
    
    # CORS
    ALLOWED_ORIGINS: Union[str, List[str]] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
    ]

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            return v
        return []

    # AI Configuration (Gemini Embeddings + Groq/Gemini LLM)
    LLM_PROVIDER: str = "mock"  # mock, gemini, groq
    LLM_BASE_URL: str = ""
    LLM_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    GROQ_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_MODEL: str = "openai/gpt-4o-mini"
    OPENROUTER_MODEL_FALLBACK: str = "meta-llama/llama-3.3-70b-instruct"
    EMBEDDING_API_KEY: str = ""
    LLM_MODEL: str = "gemini-1.5-flash"
    LLM_MODEL_MAIN: str = "gemini-1.5-flash"
    LLM_MODEL_FAST: str = "gemini-1.5-flash"
    EMBEDDING_MODEL: str = "text-embedding-004"
    EMBEDDING_DIM: int = 768
    RAG_TOP_K: int = 4
    RAG_CANDIDATES: int = 20
    RAG_MIN_COSINE: float = 0.55
    AGENT_MAX_STEPS: int = 5
    ACTION_TTL_SECONDS: int = 900
    LLM_TIMEOUT_SECONDS: float = 15.0

    @field_validator("LLM_MODEL", mode="before")
    @classmethod
    def sanitize_llm_model(cls, v: Union[str, None]) -> str:
        if not v or "2.5" in str(v):
            return "gemini-1.5-flash"
        return str(v)

    # Firebase Authentication
    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_CREDENTIALS_JSON: str = ""
    FIREBASE_CREDENTIALS_PATH: str = ""
    ALLOW_MOCK_FIREBASE: bool = True  # Strictly ignored and rejected if ENVIRONMENT == 'production'

    # Bank & Account Aggregator Configuration (Finvu / Setu / Sandbox)
    BANK_PROVIDER: str = "sandbox"  # finvu, setu, sandbox
    BANK_SETU_CLIENT_ID: str = ""
    BANK_SETU_CLIENT_SECRET: str = ""
    BANK_SETU_PRODUCT_INSTANCE_ID: str = ""
    BANK_FINVU_CLIENT_ID: str = ""
    BANK_FINVU_CLIENT_SECRET: str = ""
    BANK_FINVU_BASE_URL: str = "https://fiu-uat.finvu.in"
    BANK_FINVU_FIU_ID: str = "finpilot-fiu"
    BANK_FINVU_WEB_URL: str = "https://web-uat.finvu.in"
    BANK_FINVU_PUBLIC_KEY: str = ""
    BANK_WEBHOOK_SECRET: str = ""
    BANK_REDIRECT_URL: str = "https://confidingly-ketonic-evelina.ngrok-free.dev/bank/consent/callback"

    # Telegram Bot Integration
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_BOT_USERNAME: str = "my_finpilotcfo_bot"
    TELEGRAM_WEBHOOK_SECRET: str = ""
    TELEGRAM_WEBHOOK_URL: str = "https://finpilot-zs9v.onrender.com/api/v1/telegram/webhook"
    TELEGRAM_POLLING_MODE: bool = False

    _backend_dir = Path(__file__).resolve().parent.parent.parent
    model_config = SettingsConfigDict(
        env_file=(
            str(_backend_dir / ".env"),
            str(_backend_dir.parent / ".env"),
            ".env",
            "backend/.env",
        ),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )


settings = Settings()
