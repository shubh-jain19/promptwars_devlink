import logging
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

_DEFAULT_DEV_SECRET = "nivaran-ai-civic-dev-secret-key-2026-32ch"
_DEFAULT_DEV_JWT = "nivaran-ai-jwt-dev-secret-key-2026-32ch"
_INSECURE_PLACEHOLDERS = {
    "change-this-government-grade-secret-key-in-production",
    "change-this-jwt-secret-key-in-production",
    "nivaran-ai-civic-secret-2026",
    "nivaran-ai-jwt-secret-2026",
    _DEFAULT_DEV_SECRET,
    _DEFAULT_DEV_JWT,
}


def _normalize_db_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://") :]
    return url


class Config:
    FLASK_ENV = os.getenv("FLASK_ENV", "development").lower()
    TESTING = FLASK_ENV == "test"
    SECRET_KEY = os.getenv("SECRET_KEY") or _DEFAULT_DEV_SECRET
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY") or _DEFAULT_DEV_JWT
    DATABASE_URL = _normalize_db_url(
        os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/grievance_ai",
        )
    )
    UPLOAD_DIR = str(BASE_DIR / os.getenv("UPLOAD_DIR", "uploads"))
    AI_CACHE_DIR = str(BASE_DIR / os.getenv("AI_CACHE_DIR", "ai_cache"))
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB max upload
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "pdf", "txt"}
    CORS_ORIGINS = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ]
    PORT = int(os.getenv("PORT", "5000"))


if Config.FLASK_ENV == "production":
    if Config.SECRET_KEY in _INSECURE_PLACEHOLDERS or len(Config.SECRET_KEY) < 32:
        logging.warning("Production warning: SECRET_KEY should be a unique 32+ character secret.")
    if Config.JWT_SECRET_KEY in _INSECURE_PLACEHOLDERS or len(Config.JWT_SECRET_KEY) < 32:
        logging.warning("Production warning: JWT_SECRET_KEY should be a unique 32+ character secret.")
