"""Core application routes: dashboard, calculator, results, recommendations, history."""

import secrets
from routes.portable_plan import remember
from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from models.database import (
    DatabaseError,
    delete_calculation,
    get_calculation_by_id,
    get_user_by_id,
    list_calculation_history,
    list_calculations_for_user,
    save_calculation,
)
from routes.security import login_required, verify_csrf_token
from services.recommender import generate_recommendations
from services.tax_engine import (
    TaxInputValidationError,
    calculate_taxes,
    validate_tax_inputs,
)
from services.tax_rules_loader import get_default_financial_year, get_tax_rule

dashboard_bp = Blueprint("dashboard", __name__)


def _parse_calculator_form(form) -> dict:
    """Extract typed form values from the tax calculator HTML form."""
    return {
        "label": form.get("label", ""),
        "financial_year": form.get("financial_year", ""),
        "age_category": form.get("age_category", "below_60"),
        "employment_type": form.get("employment_type", "private"),
        "is_metro": form.get("is_metro") == "on",
        "parents_senior": form.get("parents_senior") == "on",
        "basic_salary": form.get("basic_salary", 0),
        "da_salary": form.get("da_salary", 0),
        "hra_received": form.get("hra_received", 0),
        "special_allowance": form.get("special_allowance", 0),
        "bonus_other_salary": form.get("bonus_other_salary", 0),
        "annual_rent_paid": form.get("annual_rent_paid", 0),
        "professional_tax": form.get("professional_tax", 0),
        "business_income": form.get("business_income", 0),
        "rental_income": form.get("rental_income", 0),
        "savings_interest": form.get("savings_interest", 0),
        "fd_interest": form.get("fd_interest", 0),
        "other_income": form.get("other_income", 0),
        "deduction_80c": form.get("deduction_80c", 0),
        "deduction_80ccd_1b": form.get("deduction_80ccd_1b", 0),
        "employer_nps": form.get("employer_nps", 0),
        "deduction_80d_self": form.get("deduction_80d_self", 0),
        "deduction_80d_parents": form.get("deduction_80d_parents", 0),
        "home_loan_interest_24b": form.get("home_loan_interest_24b", 0),
        "deduction_80e": form.get("deduction_80e", 0),
        "deduction_80g": form.get("deduction_80g", 0),
    }


@dashboard_bp.route("/")
def landing():
    """Public landing page; redirects signed-in users straight to the dashboard."""
    if "user_id" in session:
        return redirect(url_for("dashboard.index"))
    tax_rules = current_app.config["TAX_RULES"]
    default_fy = get_default_financial_year(tax_rules)
    return render_template(
        "landing.html",
        default_rule=tax_rules[default_fy],
        available_years=list(tax_rules.keys()),
        tax_rules=tax_rules,
    )


@dashboard_bp.route("/dashboard")
@login_required
def index():
    """Main overview dashboard showing KPI summary, charts, and recent plans."""
    user_id = session["user_id"]
    calculations = list_calculations_for_user(user_id)
    latest = calculations[0] if calculations else None
    recent = calculations[:5]

    total_saved = sum(c["tax_savings"] for c in calculations)
    tax_rules = current_app.config["TAX_RULES"]
    default_fy = get_default_financial_year(tax_rules)

    # Oldest-to-newest list for the multi-plan trend chart (max 8 plans)
    trend_calcs = [
        {
            "label": c["label"],
            "financial_year": c["financial_year"],
            "old_tax": c["old_regime_tax"],
            "new_tax": c["new_regime_tax"],
        }
        for c in reversed(calculations[:8])
    ]

    return render_template(
        "dashboard/index.html",
        latest=latest,
        recent=recent,
        trend_calcs=trend_calcs,
        total_calculations=len(calculations),
        total_saved=total_saved,
        default_rule=tax_rules[default_fy],
        active_page="dashboard",
    )


