"""Comprehensive unit & integration tests for the Indian Income Tax Calculation Module.

Covers:
  - Progressive slab boundaries (Old & New Regimes across FY 2024-25, 2025-26, 2026-27)
  - Section 87A rebates & marginal relief (including exact crossover boundaries)
  - Surcharge brackets, caps (37% Old vs 25% New), and surcharge marginal relief
  - Standard deduction & Chapter VI-A / Sec 24(b) / HRA / 80TTA / 80TTB deductions
  - Input validation (negative values, NaN, Inf, non-numeric strings, bad enums, unknown FY)
  - Statutory rounding under Sections 288A & 288B (ignore paise first, >=5 rounds up)
  - Regime comparison logic (Old wins, New wins, tie) & end-to-end Flask workflow
"""

import tempfile
import unittest
from pathlib import Path

from app import create_app
from services.tax_engine import (
    TaxInputValidationError,
    calculate_hra_exemption,
    calculate_taxes,
    round_to_nearest_10,
    validate_tax_inputs,
)
from services.tax_rules_loader import get_tax_rule, load_all_tax_rules


BASE_DIR = Path(__file__).resolve().parent.parent


class TestStatutoryRounding(unittest.TestCase):
    """Verify Sections 288A & 288B rounding rules from incometaxindia.gov.in."""

    def test_zero_and_negative_return_zero(self):
        self.assertEqual(round_to_nearest_10(0), 0.0)
        self.assertEqual(round_to_nearest_10(-15), 0.0)

    def test_paise_ignored_before_checking_last_digit(self):
        # Official IT Dept style examples:
        # 8,42,344.75 -> drop paise -> 8,42,344 -> last digit 4 -> 8,42,340
        self.assertEqual(round_to_nearest_10(842344.75), 842340.0)
        # 5,61,287.20 -> drop paise -> 5,61,287 -> last digit 7 -> 5,61,290
        self.assertEqual(round_to_nearest_10(561287.20), 561290.0)
        # 1,205.50 -> drop paise -> 1,205 -> last digit 5 -> 1,210
        self.assertEqual(round_to_nearest_10(1205.50), 1210.0)
        # 4.99 -> drop paise -> 4 -> 0
        self.assertEqual(round_to_nearest_10(4.99), 0.0)
        # 5.00 -> drop paise -> 5 -> 10
        self.assertEqual(round_to_nearest_10(5.00), 10.0)

    def test_nan_and_inf_safe(self):
        self.assertEqual(round_to_nearest_10(float("nan")), 0.0)
        self.assertEqual(round_to_nearest_10(float("inf")), 0.0)


class TestInputValidation(unittest.TestCase):
    """Ensure invalid user inputs raise clear validation errors."""

    @classmethod
    def setUpClass(cls):
        cls.rules = load_all_tax_rules(BASE_DIR / "tax_rules")

    def test_rejects_negative_salary_and_deduction(self):
        with self.assertRaises(TaxInputValidationError) as ctx:
            validate_tax_inputs({"basic_salary": -1000, "deduction_80c": -500})
        self.assertEqual(len(ctx.exception.errors), 2)

    def test_rejects_non_numeric_string(self):
        with self.assertRaises(TaxInputValidationError) as ctx:
            validate_tax_inputs({"basic_salary": "ten lakh"})
        self.assertIn("basic_salary", ctx.exception.errors[0])

    def test_rejects_nan_and_infinity(self):
        with self.assertRaises(TaxInputValidationError) as ctx:
            validate_tax_inputs({"business_income": "nan", "fd_interest": "inf"})
        self.assertEqual(len(ctx.exception.errors), 2)

    def test_rejects_invalid_categories(self):
        with self.assertRaises(TaxInputValidationError) as ctx:
            validate_tax_inputs({"age_category": "teen", "employment_type": "freelancer"})
        self.assertEqual(len(ctx.exception.errors), 2)

    def test_rejects_unknown_financial_year(self):
        with self.assertRaises(KeyError):
            get_tax_rule(self.rules, "2099-00")

    def test_accepts_valid_inputs(self):
        cleaned = validate_tax_inputs(
            {
                "basic_salary": "900000",
                "deduction_80c": "150000",
                "age_category": "below_60",
                "employment_type": "private",
            }
        )
        self.assertEqual(cleaned["basic_salary"], 900000.0)
        self.assertEqual(cleaned["deduction_80c"], 150000.0)


