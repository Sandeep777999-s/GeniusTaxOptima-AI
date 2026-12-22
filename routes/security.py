"""Shared authentication & CSRF security helpers for route blueprints."""

from functools import wraps
from flask import redirect, request, session, flash, url_for, abort


def login_required(view):
    """Protect routes so only signed-in users can access them."""
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped_view


def verify_csrf_token() -> None:
    """Reject state-changing requests missing a valid session CSRF token."""
    expected = session.get("csrf_token")
    if not expected:
        abort(400, description="Security token missing. Please refresh the page.")

    submitted = (
        request.form.get("csrf_token")
        or request.headers.get("X-CSRF-Token")
    )
    if not submitted or submitted != expected:
        if request.is_json:
            abort(403, description="Invalid security token.")
        flash("Security validation failed. Please try again.", "danger")
        abort(403, description="Invalid CSRF token.")