@dashboard_bp.route("/calculator", methods=["GET", "POST"])
@login_required
def calculator():
    """Salary, income & deductions input form that computes Old vs New Regime tax."""
    tax_rules = current_app.config["TAX_RULES"]
    default_fy = get_default_financial_year(tax_rules)

    if request.method == "POST":
        verify_csrf_token()
        raw = _parse_calculator_form(request.form)
        fy = raw["financial_year"] or default_fy
        if fy not in tax_rules:
            flash("Selected financial year is not configured.", "danger")
            return render_template(
                "dashboard/calculator.html",
                tax_rules=tax_rules,
                default_fy=default_fy,
                form_data=raw,
                active_page="calculator",
            )

        try:
            inputs = validate_tax_inputs(raw)
        except TaxInputValidationError as exc:
            for err in exc.errors:
                flash(err, "danger")
            return render_template(
                "dashboard/calculator.html",
                tax_rules=tax_rules,
                default_fy=fy,
                form_data=raw,
                active_page="calculator",
            )
        inputs["financial_year"] = fy
        rule = get_tax_rule(tax_rules, fy)
        results = calculate_taxes(inputs, rule)

        if results["gross_total_income"] <= 0:
            flash("Please enter at least one positive salary or income amount.", "warning")
            return render_template(
                "dashboard/calculator.html",
                tax_rules=tax_rules,
                default_fy=fy,
                form_data=inputs,
                active_page="calculator",
            )

        recommendations = generate_recommendations(inputs, results, rule)
        label = inputs["label"] or f"Tax Plan — {rule['financial_year']}"
        if not get_user_by_id(session["user_id"]):
            session.clear()
            flash("Your session expired or the temporary database reset. Please log in again.", "warning")
            return redirect(url_for("auth.login"))
        try:
            calc_id = save_calculation(
                user_id=session["user_id"],
                label=label,
                financial_year=fy,
                inputs=inputs,
                results=results,
                recommendations=recommendations,
                plan_id=(secrets.randbits(48) + 1) if current_app.config["IS_VERCEL"] else None,
            )
        except DatabaseError:
            flash("Could not save your calculation due to a database error. Please try again.", "danger")
            return render_template(
                "dashboard/calculator.html",
                tax_rules=tax_rules,
                default_fy=fy,
                form_data=inputs,
                active_page="calculator",
            )
        if current_app.config["IS_VERCEL"]:
            remember(calc_id, inputs)
            session["latest_id"] = calc_id
            flash("Comparison ready. Download your PDF before leaving this temporary session.", "success")
        else:
            flash("Tax calculation completed and saved to your history!", "success")
        return redirect(url_for("dashboard.result", calc_id=calc_id))

    # Optional: preload inputs when editing/duplicating a previous calculation.
    preload_id = request.args.get("from_id", type=int)
    form_data = {"financial_year": default_fy, "age_category": "below_60", "employment_type": "private"}
    if preload_id:
        existing = get_calculation_by_id(preload_id, session["user_id"])
        if existing:
            form_data = dict(existing["inputs"])
            form_data["label"] = f"{existing['label']} (Copy)"
            flash("Loaded values from your previous calculation. Edit and recalculate!", "info")

    return render_template(
        "dashboard/calculator.html",
        tax_rules=tax_rules,
        default_fy=form_data.get("financial_year", default_fy),
        form_data=form_data,
        active_page="calculator",
    )


@dashboard_bp.route("/results/<int:calc_id>")
@login_required
def result(calc_id: int):
    """Display full Old vs New Regime comparison, slab tables, and Chart.js visuals."""
    calculation = get_calculation_by_id(calc_id, session["user_id"])
    if not calculation:
        flash("Calculation not found.", "warning")
        return redirect(url_for("dashboard.history"))

    return render_template(
        "dashboard/result.html",
        calc=calculation,
        active_page="history",
    )


@dashboard_bp.route("/recommendations")
@login_required
def recommendations():
    """Show deterministic tax-saving recommendations for a selected or latest plan."""
    user_id = session["user_id"]
    all_calcs = list_calculations_for_user(user_id)
    selected_id = request.args.get("calc_id", type=int)

    selected = None
    if selected_id:
        selected = get_calculation_by_id(selected_id, user_id)
    if not selected and all_calcs:
        selected = all_calcs[0]

    return render_template(
        "dashboard/recommendations.html",
        calc=selected,
        all_calcs=all_calcs,
        active_page="recommendations",
    )


@dashboard_bp.route("/history")
@login_required
def history():
    """List saved tax calculations with FY filtering and search."""
    tax_rules = current_app.config["TAX_RULES"]
    fy_filter = request.args.get("fy", "").strip() or None
    calculations = list_calculations_for_user(session["user_id"], financial_year=fy_filter)
    audit_log = list_calculation_history(session["user_id"], limit=20)

    return render_template(
        "dashboard/history.html",
        calculations=calculations,
        audit_log=audit_log,
        tax_rules=tax_rules,
        fy_filter=fy_filter or "",
        active_page="history",
    )


@dashboard_bp.route("/history/<int:calc_id>/delete", methods=["POST"])
@login_required
def delete_history(calc_id: int):
    """Delete a saved calculation after explicit user confirmation."""
    verify_csrf_token()
    try:
        removed = delete_calculation(calc_id, session["user_id"])
    except DatabaseError:
        flash("Unable to delete calculation due to a database error.", "danger")
        return redirect(url_for("dashboard.history"))
    if removed:
        if session.get("latest_id") == calc_id:
            session.pop("latest_plan", None)
            session.pop("latest_id", None)
        flash("Calculation deleted from your history.", "info")
    else:
        flash("Calculation could not be found.", "warning")
    return redirect(url_for("dashboard.history"))

