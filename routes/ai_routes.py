"""Offline Rule-Based Tax Explanation Assistant routes (NO external API calls)."""

from flask import (
    Blueprint,
    current_app,
    jsonify,
    render_template,
    request,
    session,
)

from models.database import (
    DatabaseError,
    get_calculation_by_id,
    list_ai_explanations,
    list_calculations_for_user,
    save_ai_explanation,
)
from routes.security import login_required
from services.ai_assistant import SUGGESTED_QUESTIONS, explain_tax_offline

ai_bp = Blueprint("ai", __name__, url_prefix="/ai")


@ai_bp.route("/")
@login_required
def assistant():
    """Render the offline rule-based Tax Explanation Assistant page."""
    user_id = session["user_id"]
    calculations = list_calculations_for_user(user_id)
    selected_id = request.args.get("calc_id", type=int)

    if selected_id and not any(c["id"] == selected_id for c in calculations):
        selected_id = None
    if selected_id is None and calculations:
        selected_id = calculations[0]["id"]

    logs = list_ai_explanations(user_id, limit=15)

    return render_template(
        "dashboard/ai_assistant.html",
        calculations=calculations,
        selected_id=selected_id,
        logs=logs,
        suggested_questions=SUGGESTED_QUESTIONS,
        active_page="ai",
    )


@ai_bp.route("/explain", methods=["POST"])
def explain():
    """Answer predefined tax questions locally in Python and always return JSON."""
    if "user_id" not in session:
        return jsonify({"error": "Your session has expired. Please log in again."}), 401

    expected_csrf = session.get("csrf_token")
    submitted_csrf = request.headers.get("X-CSRF-Token") or (
        request.form.get("csrf_token") if request.form else None
    )
    if not expected_csrf or not submitted_csrf or submitted_csrf != expected_csrf:
        return (
            jsonify({"error": "Security token missing or expired. Please refresh the page and try again."}),
            403,
        )

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid request format. Please refresh and try again."}), 400

    question = str(payload.get("question", "")).strip()
    calc_id = payload.get("calculation_id")

    if not question:
        return jsonify({"error": "Please enter a question or click a suggested-question button."}), 400

    calculation = None
    extra_notice = ""
    if calc_id not in (None, "", "null"):
        try:
            calculation = get_calculation_by_id(int(calc_id), session["user_id"])
            if calculation is None:
                return (
                    jsonify({"error": "Selected tax calculation is unavailable or does not belong to your account."}),
                    404,
                )
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid calculation ID selected."}), 400
        except DatabaseError:
            current_app.logger.exception("Failed to load calculation for offline assistant.")
            return jsonify({"error": "Unable to read your saved calculation from the database."}), 500

    response = explain_tax_offline(question=question, calculation=calculation)
    notice = response["notice"] + extra_notice

    try:
        save_ai_explanation(
            user_id=session["user_id"],
            calculation_id=calculation["id"] if calculation else None,
            question=question,
            answer=response["answer"],
            provider=response["provider"],
        )
    except DatabaseError:
        current_app.logger.exception("Failed to save offline assistant chat log.")
        notice = f"{notice} (Note: chat log could not be saved.)"

    return jsonify(
        {
            "question": question,
            "answer": response["answer"],
            "provider": response["provider"],
            "notice": notice,
        }
    )
