"""PDF report download and configurable tax-rules viewer routes."""

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    send_file,
    session,
    url_for,
)

from models.database import (
    get_calculation_by_id,
    get_user_by_id,
    list_ai_explanations,
    log_history_event,
)
from routes.security import login_required
from services.pdf_report import generate_tax_pdf

report_bp = Blueprint("report", __name__)


@report_bp.route("/reports/<int:calc_id>/pdf")
@login_required
def download_pdf(calc_id: int):
    """Generate and stream a downloadable PDF tax report for a saved plan."""
    user_id = session["user_id"]
    calculation = get_calculation_by_id(calc_id, user_id)
    if not calculation:
        flash("Calculation not found.", "warning")
        return redirect(url_for("dashboard.history"))

    user_row = get_user_by_id(user_id)
    if not user_row:
        session.clear()
        flash("Your session expired or the temporary database reset. Please log in again.", "warning")
        return redirect(url_for("auth.login"))
    ai_notes = list_ai_explanations(user_id, calculation_id=calc_id, limit=1)
    latest_note = ai_notes[0] if ai_notes else None

    pdf_buffer = generate_tax_pdf(dict(user_row), calculation, latest_note)
    log_history_event(user_id, calculation, "PDF_EXPORTED")
    safe_fy = calculation["financial_year"].replace("/", "-")
    filename = f"Tax_Report_FY_{safe_fy}_{calc_id}.pdf"

    return send_file(
        pdf_buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


@report_bp.route("/rules")
@login_required
def rules_viewer():
    """Display active configurable financial-year tax slabs & official sources."""
    tax_rules = current_app.config["TAX_RULES"]
    return render_template(
        "dashboard/rules.html",
        tax_rules=tax_rules,
        active_page="rules",
    )
