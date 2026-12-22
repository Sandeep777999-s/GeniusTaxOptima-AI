"""Application configuration loaded safely from environment variables.

Keeping secrets out of source code ensures credentials (like FLASK_SECRET_KEY)
are never accidentally committed to Git or exposed on Vercel.
"""

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Base configuration class for local and Vercel deployment."""

    # Detects Vercel serverless runtime automatically
    IS_VERCEL = bool(os.getenv("VERCEL"))

    # Secret key protects session cookies and CSRF tokens.
    # Always set FLASK_SECRET_KEY in Vercel -> Settings -> Environment Variables.
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)

    # Always disable debug mode on Vercel production deployments.
    DEBUG = False if IS_VERCEL else os.getenv("FLASK_DEBUG", "false").lower() in ("1", "true", "yes")

    # Optional persistent database URL (normalized for SQLAlchemy/PostgreSQL hosts).
    _raw_db_url = os.getenv("DATABASE_URL", "").strip()
    if _raw_db_url.startswith("postgres://"):
        _raw_db_url = _raw_db_url.replace("postgres://", "postgresql://", 1)
    DATABASE_URL = _raw_db_url

    # SQLite path:
    # - Local dev: instance/tax_planner.db (persistent on local disk)
    # - Vercel fallback (no persistent FS outside /tmp): /tmp/tax_planner.db
    INSTANCE_DIR = BASE_DIR / "instance"
    DEFAULT_DB_PATH = Path("/tmp/tax_planner.db") if IS_VERCEL else (INSTANCE_DIR / "tax_planner.db")
    DATABASE_PATH = Path(os.getenv("DATABASE_PATH") or DEFAULT_DB_PATH)

    # Read-only folder holding configurable JSON tax-rule files (one file per FY).
    TAX_RULES_DIR = BASE_DIR / "tax_rules"

    # Optional Gemini config retained for backwards compatibility (offline assistant is active).
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest").strip() or "gemini-flash-latest"

    # Session cookie security settings.
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_VERCEL
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24  # 24 hours
