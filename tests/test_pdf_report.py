"""Unit & security tests for ReportLab PDF generation and authorized downloads."""

import tempfile
import unittest
from pathlib import Path

from app import create_app
from services.pdf_report import generate_tax_pdf
from services.recommender import generate_recommendations
from services.tax_engine import calculate_taxes
from services.tax_rules_loader import get_tax_rule, load_all_tax_rules


BASE_DIR = Path(__file__).resolve().parent.parent


class TestPDFReportGeneration(unittest.TestCase):
    """Verify PDF validity, XML escaping safety, auth protection, and user isolation."""

    @classmethod
    def setUpClass(cls):
        cls.rules = load_all_tax_rules(BASE_DIR / "tax_rules")

    def test_generate_pdf_handles_special_xml_chars_safely(self):
        """User names, emails, labels, and AI notes with '& < >' must never break ReportLab."""
        rule = get_tax_rule(self.rules, "2026-27")
        inputs = {
            "label": "R&D Bonus <2026> Plan",
            "basic_salary": 1100000,
            "hra_received": 300000,
            "annual_rent_paid": 240000,
            "is_metro": True,
            "professional_tax": 2400,
            "deduction_80c": 150000,
            "employer_nps": 50000,
            "deduction_80d_self": 25000,
        }
        results = calculate_taxes(inputs, rule)
        recs = generate_recommendations(inputs, results, rule)
        calc = {
            "id": 7,
            "label": inputs["label"],
            "financial_year": "2026-27",
            "results": results,
            "recommendations": recs,
        }
        user = {"full_name": "A & B <Test>", "email": "ab@example.com"}
        ai_note = {"provider": "Gemini", "answer": "Tax < Rs. 1,00,000 & savings > 0"}

        pdf_buf = generate_tax_pdf(user, calc, ai_note)
        pdf_bytes = pdf_buf.getvalue()
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 2500)

    def test_pdf_download_requires_auth_and_enforces_ownership(self):
        with tempfile.TemporaryDirectory() as d:
            app = create_app(
                {
                    "TESTING": True,
                    "DATABASE_PATH": Path(d) / "pdf_test.db",
                    "GEMINI_API_KEY": "",
                    "SECRET_KEY": "test-secret",
                }
            )
            client = app.test_client()

            # Unauthenticated request redirects to login
            unauth = client.get("/reports/1/pdf")
            self.assertEqual(unauth.status_code, 302)
            self.assertIn("/auth/login", unauth.headers["Location"])

            # User A registers and creates a calculation
            client.get("/auth/register")
            with client.session_transaction() as s:
                csrf = s["csrf_token"]
            client.post(
                "/auth/register",
                data={
                    "csrf_token": csrf,
                    "full_name": "Owner User",
                    "email": "owner@example.com",
                    "password": "password123",
                    "confirm_password": "password123",
                },
                follow_redirects=True,
            )
            with client.session_transaction() as s:
                csrf = s["csrf_token"]
            client.post(
                "/calculator",
                data={
                    "csrf_token": csrf,
                    "label": "Owner FY27 Plan",
                    "financial_year": "2026-27",
                    "basic_salary": "1400000",
                    "hra_received": "300000",
                    "annual_rent_paid": "240000",
                    "is_metro": "on",
                    "deduction_80c": "150000",
                },
                follow_redirects=True,
            )

            # Owner can download their own PDF with attachment header
            ok = client.get("/reports/1/pdf")
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.mimetype, "application/pdf")
            self.assertIn("attachment;", ok.headers.get("Content-Disposition", ""))
            self.assertIn("Tax_Report_FY_2026-27_1.pdf", ok.headers.get("Content-Disposition", ""))
            self.assertTrue(ok.data.startswith(b"%PDF"))

            # Logout and register User B
            client.post("/auth/logout", data={"csrf_token": csrf}, follow_redirects=True)
            client.get("/auth/register")
            with client.session_transaction() as s:
                csrf_b = s["csrf_token"]
            client.post(
                "/auth/register",
                data={
                    "csrf_token": csrf_b,
                    "full_name": "Other User",
                    "email": "other@example.com",
                    "password": "password123",
                    "confirm_password": "password123",
                },
                follow_redirects=True,
            )

            # User B CANNOT download User A's PDF
            blocked = client.get("/reports/1/pdf")
            self.assertEqual(blocked.status_code, 302)
            self.assertNotEqual(blocked.mimetype, "application/pdf")


if __name__ == "__main__":
    unittest.main()
