"""Rule-based tax-saving recommendation engine (purely deterministic).

Each recommendation is calculated by actually running the deterministic tax
engine with the hypothetical extra deduction to estimate real rupee savings.
"""

from typing import Any

from services.tax_engine import calculate_taxes, normalize_inputs


def _simulate_extra_deduction(
    base_inputs: dict[str, Any],
    rule: dict[str, Any],
    field: str,
    new_value: float,
    regime_key: str,
) -> float:
    """Measure exact tax reduction achieved by updating a single input field."""
    base_result = calculate_taxes(base_inputs, rule)
    modified = dict(base_inputs)
    modified[field] = new_value
    new_result = calculate_taxes(modified, rule)

    diff = base_result[regime_key]["total_tax"] - new_result[regime_key]["total_tax"]
    return round(max(0.0, diff), 2)


def generate_recommendations(
    raw_inputs: dict[str, Any],
    results: dict[str, Any],
    rule: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return prioritized, actionable tax-saving recommendations."""
    data = normalize_inputs(raw_inputs)
    limits = rule["deduction_limits"]
    recommendations: list[dict[str, Any]] = []

    is_self_senior = data["age_category"] in ("60_to_80", "above_80")
    basic_plus_da = data["basic_salary"] + data["da_salary"]

    # 1. Section 80CCD(2) - Works in BOTH Old and New Regime!
    new_nps_pct = float(
        limits["nps_80ccd_2_new_govt_pct"]
        if data["employment_type"] == "govt"
        else limits["nps_80ccd_2_new_private_pct"]
    )
    nps_cap_new = min(
        basic_plus_da * new_nps_pct,
        float(limits["employer_pf_nps_combined_cap"]),
    )
    if basic_plus_da > 0 and data["employer_nps"] < nps_cap_new:
        remaining = round(nps_cap_new - data["employer_nps"], 2)
        est_saving_new = _simulate_extra_deduction(
            data, rule, "employer_nps", nps_cap_new, "new_regime"
        )
        est_saving_old = _simulate_extra_deduction(
            data, rule, "employer_nps", nps_cap_new, "old_regime"
        )
        best_saving = max(est_saving_new, est_saving_old)
        if best_saving > 0:
            recommendations.append(
                {
                    "title": "Maximize Employer NPS (Section 80CCD(2))",
                    "section": "Sec 80CCD(2)",
                    "regime_scope": "Both Old & New Regimes",
                    "priority": "High" if best_saving >= 15000 else "Medium",
                    "current_used": round(data["employer_nps"], 2),
                    "max_limit": round(nps_cap_new, 2),
                    "unused_amount": remaining,
                    "estimated_tax_saved": best_saving,
                    "description": (
                        f"You can restructure up to ₹{remaining:,.0f} into employer NPS "
                        f"contributions (up to {int(new_nps_pct * 100)}% of Basic + DA under "
                        f"the New Regime). This is one of the few deductions allowed in both regimes."
                    ),
                }
            )

    # 2. Section 80C (Old Regime)
    cap_80c = float(limits["section_80c"])
    if data["deduction_80c"] < cap_80c:
        remaining = round(cap_80c - data["deduction_80c"], 2)
        est_saving = _simulate_extra_deduction(
            data, rule, "deduction_80c", cap_80c, "old_regime"
        )
        recommendations.append(
            {
                "title": "Utilize Remaining Section 80C Limit",
                "section": "Sec 80C",
                "regime_scope": "Old Regime Only",
                "priority": "High" if est_saving >= 15000 else "Medium",
                "current_used": round(data["deduction_80c"], 2),
                "max_limit": cap_80c,
                "unused_amount": remaining,
                "estimated_tax_saved": est_saving,
                "description": (
                    f"Invest ₹{remaining:,.0f} more in EPF, PPF, ELSS mutual funds, "
                    "Sukanya Samriddhi Yojana, 5-year tax-saving FD, or term insurance "
                    "to claim the full ₹1,50,000 deduction under the Old Regime."
                ),
            }
        )

    # 3. Section 80CCD(1B) - Extra NPS (Old Regime)
    cap_80ccd_1b = float(limits["section_80ccd_1b"])
    if data["deduction_80ccd_1b"] < cap_80ccd_1b:
        remaining = round(cap_80ccd_1b - data["deduction_80ccd_1b"], 2)
        est_saving = _simulate_extra_deduction(
            data, rule, "deduction_80ccd_1b", cap_80ccd_1b, "old_regime"
        )
        recommendations.append(
            {
                "title": "Claim Additional NPS Deduction (Section 80CCD(1B))",
                "section": "Sec 80CCD(1B)",
                "regime_scope": "Old Regime Only",
                "priority": "Medium" if est_saving >= 5000 else "Low",
                "current_used": round(data["deduction_80ccd_1b"], 2),
                "max_limit": cap_80ccd_1b,
                "unused_amount": remaining,
                "estimated_tax_saved": est_saving,
                "description": (
                    f"Contributing ₹{remaining:,.0f} to your personal NPS Tier-I account "
                    "gives an exclusive deduction over and above the ₹1.5L Section 80C limit."
                ),
            }
        )

    # 4. Section 80D - Self & Family Health Insurance (Old Regime)
    cap_80d_self = float(
        limits["section_80d_self_senior"]
        if is_self_senior
        else limits["section_80d_self_normal"]
    )
    if data["deduction_80d_self"] < cap_80d_self:
        remaining = round(cap_80d_self - data["deduction_80d_self"], 2)
        est_saving = _simulate_extra_deduction(
            data, rule, "deduction_80d_self", cap_80d_self, "old_regime"
        )
        recommendations.append(
            {
                "title": "Protect Family with Health Insurance (Section 80D)",
                "section": "Sec 80D (Self)",
                "regime_scope": "Old Regime Only",
                "priority": "Medium" if est_saving > 0 else "Low",
                "current_used": round(data["deduction_80d_self"], 2),
                "max_limit": cap_80d_self,
                "unused_amount": remaining,
                "estimated_tax_saved": est_saving,
                "description": (
                    f"You have ₹{remaining:,.0f} unused limit under Section 80D for "
                    "self/spouse/children (includes up to ₹5,000 preventive health check-up)."
                ),
            }
        )

    # 5. Section 80D - Parents Health Insurance (Old Regime)
    cap_80d_parents = float(
        limits["section_80d_parents_senior"]
        if data["parents_senior"]
        else limits["section_80d_parents_normal"]
    )
    if data["deduction_80d_parents"] < cap_80d_parents:
        remaining = round(cap_80d_parents - data["deduction_80d_parents"], 2)
        est_saving = _simulate_extra_deduction(
            data, rule, "deduction_80d_parents", cap_80d_parents, "old_regime"
        )
        recommendations.append(
            {
                "title": "Cover Parents Under Health Insurance (Section 80D)",
                "section": "Sec 80D (Parents)",
                "regime_scope": "Old Regime Only",
                "priority": "Medium" if est_saving > 0 else "Low",
                "current_used": round(data["deduction_80d_parents"], 2),
                "max_limit": cap_80d_parents,
                "unused_amount": remaining,
                "estimated_tax_saved": est_saving,
                "description": (
                    f"You can claim up to ₹{remaining:,.0f} more for parents' health "
                    "insurance premiums (limit is ₹50,000 if parents are senior citizens)."
                ),
            }
        )

    # 6. HRA Optimization hint (Old Regime)
    if data["hra_received"] > 0 and data["annual_rent_paid"] == 0:
        recommendations.append(
            {
                "title": "Claim HRA Exemption if Paying Rent",
                "section": "Sec 10(13A)",
                "regime_scope": "Old Regime Only",
                "priority": "Low",
                "current_used": 0.0,
                "max_limit": round(data["hra_received"], 2),
                "unused_amount": round(data["hra_received"], 2),
                "estimated_tax_saved": 0.0,
                "description": (
                    "You entered HRA received from your employer, but ₹0 annual rent paid. "
                    "If you live in rented accommodation, enter your rent and keep valid rent receipts."
                ),
            }
        )

    # 7. Check whether claiming max Old-Regime Chapter VI-A could beat New Regime
    old_tax = results["old_regime"]["total_tax"]
    new_tax = results["new_regime"]["total_tax"]
    if results["recommended_regime"] == "New Regime" and new_tax > 0:
        maxed_old = dict(data)
        maxed_old["deduction_80c"] = max(data["deduction_80c"], cap_80c)
        maxed_old["deduction_80ccd_1b"] = max(data["deduction_80ccd_1b"], cap_80ccd_1b)
        maxed_old["deduction_80d_self"] = max(data["deduction_80d_self"], cap_80d_self)
        maxed_old["deduction_80d_parents"] = max(data["deduction_80d_parents"], cap_80d_parents)
        sim_res = calculate_taxes(maxed_old, rule)
        sim_old = sim_res["old_regime"]["total_tax"]
        if sim_old < new_tax:
            flip_savings = round(new_tax - sim_old, 2)
            recommendations.append(
                {
                    "title": "Opportunity: Switch to Old Regime After Full Deductions",
                    "section": "Regime Strategy",
                    "regime_scope": "Strategic Switch",
                    "priority": "High",
                    "current_used": round(results["old_regime"]["chapter_via_deductions"], 2),
                    "max_limit": round(sim_res["old_regime"]["chapter_via_deductions"], 2),
                    "unused_amount": round(
                        sim_res["old_regime"]["chapter_via_deductions"]
                        - results["old_regime"]["chapter_via_deductions"],
                        2,
                    ),
                    "estimated_tax_saved": flip_savings,
                    "description": (
                        f"Currently New Regime saves ₹{results['tax_savings']:,.0f}. However, "
                        f"if you fully utilize 80C, 80CCD(1B), and 80D, your Old Regime tax could "
                        f"drop to ₹{sim_old:,.0f}—saving an extra ₹{flip_savings:,.0f} compared to New Regime!"
                    ),
                }
            )
    elif results["recommended_regime"] == "New Regime" and new_tax == 0 and old_tax > 0:
        recommendations.append(
            {
                "title": "Already at Zero Tax Under the New Regime",
                "section": "Sec 87A Rebate",
                "regime_scope": "New Regime",
                "priority": "High",
                "current_used": 0.0,
                "max_limit": 0.0,
                "unused_amount": 0.0,
                "estimated_tax_saved": old_tax,
                "description": (
                    "Thanks to the Standard Deduction and Section 87A rebate, your New Regime "
                    "tax liability is already ₹0. You do not need to lock money in tax-saving "
                    "investments purely to save tax—focus on wealth creation instead."
                ),
            }
        )

    # Sort highest estimated tax savings first.
    recommendations.sort(key=lambda r: r["estimated_tax_saved"], reverse=True)
    return recommendations
