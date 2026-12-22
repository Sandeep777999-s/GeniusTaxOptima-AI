"""Application configuration loaded safely from environment variables.

Keeping secrets out of source code ensures credentials (like FLASK_SECRET_KEY)
are never accidentally committed to Git or exposed on Vercel.
"""

import os
import re
import secrets
import sys
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")


def _is_serverless_env() -> bool:
    """Detect Vercel / serverless runtime environments."""
    return bool(
        os.getenv("VERCEL")
        or os.getenv("VERCEL_ENV")
        or os.getenv("AWS_LAMBDA_FUNCTION_NAME")
    )


def _resolve_database_path(is_vercel: bool, instance_dir: Path) -> Path:
    """Pick a writable SQLite path for both local development and Vercel.

    On Vercel, the project directory is read-only; only `/tmp` is writable.
    If DATABASE_PATH is mistakenly set to a Windows path or non-/tmp path on
    Vercel, safely fall back to `/tmp/tax_planner.db` instead of crashing at
    cold start with FUNCTION_INVOCATION_FAILED.
    """
    raw_path = os.getenv("DATABASE_PATH", "").strip()
    if not is_vercel:
        if not raw_path:
            return instance_dir / "tax_planner.db"
        candidate = Path(raw_path)
        return candidate if candidate.is_absolute() else (BASE_DIR / candidate)

    default_tmp = Path("/tmp/tax_planner.db")
    if not raw_path:
        return default_tmp

    # Reject Windows drive paths, relative paths, or paths outside /tmp on serverless Linux.
    if (
        _WINDOWS_DRIVE_RE.match(raw_path)
        or not raw_path.startswith("/tmp/")
        or ".." in Path(raw_path).parts
    ):
        print(
            "[TaxOptima] WARNING: DATABASE_PATH is not writable on Vercel "
            "(must be under /tmp/). Falling back to /tmp/tax_planner.db.",
            file=sys.stderr,
        )
        return default_tmp

    return Path(raw_path)


class Config:
    """Base configuration class for local and Vercel deployment."""

    # Detects Vercel / serverless runtime automatically
    IS_VERCEL = _is_serverless_env()

    # Secret key protects session cookies and CSRF tokens.
    # Always set FLASK_SECRET_KEY in Vercel -> Settings -> Environment Variables.
    _raw_secret = os.getenv("FLASK_SECRET_KEY", "").strip()
    SECRET_KEY = _raw_secret or secrets.token_hex(32)
    SECRET_KEY_CONFIGURED = bool(_raw_secret)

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
    DATABASE_PATH = _resolve_database_path(IS_VERCEL, INSTANCE_DIR)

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
