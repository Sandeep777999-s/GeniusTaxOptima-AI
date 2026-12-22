"""Authentication routes: Register, Login, and Logout."""

import re
import sqlite3

from flask import (
    Blueprint, current_app, abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from models.database import DatabaseError, create_user, get_user_by_email
from routes.security import verify_csrf_token

from routes.portable_plan import owner_tag

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new user account with a hashed password."""
    if "user_id" in session:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        verify_csrf_token()
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        errors = []
        if len(full_name) < 2:
            errors.append("Please enter your full name (at least 2 characters).")
        if not EMAIL_REGEX.match(email):
            errors.append("Please enter a valid email address.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        if password != confirm_password:
            errors.append("Password and confirm password do not match.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "auth/register.html",
                form_data={"full_name": full_name, "email": email},
            )

        password_hash = generate_password_hash(password)
        try:
            user_id = create_user(full_name, email, password_hash)
        except sqlite3.IntegrityError:
            flash("An account with this email already exists. Please log in.", "warning")
            return render_template(
                "auth/register.html",
                form_data={"full_name": full_name, "email": email},
            )
        except DatabaseError:
            flash("A database error occurred while creating your account. Please try again.", "danger")
            return render_template(
                "auth/register.html",
                form_data={"full_name": full_name, "email": email},
            )

        # Log the user in right after successful registration.
        session.clear()
        session.permanent = True
        session["user_id"] = user_id
        if current_app.config["IS_VERCEL"]:
            session["account_tag"] = owner_tag(password_hash)
        session["user_name"] = full_name
        flash("Welcome! Your account has been created successfully.", "success")
        return redirect(url_for("dashboard.index"))

    return render_template("auth/register.html", form_data={})


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing user and create a secure session."""
    if "user_id" in session:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        verify_csrf_token()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        try:
            user = get_user_by_email(email)
        except DatabaseError:
            flash("Unable to verify credentials right now. Please try again.", "danger")
            return render_template("auth/login.html", form_data={"email": email})
        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password. Please try again.", "danger")
            return render_template("auth/login.html", form_data={"email": email})

        session.clear()
        session.permanent = True
        session["user_id"] = user["id"]
        if current_app.config["IS_VERCEL"]:
            session["account_tag"] = owner_tag(user["password_hash"])
        session["user_name"] = user["full_name"]
        flash(f"Welcome back, {user['full_name']}!", "success")
        return redirect(url_for("dashboard.index"))

    return render_template("auth/login.html", form_data={})


@auth_bp.post("/demo")
def demo():
    if not current_app.config["IS_VERCEL"]:
        abort(404)
    verify_csrf_token()
    if "user_id" not in session:
        session.clear()
        session.update(user_id=-1, user_name="Guest")
    return redirect(url_for("dashboard.calculator"))


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Securely clear the user session via POST request."""
    verify_csrf_token()
    session.clear()
    flash("You have been logged out securely.", "info")
    return redirect(url_for("auth.login"))

