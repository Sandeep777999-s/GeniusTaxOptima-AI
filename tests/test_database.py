"""Tests for normalized SQLite schema, password hashing, user isolation & error handling."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from models.database import DatabaseError, create_user, get_db, get_user_by_id, list_calculation_history
from werkzeug.security import check_password_hash, generate_password_hash


class TestSQLiteIntegration(unittest.TestCase):
    """Verify tables, password hashing, foreign keys, audit trail & strict user isolation."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_sqlite.db"
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE_PATH": self.db_path,
                "GEMINI_API_KEY": "",
                "SECRET_KEY": "test-secret-key",
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _register_and_login(self, name: str, email: str, password: str) -> str:
        """Register a user via Flask and return their fresh CSRF token."""
        self.client.get("/auth/register")
        with self.client.session_transaction() as sess:
            csrf = sess["csrf_token"]
        resp = self.client.post(
            "/auth/register",
            data={
                "csrf_token": csrf,
                "full_name": name,
                "email": email,
                "password": password,
                "confirm_password": password,
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        with self.client.session_transaction() as sess:
            return sess["csrf_token"]

    def _logout(self, csrf: str):
        self.client.post("/auth/logout", data={"csrf_token": csrf}, follow_redirects=True)

    def test_all_required_tables_created(self):
        conn = sqlite3.connect(str(self.db_path))
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        conn.close()
        for required in (
            "users",
            "tax_calculations",
            "income_details",
            "deductions",
            "calculation_history",
            "ai_explanations",
        ):
            self.assertIn(required, tables)

    def test_passwords_are_hashed_never_plaintext_and_profile_hides_hash(self):
        plain = "MySuperSecret@2026"
        self._register_and_login("Aarav Mehta", "aarav@example.com", plain)

        conn = sqlite3.connect(str(self.db_path))
        row = conn.execute(
            "SELECT id, email, password_hash FROM users WHERE email = ?",
            ("aarav@example.com",),
        ).fetchone()
        conn.close()

        self.assertIsNotNone(row)
        user_id, email, stored_hash = row
        self.assertNotEqual(stored_hash, plain)
        self.assertNotIn(plain, stored_hash)
        self.assertTrue(check_password_hash(stored_hash, plain))
        self.assertFalse(check_password_hash(stored_hash, "wrongpassword"))

        # Profile lookup must never expose password_hash
        with self.app.app_context():
            profile = get_user_by_id(user_id)
            self.assertNotIn("password_hash", profile.keys())

    def test_duplicate_email_rejected_and_bad_login_fails(self):
        csrf = self._register_and_login("User One", "dup@example.com", "password123")
        self._logout(csrf)

        # Duplicate registration shows warning flash
        self.client.get("/auth/register")
        with self.client.session_transaction() as sess:
            csrf = sess["csrf_token"]
        resp = self.client.post(
            "/auth/register",
            data={
                "csrf_token": csrf,
                "full_name": "User Two",
                "email": "DUP@example.com",
                "password": "password123",
                "confirm_password": "password123",
            },
            follow_redirects=True,
        )
        self.assertIn(b"already exists", resp.data)

        # Wrong password login rejected
        resp = self.client.post(
            "/auth/login",
            data={"csrf_token": csrf, "email": "dup@example.com", "password": "wrongpassword"},
            follow_redirects=True,
        )
        self.assertIn(b"Invalid email or password", resp.data)

    def test_atomic_save_audit_trail_and_cascade_delete(self):
        csrf = self._register_and_login("Kiran Rao", "kiran@example.com", "password123")
        resp = self.client.post(
            "/calculator",
            data={
                "csrf_token": csrf,
                "label": "Annual Salary FY27",
                "financial_year": "2026-27",
                "age_category": "below_60",
                "employment_type": "private",
                "basic_salary": "1000000",
                "hra_received": "300000",
                "annual_rent_paid": "240000",
                "is_metro": "on",
                "deduction_80c": "150000",
                "employer_nps": "50000",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)

        # Export PDF -> logs PDF_EXPORTED event
        pdf_resp = self.client.get("/reports/1/pdf")
        self.assertEqual(pdf_resp.status_code, 200)

        conn = sqlite3.connect(str(self.db_path))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM tax_calculations").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM income_details").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM deductions").fetchone()[0], 1)
        actions = [
            r[0]
            for r in conn.execute("SELECT action FROM calculation_history ORDER BY id").fetchall()
        ]
        self.assertEqual(actions, ["CREATED", "PDF_EXPORTED"])
        conn.close()

        # Check History page renders the audit log table
        hist_resp = self.client.get("/history")
        self.assertIn(b"Recent Activity Log", hist_resp.data)
        self.assertIn(b"PDF EXPORTED", hist_resp.data)

        # Delete -> cascades income_details & deductions, preserves DELETED audit log
        self.client.post("/history/1/delete", data={"csrf_token": csrf}, follow_redirects=True)

        conn = sqlite3.connect(str(self.db_path))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM tax_calculations").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM income_details").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM deductions").fetchone()[0], 0)
        actions_after = [
            r[0]
            for r in conn.execute("SELECT action FROM calculation_history ORDER BY id").fetchall()
        ]
        self.assertEqual(actions_after, ["CREATED", "PDF_EXPORTED", "DELETED"])
        # FK ON DELETE SET NULL keeps history intact cleanly
        null_refs = conn.execute(
            "SELECT COUNT(*) FROM calculation_history WHERE tax_calculation_id IS NULL"
        ).fetchone()[0]
        self.assertEqual(null_refs, 3)
        conn.close()

    def test_strict_user_isolation_across_all_endpoints(self):
        # User A creates a calculation (id=1)
        csrf_a = self._register_and_login("Alice", "alice@example.com", "password123")
        self.client.post(
            "/calculator",
            data={
                "csrf_token": csrf_a,
                "label": "Alice Secret Plan",
                "financial_year": "2026-27",
                "basic_salary": "1800000",
                "deduction_80c": "150000",
            },
            follow_redirects=True,
        )
        self._logout(csrf_a)

        # User B logs in and attempts to access/PDF/clone/delete/explain Alice's record
        csrf_b = self._register_and_login("Bob", "bob@example.com", "password123")

        # Bob cannot view Alice's result
        r_view = self.client.get("/results/1", follow_redirects=True)
        self.assertIn(b"Calculation not found", r_view.data)
        self.assertNotIn(b"Alice Secret Plan", r_view.data)

        # Bob cannot download Alice's PDF
        r_pdf = self.client.get("/reports/1/pdf", follow_redirects=True)
        self.assertIn(b"Calculation not found", r_pdf.data)

        # Bob cannot see Alice's data via ?from_id=1
        r_clone = self.client.get("/calculator?from_id=1")
        self.assertNotIn(b"Alice Secret Plan", r_clone.data)

        # Bob cannot see Alice's history or audit log
        r_hist = self.client.get("/history")
        self.assertNotIn(b"Alice Secret Plan", r_hist.data)

        # Bob cannot delete Alice's calculation
        r_del = self.client.post("/history/1/delete", data={"csrf_token": csrf_b}, follow_redirects=True)
        self.assertIn(b"could not be found", r_del.data)

        # Verify Alice's record still exists untouched
        conn = sqlite3.connect(str(self.db_path))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM tax_calculations WHERE id = 1").fetchone()[0], 1)
        conn.close()

    def test_database_check_constraint_and_error_wrapper(self):
        with self.app.app_context():
            # CHECK constraint rejects 1-char full_name inside SQLite
            with self.assertRaises(sqlite3.IntegrityError):
                create_user("A", "short@example.com", generate_password_hash("password123"))

            # Verify get_db enforces PRAGMA foreign_keys = ON
            db = get_db()
            fk_enabled = db.execute("PRAGMA foreign_keys;").fetchone()[0]
            self.assertEqual(fk_enabled, 1)


if __name__ == "__main__":
    unittest.main()
