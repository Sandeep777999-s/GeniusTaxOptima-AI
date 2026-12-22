"""Vercel serverless WSGI entrypoint for TaxOptima AI."""

import sys
from pathlib import Path

# Ensure the project root directory (containing app.py, routes/, models/, services/)
# is always on sys.path when Vercel imports api/index.py.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import app  # noqa: E402, F401