class TestTaxEngineRules(unittest.TestCase):
    """Verify calculations against official Indian Income Tax Department rules."""

    @classmethod
    def setUpClass(cls):
        cls.rules = load_all_tax_rules(BASE_DIR / "tax_rules")

    # --- Slab Boundaries & Rebates ---

    def test_old_regime_below_60_rebate_boundary(self):
        """Old Regime below 60: ₹5,00,000 taxable = ₹0 tax; ₹5,00,010 = NO marginal relief."""
        rule = get_tax_rule(self.rules, "2026-27")

        at_5l = calculate_taxes({"business_income": 500000}, rule)["old_regime"]
        self.assertEqual(at_5l["slab_tax"], 12500)
        self.assertEqual(at_5l["rebate_87a"], 12500)
        self.assertEqual(at_5l["total_tax"], 0)

        above_5l = calculate_taxes({"business_income": 500010}, rule)["old_regime"]
        self.assertEqual(above_5l["rebate_87a"], 0)
        self.assertEqual(above_5l["rebate_marginal_relief"], 0)
        # 12,500 + 20% of 10 = 12,502; + 4% cess = 13,002.08 -> Sec 288B rounds to 13,000
        self.assertEqual(above_5l["slab_tax"], 12502)
        self.assertEqual(above_5l["total_tax"], 13000)

    def test_old_regime_senior_and_super_senior_slabs(self):
        """Senior (60-80): ₹3L nil; Super Senior (80+): ₹5L nil."""
        rule = get_tax_rule(self.rules, "2026-27")

        senior = calculate_taxes({"business_income": 500000, "age_category": "60_to_80"}, rule)["old_regime"]
        self.assertEqual(senior["slab_tax"], 10000)
        self.assertEqual(senior["rebate_87a"], 10000)
        self.assertEqual(senior["total_tax"], 0)

        super_sr = calculate_taxes({"business_income": 1000000, "age_category": "above_80"}, rule)["old_regime"]
        # 0–5L nil, 5L–10L @ 20% = ₹1,00,000; + 4% cess = ₹1,04,000
        self.assertEqual(super_sr["slab_tax"], 100000)
        self.assertEqual(super_sr["total_tax"], 104000)

    def test_fy_2024_25_new_regime_slab_and_marginal_relief_boundaries(self):
        """FY 2024-25 New Regime: ₹7.75L salary nil tax; marginal relief at ₹7.1L taxable."""
        rule = get_tax_rule(self.rules, "2024-25")

        nil_res = calculate_taxes({"basic_salary": 775000}, rule)["new_regime"]
        self.assertEqual(nil_res["standard_deduction"], 75000)
        self.assertEqual(nil_res["taxable_income"], 700000)
        self.assertEqual(nil_res["slab_tax"], 20000)
        self.assertEqual(nil_res["rebate_87a"], 20000)
        self.assertEqual(nil_res["total_tax"], 0)

        mr_res = calculate_taxes({"business_income": 710000}, rule)["new_regime"]
        self.assertEqual(mr_res["slab_tax"], 21000)
        self.assertEqual(mr_res["rebate_marginal_relief"], 11000)
        self.assertEqual(mr_res["tax_after_rebate"], 10000)
        self.assertEqual(mr_res["total_tax"], 10400)

    def test_fy_2025_26_and_2026_27_new_regime_12l_and_crossover(self):
        """FY 2025-26/2026-27: ₹12.75L salary nil tax; crossover around ₹12,70,588 taxable."""
        for fy in ("2025-26", "2026-27"):
            rule = get_tax_rule(self.rules, fy)

            nil_res = calculate_taxes({"basic_salary": 1275000}, rule)["new_regime"]
            self.assertEqual(nil_res["taxable_income"], 1200000)
            self.assertEqual(nil_res["slab_tax"], 60000)
            self.assertEqual(nil_res["rebate_87a"], 60000)
            self.assertEqual(nil_res["total_tax"], 0)

            mr_12_1 = calculate_taxes({"basic_salary": 1285000}, rule)["new_regime"]
            self.assertEqual(mr_12_1["taxable_income"], 1210000)
            self.assertEqual(mr_12_1["slab_tax"], 61500)
            self.assertEqual(mr_12_1["rebate_marginal_relief"], 51500)
            self.assertEqual(mr_12_1["tax_after_rebate"], 10000)
            self.assertEqual(mr_12_1["total_tax"], 10400)

            # Just past crossover: ₹12,70,590 taxable -> slab tax ₹70,588.50 < excess ₹70,590 -> relief ₹0
            past_mr = calculate_taxes({"business_income": 1270590}, rule)["new_regime"]
            self.assertEqual(past_mr["rebate_marginal_relief"], 0)
            self.assertAlmostEqual(past_mr["slab_tax"], 70588.50, places=2)

    def test_new_regime_all_seven_slabs_at_30_lakh(self):
        """FY 2026-27 taxable ₹30L hits every slab up to 30% -> ₹4,80,000 + 4% cess = ₹4,99,200."""
        rule = get_tax_rule(self.rules, "2026-27")
        res = calculate_taxes({"business_income": 3000000}, rule)["new_regime"]
        # 0-4L:0, 4-8L:20k, 8-12L:40k, 12-16L:60k, 16-20L:80k, 20-24L:100k, 24-30L:180k = 4,80,000
        self.assertEqual(res["slab_tax"], 480000)
        self.assertEqual(res["cess"], 19200)
        self.assertEqual(res["total_tax"], 499200)

    # --- Surcharge & Marginal Relief ---

    def test_surcharge_marginal_relief_at_50_1_lakh(self):
        """New Regime ₹50.10L taxable: tax+surcharge capped at ₹10,80,000 + ₹10,000 = ₹10,90,000."""
        rule = get_tax_rule(self.rules, "2026-27")
        res = calculate_taxes({"business_income": 5010000}, rule)["new_regime"]
        self.assertEqual(res["surcharge_rate_pct"], 10.0)
        self.assertEqual(res["surcharge_marginal_relief"], 101300)
        self.assertEqual(res["surcharge"], 7000)
        # (10,83,000 + 7,000) = 10,90,000; + 4% cess (43,600) = 11,33,600
        self.assertEqual(res["total_tax"], 1133600)

    def test_surcharge_caps_new_vs_old_above_5_crore(self):
        """Above ₹5 Cr, Old Regime surcharge is 37% while New Regime surcharge is capped at 25%."""
        rule = get_tax_rule(self.rules, "2026-27")
        res = calculate_taxes({"business_income": 60000000}, rule)
        self.assertEqual(res["old_regime"]["surcharge_rate_pct"], 37.0)
        self.assertEqual(res["new_regime"]["surcharge_rate_pct"], 25.0)
        self.assertLess(res["new_regime"]["total_tax"], res["old_regime"]["total_tax"])

    def test_every_new_regime_fy_2026_27_slab_and_surcharge_boundary(self):
        """Exhaustively check every FY 2026-27 New Regime slab & surcharge threshold."""
        rule = get_tax_rule(self.rules, "2026-27")
        # (taxable_income, expected_slab_tax, expected_surcharge_pct, expected_final_tax_after_cess_288b)
        cases = [
            (400000, 0, 0.0, 0),
            (400010, 0.5, 0.0, 0),           # 5% of 10 = 0.5 -> rebate 0.5 -> 0
            (800000, 20000, 0.0, 0),         # rebate 20k -> 0
            (1200000, 60000, 0.0, 0),        # rebate 60k -> 0
            (1210000, 61500, 0.0, 10400),    # marginal relief caps pre-cess at 10k
            (1270590, 70588.5, 0.0, 73410),  # past crossover; +4% cess = 73,412.04 -> 73,410
            (1600000, 120000, 0.0, 124800),
            (2000000, 200000, 0.0, 208000),
            (2400000, 300000, 0.0, 312000),
            (2400010, 300003, 0.0, 312000),  # +4% cess = 312,003.12 -> Sec 288B rounds to 312,000
            (5000000, 1080000, 0.0, 1123200),
            (10000000, 2580000, 10.0, 2951520),
            (20000000, 5580000, 15.0, 6673680),
            (50000000, 14580000, 25.0, 18954000),
            (60000000, 17580000, 25.0, 22854000),
        ]
        for inc, exp_slab, exp_sc_pct, exp_total in cases:
            with self.subTest(taxable_income=inc):
                r = calculate_taxes({"business_income": inc}, rule)["new_regime"]
                self.assertEqual(r["slab_tax"], exp_slab)
                self.assertEqual(r["surcharge_rate_pct"], exp_sc_pct)
                self.assertEqual(r["total_tax"], exp_total)

    def test_every_old_regime_fy_2026_27_slab_and_surcharge_boundary(self):
        """Exhaustively check every Old Regime slab boundary across all 3 age groups."""
        rule = get_tax_rule(self.rules, "2026-27")
        below_60 = [
            (250000, 0, 0.0, 0),
            (500000, 12500, 0.0, 0),
            (500010, 12502, 0.0, 13000),     # NO marginal relief in Old Regime
            (1000000, 112500, 0.0, 117000),
            (1000010, 112503, 0.0, 117000),
            (1500000, 262500, 0.0, 273000),
            (5000000, 1312500, 0.0, 1365000),
            (10000000, 2812500, 10.0, 3217500),
            (20000000, 5812500, 15.0, 6951750),
            (50000000, 14812500, 25.0, 19256250),
            (60000000, 17812500, 37.0, 25379250),
        ]
        for inc, exp_slab, exp_sc_pct, exp_total in below_60:
            with self.subTest(age="below_60", income=inc):
                r = calculate_taxes({"business_income": inc, "age_category": "below_60"}, rule)["old_regime"]
                self.assertEqual(r["slab_tax"], exp_slab)
                self.assertEqual(r["surcharge_rate_pct"], exp_sc_pct)
                self.assertEqual(r["total_tax"], exp_total)

        senior = [
            (300000, 0, 0),
            (500000, 10000, 0),
            (500010, 10002, 10400),
            (1000000, 110000, 114400),
        ]
        for inc, exp_slab, exp_total in senior:
            with self.subTest(age="60_to_80", income=inc):
                r = calculate_taxes({"business_income": inc, "age_category": "60_to_80"}, rule)["old_regime"]
                self.assertEqual(r["slab_tax"], exp_slab)
                self.assertEqual(r["total_tax"], exp_total)

        super_sr = [
            (500000, 0, 0),
            (500010, 2, 0),  # 2.08 rounded under Sec 288B -> 0
            (1000000, 100000, 104000),
            (1200000, 160000, 166400),
        ]
        for inc, exp_slab, exp_total in super_sr:
            with self.subTest(age="above_80", income=inc):
                r = calculate_taxes({"business_income": inc, "age_category": "above_80"}, rule)["old_regime"]
                self.assertEqual(r["slab_tax"], exp_slab)
                self.assertEqual(r["total_tax"], exp_total)

    def test_surcharge_marginal_relief_at_1cr_2cr_5cr(self):
        """Verify marginal relief at every higher surcharge threshold."""
        rule = get_tax_rule(self.rules, "2026-27")
        for inc in (10010000, 20010000, 50010000):
            with self.subTest(threshold_plus_10k=inc):
                old_r = calculate_taxes({"business_income": inc}, rule)["old_regime"]
                self.assertGreater(old_r["surcharge_marginal_relief"], 0)
        for inc in (10010000, 20010000):
            with self.subTest(new_threshold_plus_10k=inc):
                new_r = calculate_taxes({"business_income": inc}, rule)["new_regime"]
                self.assertGreater(new_r["surcharge_marginal_relief"], 0)

    def test_non_resident_does_not_receive_87a_156_rebate(self):
        """Rebate u/s 87A (1961 Act) / Sec 156 (2025 Act) applies ONLY to resident individuals."""
        rule = get_tax_rule(self.rules, "2026-27")
        res = calculate_taxes({"business_income": 1200000}, rule, is_resident=False)
        self.assertEqual(res["new_regime"]["rebate_87a"], 0)
        self.assertEqual(res["new_regime"]["total_tax"], 62400)  # 60,000 + 4% cess
        self.assertIn("Non-Resident", res["residency_basis"])

    def test_loader_rejects_unverified_or_sourceless_rules(self):
        """Ensure unverified FY rule files are NEVER loaded or silently reused."""
        import json
        with tempfile.TemporaryDirectory() as td:
            bad_file = Path(td) / "fy_2099_00.json"
            sample = dict(get_tax_rule(self.rules, "2026-27"))
            sample["financial_year"] = "2099-00"
            sample["verification_status"] = "draft"
            bad_file.write_text(json.dumps(sample), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_all_tax_rules(Path(td))

    # --- Deductions & Exemptions ---

    def test_standard_deduction_capped_at_gross_salary(self):
        """Standard deduction cannot exceed actual gross salary."""
        rule = get_tax_rule(self.rules, "2026-27")
        res = calculate_taxes({"basic_salary": 30000}, rule)
        self.assertEqual(res["old_regime"]["standard_deduction"], 30000)
        self.assertEqual(res["new_regime"]["standard_deduction"], 30000)
        self.assertEqual(res["old_regime"]["taxable_income"], 0)
        self.assertEqual(res["new_regime"]["taxable_income"], 0)

    def test_hra_exemption_metro_vs_non_metro(self):
        metro = calculate_hra_exemption(600000, 300000, 360000, is_metro=True)
        self.assertEqual(metro["exemption"], 300000)

        non_metro = calculate_hra_exemption(600000, 300000, 360000, is_metro=False)
        self.assertEqual(non_metro["exemption"], 240000)

        no_rent = calculate_hra_exemption(600000, 300000, 0, is_metro=True)
        self.assertEqual(no_rent["exemption"], 0)

    def test_deduction_caps_enforced(self):
        """80C capped ₹1.5L, 80CCD(1B) ₹50K, 24(b) ₹2L, Prof Tax ₹2.5K, 80TTA ₹10K, 80TTB ₹50K."""
        rule = get_tax_rule(self.rules, "2026-27")
        res = calculate_taxes(
            {
                "basic_salary": 2000000,
                "professional_tax": 4000,
                "savings_interest": 25000,
                "fd_interest": 40000,
                "rental_income": 100000,  # 30% std ded -> 70,000 net rental
                "deduction_80c": 300000,
                "deduction_80ccd_1b": 100000,
                "home_loan_interest_24b": 350000,
                "deduction_80d_self": 60000,
                "deduction_80d_parents": 80000,
                "parents_senior": True,
                "age_category": "below_60",
            },
            rule,
        )
        old_r = res["old_regime"]
        self.assertEqual(res["net_rental_income"], 70000)
        self.assertEqual(old_r["professional_tax"], 2500)
        # 80C(150k) + 80CCD1B(50k) + 80D self(25k) + 80D parents senior(50k) + 24b(200k) + 80TTA(10k) = 485,000
        self.assertEqual(old_r["chapter_via_deductions"], 485000)

        # Same person as senior citizen gets 80D self ₹50k and 80TTB ₹50k (savings + FD = ₹65k capped at ₹50k)
        res_sr = calculate_taxes(
            {
                "business_income": 1000000,
                "savings_interest": 25000,
                "fd_interest": 40000,
                "deduction_80d_self": 60000,
                "age_category": "60_to_80",
            },
            rule,
        )
        self.assertEqual(res_sr["old_regime"]["chapter_via_deductions"], 100000)

    def test_section_80ccd_2_private_vs_govt_limits(self):
        rule = get_tax_rule(self.rules, "2026-27")
        priv = calculate_taxes(
            {"basic_salary": 1000000, "employer_nps": 140000, "employment_type": "private"},
            rule,
        )
        self.assertEqual(priv["old_regime"]["chapter_via_deductions"], 100000)
        self.assertEqual(priv["new_regime"]["chapter_via_deductions"], 140000)

        govt = calculate_taxes(
            {"basic_salary": 1000000, "employer_nps": 140000, "employment_type": "govt"},
            rule,
        )
        self.assertEqual(govt["old_regime"]["chapter_via_deductions"], 140000)
        self.assertEqual(govt["new_regime"]["chapter_via_deductions"], 140000)

    # --- Comparison Logic ---

    def test_regime_comparison_old_wins_new_wins_and_tie(self):
        rule = get_tax_rule(self.rules, "2026-27")

        # Tie at low income (₹0 tax in both regimes)
        tie = calculate_taxes({"basic_salary": 300000}, rule)
        self.assertEqual(tie["recommended_regime"], "Either Regime (Tie)")
        self.assertEqual(tie["tax_savings"], 0)

        # New Regime wins with no deductions at ₹12L salary
        new_wins = calculate_taxes({"basic_salary": 1200000}, rule)
        self.assertEqual(new_wins["recommended_regime"], "New Regime")
        self.assertEqual(
            new_wins["tax_savings"],
            new_wins["old_regime"]["total_tax"] - new_wins["new_regime"]["total_tax"],
        )

        # Old Regime wins with very heavy deductions & HRA
        old_wins = calculate_taxes(
            {
                "basic_salary": 1200000,
                "hra_received": 480000,
                "special_allowance": 320000,
                "annual_rent_paid": 480000,
                "is_metro": True,
                "deduction_80c": 150000,
                "deduction_80ccd_1b": 50000,
                "deduction_80d_self": 25000,
                "deduction_80d_parents": 50000,
                "parents_senior": True,
                "home_loan_interest_24b": 200000,
                "deduction_80e": 100000,
            },
            rule,
        )
        self.assertEqual(old_wins["recommended_regime"], "Old Regime")
        self.assertGreater(old_wins["tax_savings"], 0)
        self.assertEqual(
            old_wins["tax_savings"],
            old_wins["new_regime"]["total_tax"] - old_wins["old_regime"]["total_tax"],
        )


class TestFlaskAppWorkflow(unittest.TestCase):
    """End-to-end integration tests for auth, calculator, AI explainer, history & PDF."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "test.db"
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE_PATH": db_path,
                "GEMINI_API_KEY": "",
                "SECRET_KEY": "test-secret-key",
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _get_csrf(self, url="/auth/register") -> str:
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        with self.client.session_transaction() as sess:
            return sess["csrf_token"]

    def test_full_user_journey(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

        csrf = self._get_csrf("/auth/register")
        resp = self.client.post(
            "/auth/register",
            data={
                "csrf_token": csrf,
                "full_name": "Test Student",
                "email": "student@example.com",
                "password": "password123",
                "confirm_password": "password123",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Overview Dashboard", resp.data)

        # Negative input is rejected cleanly by backend validation
        csrf = self._get_csrf("/calculator")
        bad = self.client.post(
            "/calculator",
            data={"csrf_token": csrf, "financial_year": "2026-27", "basic_salary": "-5000"},
            follow_redirects=True,
        )
        self.assertEqual(bad.status_code, 200)
        self.assertIn(b"cannot be negative", bad.data)

        # Valid calculation succeeds
        resp = self.client.post(
            "/calculator",
            data={
                "csrf_token": csrf,
                "label": "Campus Placement CTC",
                "financial_year": "2026-27",
                "age_category": "below_60",
                "employment_type": "private",
                "basic_salary": "900000",
                "hra_received": "360000",
                "special_allowance": "240000",
                "annual_rent_paid": "240000",
                "is_metro": "on",
                "deduction_80c": "150000",
                "deduction_80d_self": "25000",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Regime Comparison Report", resp.data)

        resp = self.client.get("/history")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Campus Placement CTC", resp.data)

        self.assertEqual(self.client.get("/recommendations").status_code, 200)
        self.assertEqual(self.client.get("/rules").status_code, 200)

        resp = self.client.post(
            "/ai/explain",
            json={"question": "Why is this regime better?", "calculation_id": 1},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Offline Rule-Based Tax Assistant", resp.get_json()["provider"])

        resp = self.client.get("/reports/1/pdf")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.mimetype, "application/pdf")
        self.assertTrue(resp.data.startswith(b"%PDF"))

        resp = self.client.post("/history/1/delete", data={"csrf_token": csrf}, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"No calculations found for this filter", resp.data)
        self.assertIn(b"DELETED", resp.data)

        resp = self.client.post("/auth/logout", data={"csrf_token": csrf}, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Welcome Back", resp.data)


if __name__ == "__main__":
    unittest.main()
