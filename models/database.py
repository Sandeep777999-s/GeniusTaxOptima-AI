"""Normalized SQLite database layer with atomic transactions and error handling.

Tables created:
  1. users               - Registered accounts (passwords ALWAYS stored as hashes)
  2. tax_calculations    - Computed Old vs New Regime results & recommendations
  3. income_details      - Normalized salary & other income inputs per calculation
  4. deductions          - Normalized Chapter VI-A & Sec 24(b) inputs per calculation
  5. calculation_history - Audit trail recording CREATED, PDF_EXPORTED, DELETED events
  6. ai_explanations     - Q&A log for the optional Gemini / local explainer

Security principles:
  - Parameterized queries (?) everywhere to prevent SQL injection.
  - PRAGMA foreign_keys = ON enforced on every connection.
  - Strict user ownership checks (`AND user_id = ?`) on every user record query.
  - Plain-text passwords are NEVER stored or returned.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from flask import current_app, g


class DatabaseError(RuntimeError):
    """Raised when an unexpected SQLite operation fails."""


def get_db() -> sqlite3.Connection:
    """Return a request-scoped SQLite connection with Row access & foreign keys."""
    if "db" not in g:
        try:
            db_path = Path(current_app.config["DATABASE_PATH"])
            db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            g.db = conn
        except sqlite3.Error as exc:
            raise DatabaseError("Unable to connect to the database.") from exc
    return g.db


def close_db(exception: Optional[BaseException] = None) -> None:
    """Close the request-scoped SQLite connection cleanly after each request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app, connection=None) -> None:
    """Safely initialize all required SQLite tables without dropping existing data."""
    try:
        db_path = Path(app.config["DATABASE_PATH"])
        db_path.parent.mkdir(parents=True, exist_ok=True)

        conn = connection if connection is not None else sqlite3.connect(str(db_path))
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL CHECK(length(trim(full_name)) >= 2),
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );

            CREATE TABLE IF NOT EXISTS tax_calculations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                label TEXT NOT NULL,
                financial_year TEXT NOT NULL,
                gross_income REAL NOT NULL CHECK(gross_income >= 0),
                old_taxable_income REAL NOT NULL CHECK(old_taxable_income >= 0),
                new_taxable_income REAL NOT NULL CHECK(new_taxable_income >= 0),
                old_regime_tax REAL NOT NULL CHECK(old_regime_tax >= 0),
                new_regime_tax REAL NOT NULL CHECK(new_regime_tax >= 0),
                recommended_regime TEXT NOT NULL,
                tax_savings REAL NOT NULL CHECK(tax_savings >= 0),
                results_json TEXT NOT NULL,
                recommendations_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS income_details (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                tax_calculation_id INTEGER NOT NULL UNIQUE,
                age_category TEXT NOT NULL,
                employment_type TEXT NOT NULL,
                is_metro INTEGER NOT NULL DEFAULT 0 CHECK(is_metro IN (0, 1)),
                basic_salary REAL NOT NULL DEFAULT 0 CHECK(basic_salary >= 0),
                da_salary REAL NOT NULL DEFAULT 0 CHECK(da_salary >= 0),
                hra_received REAL NOT NULL DEFAULT 0 CHECK(hra_received >= 0),
                special_allowance REAL NOT NULL DEFAULT 0 CHECK(special_allowance >= 0),
                bonus_other_salary REAL NOT NULL DEFAULT 0 CHECK(bonus_other_salary >= 0),
                annual_rent_paid REAL NOT NULL DEFAULT 0 CHECK(annual_rent_paid >= 0),
                professional_tax REAL NOT NULL DEFAULT 0 CHECK(professional_tax >= 0),
                business_income REAL NOT NULL DEFAULT 0 CHECK(business_income >= 0),
                rental_income REAL NOT NULL DEFAULT 0 CHECK(rental_income >= 0),
                savings_interest REAL NOT NULL DEFAULT 0 CHECK(savings_interest >= 0),
                fd_interest REAL NOT NULL DEFAULT 0 CHECK(fd_interest >= 0),
                other_income REAL NOT NULL DEFAULT 0 CHECK(other_income >= 0),
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (tax_calculation_id) REFERENCES tax_calculations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS deductions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                tax_calculation_id INTEGER NOT NULL UNIQUE,
                parents_senior INTEGER NOT NULL DEFAULT 0 CHECK(parents_senior IN (0, 1)),
                deduction_80c REAL NOT NULL DEFAULT 0 CHECK(deduction_80c >= 0),
                deduction_80ccd_1b REAL NOT NULL DEFAULT 0 CHECK(deduction_80ccd_1b >= 0),
                employer_nps REAL NOT NULL DEFAULT 0 CHECK(employer_nps >= 0),
                deduction_80d_self REAL NOT NULL DEFAULT 0 CHECK(deduction_80d_self >= 0),
                deduction_80d_parents REAL NOT NULL DEFAULT 0 CHECK(deduction_80d_parents >= 0),
                home_loan_interest_24b REAL NOT NULL DEFAULT 0 CHECK(home_loan_interest_24b >= 0),
                deduction_80e REAL NOT NULL DEFAULT 0 CHECK(deduction_80e >= 0),
                deduction_80g REAL NOT NULL DEFAULT 0 CHECK(deduction_80g >= 0),
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (tax_calculation_id) REFERENCES tax_calculations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS calculation_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                tax_calculation_id INTEGER,
                action TEXT NOT NULL CHECK(action IN ('CREATED', 'PDF_EXPORTED', 'DELETED')),
                label TEXT NOT NULL,
                financial_year TEXT NOT NULL,
                gross_income REAL NOT NULL DEFAULT 0 CHECK(gross_income >= 0),
                recommended_regime TEXT NOT NULL,
                tax_savings REAL NOT NULL DEFAULT 0 CHECK(tax_savings >= 0),
                recorded_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (tax_calculation_id) REFERENCES tax_calculations(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS ai_explanations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                calculation_id INTEGER,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                provider TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (calculation_id) REFERENCES tax_calculations(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_tax_calculations_user
                ON tax_calculations(user_id, created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_income_details_user
                ON income_details(user_id, tax_calculation_id);

            CREATE INDEX IF NOT EXISTS idx_deductions_user
                ON deductions(user_id, tax_calculation_id);

            CREATE INDEX IF NOT EXISTS idx_calc_history_user
                ON calculation_history(user_id, recorded_at DESC);

            CREATE INDEX IF NOT EXISTS idx_ai_explanations_user
                ON ai_explanations(user_id, created_at DESC);
            """
        )
        # Safely migrate legacy ai_explanations FK (calculations -> tax_calculations)
        # if this DB was created before the normalized schema existed.
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='ai_explanations'"
        ).fetchone()
        if row and row[0] and "REFERENCES calculations(" in row[0]:
            conn.execute("PRAGMA foreign_keys = OFF;")
            try:
                conn.executescript(
                    """
                    CREATE TABLE ai_explanations_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        calculation_id INTEGER,
                        question TEXT NOT NULL,
                        answer TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                        FOREIGN KEY (calculation_id) REFERENCES tax_calculations(id) ON DELETE SET NULL
                    );
                    INSERT INTO ai_explanations_new (
                        id, user_id, calculation_id, question, answer, provider, created_at
                    )
                    SELECT
                        id,
                        user_id,
                        CASE
                            WHEN calculation_id IN (SELECT id FROM tax_calculations)
                            THEN calculation_id
                            ELSE NULL
                        END,
                        question,
                        answer,
                        provider,
                        created_at
                    FROM ai_explanations;
                    DROP TABLE ai_explanations;
                    ALTER TABLE ai_explanations_new RENAME TO ai_explanations;
                    CREATE INDEX IF NOT EXISTS idx_ai_explanations_user
                        ON ai_explanations(user_id, created_at DESC);
                    """
                )
            finally:
                conn.execute("PRAGMA foreign_keys = ON;")

        conn.commit()
        if connection is None:
            conn.close()
    except sqlite3.Error as exc:
        raise DatabaseError("Failed to initialize the SQLite database schema.") from exc


# ---------------------------------------------------------------------------
# User queries
# ---------------------------------------------------------------------------

def create_user(full_name: str, email: str, password_hash: str) -> int:
    """Insert a new user with a hashed password and return the generated user ID.

    Re-raises sqlite3.IntegrityError on duplicate email so routes can display a
    friendly warning message.
    """
    db = get_db()
    try:
        cursor = db.execute(
            "INSERT INTO users (full_name, email, password_hash) VALUES (?, ?, ?)",
            (full_name.strip(), email.strip().lower(), password_hash),
        )
        db.commit()
        return int(cursor.lastrowid)
    except sqlite3.IntegrityError:
        db.rollback()
        raise
    except sqlite3.Error as exc:
        db.rollback()
        raise DatabaseError("Failed to create user account.") from exc


def get_user_by_email(email: str) -> Optional[sqlite3.Row]:
    """Look up a user by email address (case-insensitive) for authentication."""
    db = get_db()
    try:
        return db.execute(
            "SELECT id, full_name, email, password_hash, created_at FROM users WHERE email = ?",
            (email.strip().lower(),),
        ).fetchone()
    except sqlite3.Error as exc:
        raise DatabaseError("Failed to look up user by email.") from exc


def get_user_by_id(user_id: int) -> Optional[sqlite3.Row]:
    """Look up a user profile without exposing password_hash."""
    db = get_db()
    try:
        return db.execute(
            "SELECT id, full_name, email, created_at FROM users WHERE id = ?",
            (int(user_id),),
        ).fetchone()
    except sqlite3.Error as exc:
        raise DatabaseError("Failed to look up user profile.") from exc


# ---------------------------------------------------------------------------
# Normalized tax calculation queries (tax_calculations + income_details + deductions + history)
# ---------------------------------------------------------------------------

def save_calculation(
    user_id: int,
    label: str,
    financial_year: str,
    inputs: dict[str, Any],
    results: dict[str, Any],
    recommendations: list[dict[str, Any]],
    *, plan_id: Optional[int] = None,
) -> int:
    """Atomically save a calculation across all 4 normalized tables.

    Rolls back the entire transaction if any insert fails so partial orphan
    records are never left in SQLite.
    """
    db = get_db()
    clean_label = label.strip() or f"Tax Plan ({financial_year})"
    gross_income = float(results["gross_total_income"])
    old_taxable = float(results["old_regime"]["taxable_income"])
    new_taxable = float(results["new_regime"]["taxable_income"])
    old_tax = float(results["old_regime"]["total_tax"])
    new_tax = float(results["new_regime"]["total_tax"])
    recommended = str(results["recommended_regime"])
    savings = float(results["tax_savings"])

    try:
        # 1. tax_calculations
        cursor = db.execute(
            """
            INSERT INTO tax_calculations (
                id, user_id, label, financial_year, gross_income,
                old_taxable_income, new_taxable_income,
                old_regime_tax, new_regime_tax, recommended_regime,
                tax_savings, results_json, recommendations_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                plan_id, user_id,
                clean_label,
                financial_year,
                gross_income,
                old_taxable,
                new_taxable,
                old_tax,
                new_tax,
                recommended,
                savings,
                json.dumps(results),
                json.dumps(recommendations),
            ),
        )
        calc_id = int(cursor.lastrowid)

        # 2. income_details
        db.execute(
            """
            INSERT INTO income_details (
                user_id, tax_calculation_id, age_category, employment_type, is_metro,
                basic_salary, da_salary, hra_received, special_allowance,
                bonus_other_salary, annual_rent_paid, professional_tax,
                business_income, rental_income, savings_interest, fd_interest, other_income
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                calc_id,
                str(inputs.get("age_category", "below_60")),
                str(inputs.get("employment_type", "private")),
                1 if inputs.get("is_metro") else 0,
                float(inputs.get("basic_salary", 0)),
                float(inputs.get("da_salary", 0)),
                float(inputs.get("hra_received", 0)),
                float(inputs.get("special_allowance", 0)),
                float(inputs.get("bonus_other_salary", 0)),
                float(inputs.get("annual_rent_paid", 0)),
                float(inputs.get("professional_tax", 0)),
                float(inputs.get("business_income", 0)),
                float(inputs.get("rental_income", 0)),
                float(inputs.get("savings_interest", 0)),
                float(inputs.get("fd_interest", 0)),
                float(inputs.get("other_income", 0)),
            ),
        )

        # 3. deductions
        db.execute(
            """
            INSERT INTO deductions (
                user_id, tax_calculation_id, parents_senior,
                deduction_80c, deduction_80ccd_1b, employer_nps,
                deduction_80d_self, deduction_80d_parents,
                home_loan_interest_24b, deduction_80e, deduction_80g
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                calc_id,
                1 if inputs.get("parents_senior") else 0,
                float(inputs.get("deduction_80c", 0)),
                float(inputs.get("deduction_80ccd_1b", 0)),
                float(inputs.get("employer_nps", 0)),
                float(inputs.get("deduction_80d_self", 0)),
                float(inputs.get("deduction_80d_parents", 0)),
                float(inputs.get("home_loan_interest_24b", 0)),
                float(inputs.get("deduction_80e", 0)),
                float(inputs.get("deduction_80g", 0)),
            ),
        )

        # 4. calculation_history (audit trail)
        db.execute(
            """
            INSERT INTO calculation_history (
                user_id, tax_calculation_id, action, label,
                financial_year, gross_income, recommended_regime, tax_savings
            )
            VALUES (?, ?, 'CREATED', ?, ?, ?, ?, ?)
            """,
            (user_id, calc_id, clean_label, financial_year, gross_income, recommended, savings),
        )

        db.commit()
        return calc_id
    except sqlite3.Error as exc:
        db.rollback()
        raise DatabaseError("Failed to save your tax calculation safely.") from exc


_JOIN_CALC_SELECT = """
    SELECT
        tc.id, tc.user_id, tc.label, tc.financial_year, tc.gross_income,
        tc.old_taxable_income, tc.new_taxable_income,
        tc.old_regime_tax, tc.new_regime_tax, tc.recommended_regime,
        tc.tax_savings, tc.results_json, tc.recommendations_json, tc.created_at,
        inc.age_category, inc.employment_type, inc.is_metro,
        inc.basic_salary, inc.da_salary, inc.hra_received, inc.special_allowance,
        inc.bonus_other_salary, inc.annual_rent_paid, inc.professional_tax,
        inc.business_income, inc.rental_income, inc.savings_interest,
        inc.fd_interest, inc.other_income,
        ded.parents_senior, ded.deduction_80c, ded.deduction_80ccd_1b,
        ded.employer_nps, ded.deduction_80d_self, ded.deduction_80d_parents,
        ded.home_loan_interest_24b, ded.deduction_80e, ded.deduction_80g
    FROM tax_calculations tc
    INNER JOIN income_details inc
        ON inc.tax_calculation_id = tc.id AND inc.user_id = tc.user_id
    INNER JOIN deductions ded
        ON ded.tax_calculation_id = tc.id AND ded.user_id = tc.user_id
"""


def _hydrate_calculation(row: Optional[sqlite3.Row]) -> Optional[dict[str, Any]]:
    """Rebuild a clean Python dict with `inputs`, `results`, and `recommendations`."""
    if row is None:
        return None
    r = dict(row)
    inputs = {
        "label": r["label"],
        "financial_year": r["financial_year"],
        "age_category": r["age_category"],
        "employment_type": r["employment_type"],
        "is_metro": bool(r["is_metro"]),
        "parents_senior": bool(r["parents_senior"]),
        "basic_salary": r["basic_salary"],
        "da_salary": r["da_salary"],
        "hra_received": r["hra_received"],
        "special_allowance": r["special_allowance"],
        "bonus_other_salary": r["bonus_other_salary"],
        "annual_rent_paid": r["annual_rent_paid"],
        "professional_tax": r["professional_tax"],
        "business_income": r["business_income"],
        "rental_income": r["rental_income"],
        "savings_interest": r["savings_interest"],
        "fd_interest": r["fd_interest"],
        "other_income": r["other_income"],
        "deduction_80c": r["deduction_80c"],
        "deduction_80ccd_1b": r["deduction_80ccd_1b"],
        "employer_nps": r["employer_nps"],
        "deduction_80d_self": r["deduction_80d_self"],
        "deduction_80d_parents": r["deduction_80d_parents"],
        "home_loan_interest_24b": r["home_loan_interest_24b"],
        "deduction_80e": r["deduction_80e"],
        "deduction_80g": r["deduction_80g"],
    }
    return {
        "id": r["id"],
        "user_id": r["user_id"],
        "label": r["label"],
        "financial_year": r["financial_year"],
        "gross_income": r["gross_income"],
        "old_taxable_income": r["old_taxable_income"],
        "new_taxable_income": r["new_taxable_income"],
        "old_regime_tax": r["old_regime_tax"],
        "new_regime_tax": r["new_regime_tax"],
        "recommended_regime": r["recommended_regime"],
        "tax_savings": r["tax_savings"],
        "created_at": r["created_at"],
        "inputs": inputs,
        "results": json.loads(r["results_json"]),
        "recommendations": json.loads(r["recommendations_json"]),
    }


def get_calculation_by_id(calc_id: int, user_id: int) -> Optional[dict[str, Any]]:
    """Fetch a single calculation strictly owned by `user_id`."""
    db = get_db()
    try:
        row = db.execute(
            f"{_JOIN_CALC_SELECT} WHERE tc.id = ? AND tc.user_id = ?",
            (int(calc_id), int(user_id)),
        ).fetchone()
        return _hydrate_calculation(row)
    except sqlite3.Error as exc:
        raise DatabaseError("Failed to retrieve the requested calculation.") from exc


def list_calculations_for_user(
    user_id: int,
    financial_year: Optional[str] = None,
    limit: Optional[int] = None,
) -> list[dict[str, Any]]:
    """List saved calculations strictly belonging to `user_id`, newest first."""
    db = get_db()
    query = f"{_JOIN_CALC_SELECT} WHERE tc.user_id = ?"
    params: list[Any] = [int(user_id)]

    if financial_year:
        query += " AND tc.financial_year = ?"
        params.append(financial_year)

    query += " ORDER BY tc.id DESC"

    if limit is not None:
        query += " LIMIT ?"
        params.append(int(limit))

    try:
        rows = db.execute(query, params).fetchall()
        return [_hydrate_calculation(row) for row in rows if row is not None]
    except sqlite3.Error as exc:
        raise DatabaseError("Failed to load your saved calculations.") from exc


def delete_calculation(calc_id: int, user_id: int) -> bool:
    """Delete a calculation owned by `user_id` and record a DELETED history entry."""
    db = get_db()
    try:
        existing = db.execute(
            """
            SELECT id, label, financial_year, gross_income, recommended_regime, tax_savings
            FROM tax_calculations
            WHERE id = ? AND user_id = ?
            """,
            (int(calc_id), int(user_id)),
        ).fetchone()
        if existing is None:
            return False

        # Audit the deletion before cascading removal of income_details & deductions
        db.execute(
            """
            INSERT INTO calculation_history (
                user_id, tax_calculation_id, action, label,
                financial_year, gross_income, recommended_regime, tax_savings
            )
            VALUES (?, ?, 'DELETED', ?, ?, ?, ?, ?)
            """,
            (
                int(user_id),
                existing["id"],
                existing["label"],
                existing["financial_year"],
                existing["gross_income"],
                existing["recommended_regime"],
                existing["tax_savings"],
            ),
        )

        cursor = db.execute(
            "DELETE FROM tax_calculations WHERE id = ? AND user_id = ?",
            (int(calc_id), int(user_id)),
        )
        db.commit()
        return cursor.rowcount > 0
    except sqlite3.Error as exc:
        db.rollback()
        raise DatabaseError("Failed to delete the calculation safely.") from exc


# ---------------------------------------------------------------------------
# Calculation History audit log helpers
# ---------------------------------------------------------------------------

def log_history_event(user_id: int, calculation: dict[str, Any], action: str) -> None:
    """Log an audit trail event (e.g., PDF_EXPORTED) for a user's calculation."""
    if action not in ("CREATED", "PDF_EXPORTED", "DELETED"):
        raise ValueError(f"Unsupported history action: {action}")
    db = get_db()
    try:
        db.execute(
            """
            INSERT INTO calculation_history (
                user_id, tax_calculation_id, action, label,
                financial_year, gross_income, recommended_regime, tax_savings
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(user_id),
                int(calculation["id"]),
                action,
                calculation["label"],
                calculation["financial_year"],
                float(calculation["gross_income"]),
                calculation["recommended_regime"],
                float(calculation["tax_savings"]),
            ),
        )
        db.commit()
    except sqlite3.Error as exc:
        db.rollback()
        raise DatabaseError("Failed to record calculation history event.") from exc


def list_calculation_history(user_id: int, limit: int = 25) -> list[dict[str, Any]]:
    """Return recent audit events from `calculation_history` strictly for `user_id`."""
    db = get_db()
    try:
        rows = db.execute(
            """
            SELECT id, user_id, tax_calculation_id, action, label,
                   financial_year, gross_income, recommended_regime, tax_savings, recorded_at
            FROM calculation_history
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (int(user_id), int(limit)),
        ).fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        raise DatabaseError("Failed to load calculation history log.") from exc


# ---------------------------------------------------------------------------
# AI explanation log queries
# ---------------------------------------------------------------------------

def save_ai_explanation(
    user_id: int,
    calculation_id: Optional[int],
    question: str,
    answer: str,
    provider: str,
) -> int:
    """Store an AI explanation interaction scoped to `user_id`."""
    db = get_db()
    try:
        cursor = db.execute(
            """
            INSERT INTO ai_explanations (user_id, calculation_id, question, answer, provider)
            VALUES (?, ?, ?, ?, ?)
            """,
            (int(user_id), calculation_id, question.strip(), answer.strip(), provider),
        )
        db.commit()
        return int(cursor.lastrowid)
    except sqlite3.Error as exc:
        db.rollback()
        raise DatabaseError("Failed to save AI explanation log.") from exc


def list_ai_explanations(
    user_id: int,
    calculation_id: Optional[int] = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Return recent AI explanation entries strictly for `user_id`."""
    db = get_db()
    query = "SELECT * FROM ai_explanations WHERE user_id = ?"
    params: list[Any] = [int(user_id)]

    if calculation_id is not None:
        query += " AND calculation_id = ?"
        params.append(int(calculation_id))

    query += " ORDER BY id DESC LIMIT ?"
    params.append(int(limit))

    try:
        rows = db.execute(query, params).fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        raise DatabaseError("Failed to load AI explanation history.") from exc

