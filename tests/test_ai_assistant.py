"""Unit & integration tests for the 100% offline rule-based Tax Explanation Assistant.

Proves zero external API / internet dependency and verifies explanations for:
  - Old vs New Tax Regime
  - Sections 80C, 80D, 80CCD(2), 87A rebate / marginal relief / 4% cess, and HRA
  - Saved user calculation context & suggested-question buttons
  - Clear error messages for missing/invalid/unavailable info & unrecognized questions
"""

import ast
import tempfile
import unittest
from pathlib import Path

from app import create_app
from services.ai_assistant import PROVIDER_NAME, SUGGESTED_QUESTIONS, explain_tax_offline


REPO_ROOT = Path(__file__).resolve().parent.parent


class TestOfflineTaxAssistant(unittest.TestCase):
    """Verify the assistant works 100% offline with zero external API dependencies."""

    def test_no_external_api_or_requests_import_in_assistant(self):
        """Ensure services/ai_assistant.py never imports requests, urllib, or Gemini SDKs."""
        source = (REPO_ROOT / "services" / "ai_assistant.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])

        for forbidden in ("requests", "urllib", "httpx", "google", "openai", "socket"):
            self.assertNotIn(forbidden, imported)

    def test_general_explanations_without_saved_calculation(self):
        """Every required section explains clearly even before any calculation is saved."""
        cases = [
            ("Explain Old vs New Tax Regime", "New Tax Regime"),
            ("Explain Section 80C", "₹1,50,000"),
            ("Explain Section 80D", "Health Insurance"),
            ("Explain Section 80CCD(2)", "BOTH Old and New"),
            ("Explain Section 87A rebate", "RESIDENT"),
            ("Explain HRA exemption", "LOWEST of these three"),
            ("Give me a tax summary", "No saved tax calculation is selected"),
            ("How can I save tax?", "No saved tax calculation is selected"),
        ]
        for question, expected in cases:
            with self.subTest(question=question):
                res = explain_tax_offline(question, calculation=None)
                self.assertEqual(res["provider"], PROVIDER_NAME)
                self.assertIn(expected, res["answer"])

    def test_unrecognized_and_empty_questions_give_clear_honest_messages(self):
        empty = explain_tax_offline("   ")
        self.assertIn("Please type a tax question", empty["answer"])

        unknown = explain_tax_offline("What is the weather in Mumbai today?")
        self.assertIn("couldn't match", unknown["answer"].lower())
        self.assertIn("80C", unknown["answer"])

    def test_all_suggested_questions_and_errors_with_saved_calculation(self):
        """Test every suggested-question button end-to-end via Flask with saved SQLite data."""
        with tempfile.TemporaryDirectory() as d:
            app = create_app(
                {
                    "TESTING": True,
                    "DATABASE_PATH": Path(d) / "offline_ai.db",
                    "SECRET_KEY": "test-secret",
                }
            )
            client = app.test_client()

            # Logged-out POST returns JSON 401
            r401 = client.post("/ai/explain", json={"question": "Hello"})
            self.assertEqual(r401.status_code, 401)
            self.assertEqual(r401.mimetype, "application/json")

            # Register & save a realistic calculation
            client.get("/auth/register")
            with client.session_transaction() as sess:
                csrf = sess["csrf_token"]
            client.post(
                "/auth/register",
                data={
                    "csrf_token": csrf,
                    "full_name": "Offline Tester",
                    "email": "offline@example.com",
                    "password": "password123",
                    "confirm_password": "password123",
                },
                follow_redirects=True,
            )
            with client.session_transaction() as sess:
                csrf = sess["csrf_token"]
            client.post(
                "/calculator",
                data={
                    "csrf_token": csrf,
                    "label": "FY27 Offline Test Plan",
                    "financial_year": "2026-27",
                    "age_category": "below_60",
                    "employment_type": "private",
                    "basic_salary": "900000",
                    "hra_received": "360000",
                    "special_allowance": "240000",
                    "annual_rent_paid": "300000",
                    "is_metro": "on",
                    "deduction_80c": "120000",
                    "deduction_80d_self": "20000",
                    "deduction_80d_parents": "25000",
                    "employer_nps": "50000",
                },
                follow_redirects=True,
            )

            # Page loads with all suggested-question buttons
            page = client.get("/ai/?calc_id=1")
            self.assertEqual(page.status_code, 200)
            self.assertIn(b"Offline Rule-Based Assistant", page.data)
            for sq in SUGGESTED_QUESTIONS:
                self.assertIn(sq["label"].encode("utf-8"), page.data)

            # CSRF failure returns JSON 403
            r403 = client.post("/ai/explain", json={"question": "80C"})
            self.assertEqual(r403.status_code, 403)
            self.assertEqual(r403.mimetype, "application/json")

            # Unavailable calculation ID returns JSON 404
            r404 = client.post(
                "/ai/explain",
                json={"question": "Explain my tax", "calculation_id": "9999"},
                headers={"X-CSRF-Token": csrf},
            )
            self.assertEqual(r404.status_code, 404)
            self.assertIn("unavailable", r404.get_json()["error"].lower())

            # Empty question returns JSON 400
            r400 = client.post(
                "/ai/explain",
                json={"question": "  ", "calculation_id": "1"},
                headers={"X-CSRF-Token": csrf},
            )
            self.assertEqual(r400.status_code, 400)

            # Every suggested question returns personalized saved data
            for sq in SUGGESTED_QUESTIONS:
                with self.subTest(button=sq["label"]):
                    rr = client.post(
                        "/ai/explain",
                        json={"question": sq["prompt"], "calculation_id": "1"},
                        headers={"X-CSRF-Token": csrf},
                    )
                    self.assertEqual(rr.status_code, 200)
                    self.assertEqual(rr.mimetype, "application/json")
                    body = rr.get_json()
                    self.assertEqual(body["provider"], PROVIDER_NAME)
                    self.assertIn("no internet required", body["notice"].lower())
                    self.assertIn("₹", body["answer"])

            # Verify personalized figures specifically appear
            r_80c = client.post(
                "/ai/explain",
                json={"question": "Explain Section 80C", "calculation_id": "1"},
                headers={"X-CSRF-Token": csrf},
            ).get_json()["answer"]
            self.assertIn("₹1,20,000", r_80c)
            self.assertIn("₹30,000", r_80c)  # unused 80C room

            r_hra = client.post(
                "/ai/explain",
                json={"question": "Explain HRA", "calculation_id": "1"},
                headers={"X-CSRF-Token": csrf},
            ).get_json()["answer"]
            self.assertIn("₹3,60,000", r_hra)
            self.assertIn("₹2,10,000", r_hra)  # 300k - 10% of 900k = 210k


if __name__ == "__main__":
    unittest.main()
