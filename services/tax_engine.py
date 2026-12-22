"""Pure deterministic Indian Income Tax calculation engine (Old vs New Regime).

IMPORTANT DESIGN PRINCIPLE:
This module contains ZERO AI/LLM calls. Every rupee computed here comes
strictly from official slab formulas and the configurable JSON rule files
under `tax_rules/`. The AI Assistant only explains the output of this module.
"""

from decimal import Decimal, InvalidOperation, ROUND_DOWN
import math
from typing import Any


class TaxInputValidationError(ValueError):
    """Raised when user-supplied tax calculator inputs fail validation."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


MONETARY_FIELDS = (
    "basic_salary",
    "da_salary",
    "hra_received",
    "special_allowance",
    "bonus_other_salary",
    "annual_rent_paid",
    "professional_tax",
    "business_income",
    "rental_income",
    "savings_interest",
    "fd_interest",
    "other_income",
    "deduction_80c",
    "deduction_80ccd_1b",
    "employer_nps",
    "deduction_80d_self",
    "deduction_80d_parents",
    "home_loan_interest_24b",
    "deduction_80e",
    "deduction_80g",
)


def round_to_nearest_10(amount: float) -> float:
    """Round income/tax to the nearest ₹10 per statutory Sections 288A and 288B.

    Statutory rule (Income Tax Department):
      1. Ignore any paise (drop the fractional part completely).
      2. If the last digit of the whole-rupee amount is 5 or more, round UP
         to the next multiple of 10; otherwise round DOWN to the lower multiple.
    """
    if amount <= 0 or math.isnan(amount) or math.isinf(amount):
        return 0.0
    try:
        dec = Decimal(str(amount)).quantize(Decimal("1"), rounding=ROUND_DOWN)
    except InvalidOperation:
        return 0.0
    whole_rupees = int(dec)
    remainder = whole_rupees % 10
    if remainder >= 5:
        return float(whole_rupees + (10 - remainder))
    return float(whole_rupees - remainder)


def _safe_float(value: Any) -> float:
    """Convert form input safely to a non-negative finite float."""
    if value is None or value == "":
        return 0.0
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(num) or math.isinf(num):
        return 0.0
    return max(0.0, num)


def validate_tax_inputs(raw: dict[str, Any]) -> dict[str, Any]:
    """Strictly validate inputs and raise TaxInputValidationError on bad values.

    Use this before calling `calculate_taxes()` when handling user input so
    negative amounts, NaN/Inf, invalid strings, or bad enum values are rejected
    with clear, beginner-friendly error messages.
    """
    errors: list[str] = []

    age_category = str(raw.get("age_category", "below_60"))
    if age_category not in ("below_60", "60_to_80", "above_80"):
        errors.append(
            f"Invalid age category '{age_category}'. Allowed: below_60, 60_to_80, above_80."
        )

    employment_type = str(raw.get("employment_type", "private"))
    if employment_type not in ("private", "govt"):
        errors.append(
            f"Invalid employment type '{employment_type}'. Allowed: private, govt."
        )

    for field in MONETARY_FIELDS:
        if field not in raw or raw[field] is None or raw[field] == "":
            continue
        try:
            num = float(raw[field])
        except (TypeError, ValueError):
            errors.append(f"'{field}' must be a valid number (got {raw[field]!r}).")
            continue
        if math.isnan(num) or math.isinf(num):
            errors.append(f"'{field}' must be a finite number.")
        elif num < 0:
            errors.append(f"'{field}' cannot be negative (got {num}).")

    if errors:
        raise TaxInputValidationError(errors)

    return normalize_inputs(raw)


def calculate_hra_exemption(
    basic_plus_da: float,
    hra_received: float,
    annual_rent_paid: float,
    is_metro: bool,
) -> dict[str, float]:
    """Calculate HRA exemption under Section 10(13A) (Old Regime only).

    Exemption is the MINIMUM of:
      1. Actual HRA received
      2. Rent paid minus 10% of (Basic + DA)
      3. 50% of (Basic + DA) for metro cities, 40% for non-metro cities
    """
    if basic_plus_da <= 0 or hra_received <= 0 or annual_rent_paid <= 0:
        return {
            "actual_hra": round(hra_received, 2),
            "rent_minus_10_pct": 0.0,
            "percent_of_salary": 0.0,
            "exemption": 0.0,
        }

    rent_minus_10 = max(0.0, annual_rent_paid - (0.10 * basic_plus_da))
    pct_limit = (0.50 if is_metro else 0.40) * basic_plus_da
    exemption = min(hra_received, rent_minus_10, pct_limit)

    return {
        "actual_hra": round(hra_received, 2),
        "rent_minus_10_pct": round(rent_minus_10, 2),
        "percent_of_salary": round(pct_limit, 2),
        "exemption": round(exemption, 2),
    }


def _compute_slab_tax(
    taxable_income: float, slabs: list[dict[str, Any]]
) -> tuple[float, list[dict[str, Any]]]:
    """Compute tax slab-by-slab and return (total_slab_tax, breakdown_list)."""
    total_tax = 0.0
    breakdown: list[dict[str, Any]] = []

    for slab in slabs:
        lower = float(slab["min"])
        upper = float(slab["max"]) if slab["max"] is not None else None
        rate = float(slab["rate"])

        if taxable_income <= lower:
            taxable_in_slab = 0.0
        elif upper is None:
            taxable_in_slab = taxable_income - lower
        else:
            taxable_in_slab = min(taxable_income, upper) - lower

        tax_in_slab = taxable_in_slab * rate
        total_tax += tax_in_slab

        label = (
            f"Above ₹{int(lower):,}"
            if upper is None
            else f"₹{int(lower):,} – ₹{int(upper):,}"
        )
        breakdown.append(
            {
                "label": label,
                "min": lower,
                "max": upper,
                "rate_pct": round(rate * 100, 1),
                "taxable_amount": round(taxable_in_slab, 2),
                "tax": round(tax_in_slab, 2),
            }
        )

    return round(total_tax, 2), breakdown


def _find_surcharge_rate(
    taxable_income: float, surcharge_slabs: list[dict[str, Any]]
) -> tuple[float, float]:
    """Return (surcharge_rate, threshold_crossed) for a given taxable income."""
    rate = 0.0
    threshold = 0.0
    for bracket in surcharge_slabs:
        lower = float(bracket["min"])
        upper = float(bracket["max"]) if bracket["max"] is not None else None
        if taxable_income > lower and (upper is None or taxable_income <= upper):
            rate = float(bracket["rate"])
            threshold = lower
            break
    return rate, threshold


def _compute_surcharge_with_marginal_relief(
    taxable_income: float,
    tax_after_rebate: float,
    slabs: list[dict[str, Any]],
    surcharge_slabs: list[dict[str, Any]],
) -> tuple[float, float, float]:
    """Calculate surcharge and marginal relief across threshold jumps.

    Returns (surcharge_rate_pct, surcharge_amount, surcharge_marginal_relief).
    """
    if tax_after_rebate <= 0:
        return 0.0, 0.0, 0.0

    rate, threshold = _find_surcharge_rate(taxable_income, surcharge_slabs)
    if rate <= 0 or threshold <= 0:
        return 0.0, 0.0, 0.0

    raw_surcharge = tax_after_rebate * rate
    tax_with_surcharge = tax_after_rebate + raw_surcharge

    # Compute tax + surcharge right at the threshold to apply marginal relief.
    tax_at_threshold, _ = _compute_slab_tax(threshold, slabs)
    prev_rate, _ = _find_surcharge_rate(threshold, surcharge_slabs)
    total_at_threshold = tax_at_threshold * (1.0 + prev_rate)

    max_allowed_tax = total_at_threshold + (taxable_income - threshold)
    marginal_relief = max(0.0, tax_with_surcharge - max_allowed_tax)
    final_surcharge = max(0.0, raw_surcharge - marginal_relief)

    return round(rate * 100, 1), round(final_surcharge, 2), round(marginal_relief, 2)


def _apply_rebate_87a(
    taxable_income: float,
    slab_tax: float,
    rebate_config: dict[str, Any],
    is_resident: bool = True,
) -> tuple[float, float]:
    """Apply Section 87A rebate and optional marginal relief just above the limit.

    Returns (rebate_87a, rebate_marginal_relief).
    """
    if not is_resident or slab_tax <= 0:
        return 0.0, 0.0

    limit = float(rebate_config["income_limit"])
    max_rebate = float(rebate_config["max_rebate"])
    allow_marginal = bool(rebate_config.get("marginal_relief", False))

    if taxable_income <= limit:
        rebate = min(slab_tax, max_rebate)
        return round(rebate, 2), 0.0

    if allow_marginal:
        excess_income = taxable_income - limit
        if slab_tax > excess_income:
            relief = slab_tax - excess_income
            return 0.0, round(relief, 2)

    return 0.0, 0.0


def normalize_inputs(raw: dict[str, Any]) -> dict[str, Any]:
    """Sanitize and normalize user form inputs into clean typed values."""
    age_category = str(raw.get("age_category", "below_60"))
    if age_category not in ("below_60", "60_to_80", "above_80"):
        age_category = "below_60"

    employment_type = str(raw.get("employment_type", "private"))
    if employment_type not in ("private", "govt"):
        employment_type = "private"

    return {
        "label": str(raw.get("label", "")).strip()[:80],
        "financial_year": str(raw.get("financial_year", "")).strip(),
        "age_category": age_category,
        "employment_type": employment_type,
        "is_metro": bool(raw.get("is_metro", False)),
        "parents_senior": bool(raw.get("parents_senior", False)),
        # Salary components
        "basic_salary": _safe_float(raw.get("basic_salary")),
        "da_salary": _safe_float(raw.get("da_salary")),
        "hra_received": _safe_float(raw.get("hra_received")),
        "special_allowance": _safe_float(raw.get("special_allowance")),
        "bonus_other_salary": _safe_float(raw.get("bonus_other_salary")),
        "annual_rent_paid": _safe_float(raw.get("annual_rent_paid")),
        "professional_tax": _safe_float(raw.get("professional_tax")),
        # Other income heads
        "business_income": _safe_float(raw.get("business_income")),
        "rental_income": _safe_float(raw.get("rental_income")),
        "savings_interest": _safe_float(raw.get("savings_interest")),
        "fd_interest": _safe_float(raw.get("fd_interest")),
        "other_income": _safe_float(raw.get("other_income")),
        # Deductions (Chapter VI-A & Sec 24(b))
        "deduction_80c": _safe_float(raw.get("deduction_80c")),
        "deduction_80ccd_1b": _safe_float(raw.get("deduction_80ccd_1b")),
        "employer_nps": _safe_float(raw.get("employer_nps")),
        "deduction_80d_self": _safe_float(raw.get("deduction_80d_self")),
        "deduction_80d_parents": _safe_float(raw.get("deduction_80d_parents")),
        "home_loan_interest_24b": _safe_float(raw.get("home_loan_interest_24b")),
        "deduction_80e": _safe_float(raw.get("deduction_80e")),
        "deduction_80g": _safe_float(raw.get("deduction_80g")),
    }


def _evaluate_regime(
    regime_name: str,
    regime_cfg: dict[str, Any],
    slabs: list[dict[str, Any]],
    gross_salary: float,
    non_salary_income: float,
    deduction_items: list[dict[str, Any]],
    exemptions_total: float,
    cess_rate: float,
    is_resident: bool = True,
) -> dict[str, Any]:
    """Run the full calculation pipeline for either Old or New tax regime."""
    standard_deduction = min(gross_salary, float(regime_cfg["standard_deduction"]))
    total_salary_exemptions = standard_deduction + exemptions_total
    net_salary = max(0.0, gross_salary - total_salary_exemptions)

    gross_after_salary_exemptions = net_salary + non_salary_income
    chapter_via_total = sum(item["allowed"] for item in deduction_items)

    raw_taxable = max(0.0, gross_after_salary_exemptions - chapter_via_total)
    taxable_income = round_to_nearest_10(raw_taxable)

    slab_tax, slab_breakdown = _compute_slab_tax(taxable_income, slabs)
    rebate_87a, rebate_marginal_relief = _apply_rebate_87a(
        taxable_income, slab_tax, regime_cfg["rebate_87a"], is_resident=is_resident
    )
    tax_after_rebate = max(0.0, slab_tax - rebate_87a - rebate_marginal_relief)

    surcharge_rate_pct, surcharge, surcharge_marginal_relief = (
        _compute_surcharge_with_marginal_relief(
            taxable_income, tax_after_rebate, slabs, regime_cfg["surcharge"]
        )
    )
    tax_plus_surcharge = tax_after_rebate + surcharge
    cess = round(tax_plus_surcharge * cess_rate, 2)
    total_tax = round_to_nearest_10(tax_plus_surcharge + cess)

    gross_total_income = gross_salary + non_salary_income
    effective_rate = (
        round((total_tax / gross_total_income) * 100, 2)
        if gross_total_income > 0
        else 0.0
    )

    return {
        "regime_key": regime_name,
        "label": regime_cfg["label"],
        "gross_salary": round(gross_salary, 2),
        "non_salary_income": round(non_salary_income, 2),
        "gross_total_income": round(gross_total_income, 2),
        "standard_deduction": round(standard_deduction, 2),
        "salary_exemptions": round(exemptions_total, 2),
        "chapter_via_deductions": round(chapter_via_total, 2),
        "total_deductions": round(standard_deduction + exemptions_total + chapter_via_total, 2),
        "deduction_items": deduction_items,
        "taxable_income": round(taxable_income, 2),
        "slab_tax": round(slab_tax, 2),
        "rebate_87a": round(rebate_87a, 2),
        "rebate_marginal_relief": round(rebate_marginal_relief, 2),
        "tax_after_rebate": round(tax_after_rebate, 2),
        "surcharge_rate_pct": surcharge_rate_pct,
        "surcharge": round(surcharge, 2),
        "surcharge_marginal_relief": round(surcharge_marginal_relief, 2),
        "cess_rate_pct": round(cess_rate * 100, 1),
        "cess": round(cess, 2),
        "total_tax": round(total_tax, 2),
        "effective_tax_rate": effective_rate,
        "net_income_after_tax": round(max(0.0, gross_total_income - total_tax), 2),
        "monthly_tax": round(total_tax / 12.0, 2),
        "slab_breakdown": slab_breakdown,
    }


def calculate_taxes(
    raw_inputs: dict[str, Any],
    rule: dict[str, Any],
    is_resident: bool = True,
) -> dict[str, Any]:
    """Compute Old vs New Regime income tax comparison from normalized inputs."""
    data = normalize_inputs(raw_inputs)
    limits = rule["deduction_limits"]
    cess_rate = float(rule["cess_rate"])

    basic_plus_da = data["basic_salary"] + data["da_salary"]
    gross_salary = (
        data["basic_salary"]
        + data["da_salary"]
        + data["hra_received"]
        + data["special_allowance"]
        + data["bonus_other_salary"]
    )

    # Rental income receives a standard 30% maintenance deduction under Sec 24(a)
    net_rental_income = data["rental_income"] * 0.70
    non_salary_income = (
        data["business_income"]
        + net_rental_income
        + data["savings_interest"]
        + data["fd_interest"]
        + data["other_income"]
    )
    gross_total_income = gross_salary + non_salary_income

    # HRA Exemption (Old Regime only)
    hra_details = calculate_hra_exemption(
        basic_plus_da=basic_plus_da,
        hra_received=data["hra_received"],
        annual_rent_paid=data["annual_rent_paid"],
        is_metro=data["is_metro"],
    )

    # Professional Tax (Old Regime only, capped at ₹2,500)
    prof_tax_allowed = min(
        data["professional_tax"],
        float(limits["professional_tax_max"]),
        gross_salary,
    )

    # Home Loan Interest Sec 24(b) (Old Regime only for self-occupied property)
    sec_24b_allowed = min(
        data["home_loan_interest_24b"],
        float(limits["section_24b_self_occupied"]),
    )

    # Section 80C
    sec_80c_allowed = min(data["deduction_80c"], float(limits["section_80c"]))

    # Section 80CCD(1B) - Additional NPS
    sec_80ccd_1b_allowed = min(
        data["deduction_80ccd_1b"], float(limits["section_80ccd_1b"])
    )

    # Section 80CCD(2) - Employer NPS (allowed in BOTH regimes with different % limits)
    nps_base = basic_plus_da
    old_nps_pct = float(
        limits["nps_80ccd_2_old_govt_pct"]
        if data["employment_type"] == "govt"
        else limits["nps_80ccd_2_old_private_pct"]
    )
    new_nps_pct = float(
        limits["nps_80ccd_2_new_govt_pct"]
        if data["employment_type"] == "govt"
        else limits["nps_80ccd_2_new_private_pct"]
    )
    old_80ccd_2_cap = min(nps_base * old_nps_pct, float(limits["employer_pf_nps_combined_cap"]))
    new_80ccd_2_cap = min(nps_base * new_nps_pct, float(limits["employer_pf_nps_combined_cap"]))
    old_80ccd_2_allowed = min(data["employer_nps"], old_80ccd_2_cap)
    new_80ccd_2_allowed = min(data["employer_nps"], new_80ccd_2_cap)

    # Section 80D - Health Insurance
    is_self_senior = data["age_category"] in ("60_to_80", "above_80")
    cap_80d_self = float(
        limits["section_80d_self_senior"]
        if is_self_senior
        else limits["section_80d_self_normal"]
    )
    cap_80d_parents = float(
        limits["section_80d_parents_senior"]
        if data["parents_senior"]
        else limits["section_80d_parents_normal"]
    )
    sec_80d_self_allowed = min(data["deduction_80d_self"], cap_80d_self)
    sec_80d_parents_allowed = min(data["deduction_80d_parents"], cap_80d_parents)

    # Section 80TTA (below 60, savings only) or 80TTB (senior, savings + FD)
    if is_self_senior:
        interest_eligible = data["savings_interest"] + data["fd_interest"]
        interest_cap = float(limits["section_80ttb"])
        interest_section = "Sec 80TTB (Senior Deposit Interest)"
    else:
        interest_eligible = data["savings_interest"]
        interest_cap = float(limits["section_80tta"])
        interest_section = "Sec 80TTA (Savings Interest)"
    interest_deduction_allowed = min(interest_eligible, interest_cap)

    old_deduction_items = [
        {"section": "Sec 80C (PF, PPF, ELSS, LIC)", "claimed": round(data["deduction_80c"], 2), "limit": limits["section_80c"], "allowed": round(sec_80c_allowed, 2)},
        {"section": "Sec 80CCD(1B) (Self NPS)", "claimed": round(data["deduction_80ccd_1b"], 2), "limit": limits["section_80ccd_1b"], "allowed": round(sec_80ccd_1b_allowed, 2)},
        {"section": f"Sec 80CCD(2) (Employer NPS, {int(old_nps_pct*100)}%)", "claimed": round(data["employer_nps"], 2), "limit": round(old_80ccd_2_cap, 2), "allowed": round(old_80ccd_2_allowed, 2)},
        {"section": "Sec 80D (Health Ins. - Self/Family)", "claimed": round(data["deduction_80d_self"], 2), "limit": cap_80d_self, "allowed": round(sec_80d_self_allowed, 2)},
        {"section": "Sec 80D (Health Ins. - Parents)", "claimed": round(data["deduction_80d_parents"], 2), "limit": cap_80d_parents, "allowed": round(sec_80d_parents_allowed, 2)},
        {"section": "Sec 24(b) (Home Loan Interest)", "claimed": round(data["home_loan_interest_24b"], 2), "limit": limits["section_24b_self_occupied"], "allowed": round(sec_24b_allowed, 2)},
        {"section": "Sec 80E (Education Loan Interest)", "claimed": round(data["deduction_80e"], 2), "limit": None, "allowed": round(data["deduction_80e"], 2)},
        {"section": "Sec 80G (Eligible Donations)", "claimed": round(data["deduction_80g"], 2), "limit": None, "allowed": round(data["deduction_80g"], 2)},
        {"section": interest_section, "claimed": round(interest_eligible, 2), "limit": interest_cap, "allowed": round(interest_deduction_allowed, 2)},
    ]

    new_deduction_items = [
        {"section": f"Sec 80CCD(2) (Employer NPS, {int(new_nps_pct*100)}%)", "claimed": round(data["employer_nps"], 2), "limit": round(new_80ccd_2_cap, 2), "allowed": round(new_80ccd_2_allowed, 2)},
    ]

    old_slabs = rule["old_regime"]["slabs"][data["age_category"]]
    new_slabs = rule["new_regime"]["slabs"]["all"]

    old_result = _evaluate_regime(
        regime_name="old",
        regime_cfg=rule["old_regime"],
        slabs=old_slabs,
        gross_salary=gross_salary,
        non_salary_income=non_salary_income,
        deduction_items=old_deduction_items,
        exemptions_total=hra_details["exemption"] + prof_tax_allowed,
        cess_rate=cess_rate,
        is_resident=is_resident,
    )
    old_result["hra_details"] = hra_details
    old_result["professional_tax"] = round(prof_tax_allowed, 2)

    new_result = _evaluate_regime(
        regime_name="new",
        regime_cfg=rule["new_regime"],
        slabs=new_slabs,
        gross_salary=gross_salary,
        non_salary_income=non_salary_income,
        deduction_items=new_deduction_items,
        exemptions_total=0.0,
        cess_rate=cess_rate,
        is_resident=is_resident,
    )

    old_tax = old_result["total_tax"]
    new_tax = new_result["total_tax"]

    if new_tax < old_tax:
        recommended = "New Regime"
        savings = round(old_tax - new_tax, 2)
    elif old_tax < new_tax:
        recommended = "Old Regime"
        savings = round(new_tax - old_tax, 2)
    else:
        recommended = "Either Regime (Tie)"
        savings = 0.0

    return {
        "financial_year": rule["financial_year"],
        "assessment_year": rule["assessment_year"],
        "display_name": rule["display_name"],
        "gross_salary": round(gross_salary, 2),
        "net_rental_income": round(net_rental_income, 2),
        "non_salary_income": round(non_salary_income, 2),
        "gross_total_income": round(gross_total_income, 2),
        "old_regime": old_result,
        "new_regime": new_result,
        "recommended_regime": recommended,
        "tax_savings": savings,
        "income_breakdown": {
            "Basic + DA": round(basic_plus_da, 2),
            "HRA Received": round(data["hra_received"], 2),
            "Special Allowance": round(data["special_allowance"], 2),
            "Bonus / Other Salary": round(data["bonus_other_salary"], 2),
            "Business / Freelance": round(data["business_income"], 2),
            "Rental Income (Net)": round(net_rental_income, 2),
            "Interest Income": round(data["savings_interest"] + data["fd_interest"], 2),
            "Other Income": round(data["other_income"], 2),
        },
        "effective_notes": rule.get("effective_notes", ""),
        "official_sources": rule.get("official_sources", []),
        "legal_framework": rule.get("legal_framework", ""),
        "section_references": rule.get("section_references", {}),
        "verification_status": rule.get("verification_status", "verified"),
        "verified_date": rule.get("verified_date", ""),
        "residency_basis": "Resident Individual" if is_resident else "Non-Resident Individual (No Sec 87A/156 rebate)",
        "deduction_limits_used": limits,
    }
