"""Main entry point and Flask application factory.

Run locally with:
    python app.py
"""

import secrets
import sys
from pathlib import Path
from flask import Flask, render_template, session, request
from werkzeug.middleware.proxy_fix import ProxyFix

# Guarantee the project root is on sys.path in serverless runtimes (e.g., Vercel)
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config import Config
from models.database import DatabaseError, close_db, init_db
from routes.ai_routes import ai_bp
from routes.auth_routes import auth_bp
from routes.dashboard_routes import dashboard_bp
from routes.report_routes import report_bp
from services.tax_rules_loader import load_all_tax_rules


def format_inr(value) -> str:
    """Jinja filter formatting numbers in Indian grouping (e.g., ₹12,75,000)."""
    try:
        num = round(float(value))
    except (TypeError, ValueError):
        return "₹0"
    negative = num < 0
    s = str(abs(int(num)))
    if len(s) > 3:
        last_three = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        formatted = ",".join(reversed(groups)) + "," + last_three
    else:
        formatted = s
    return f"-₹{formatted}" if negative else f"₹{formatted}"


def create_app(test_config: dict | None = None) -> Flask:
    """Create, configure, and return the Flask application instance."""
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
    )
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    if app.config.get("IS_VERCEL"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
        if not app.config.get("SECRET_KEY_CONFIGURED") and not app.config.get("TESTING"):
            print(
                "[TaxOptima] WARNING: FLASK_SECRET_KEY is not set in Vercel "
                "Environment Variables. Sessions and CSRF tokens will reset across "
                "serverless instances.",
                file=sys.stderr,
            )

    # Load configurable FY tax rules from JSON files in tax_rules/
    app.config["TAX_RULES"] = load_all_tax_rules(app.config["TAX_RULES_DIR"])

    # Initialize SQLite tables safely (never drops existing user data)
    init_db(app)
    app.teardown_appcontext(close_db)

    # Register custom template filter for Indian Rupee formatting
    app.jinja_env.filters["inr"] = format_inr

    # Guarantee every session has a CSRF token and expose user metadata to templates
    @app.before_request
    def ensure_csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(24)

    if app.config["IS_VERCEL"]:
        app.config["SESSION_REFRESH_EACH_REQUEST"] = False
        from routes.portable_plan import restore
        app.before_request(restore)

        @app.after_request
        def protect_financial_pages(response):
            if request.endpoint != "static":
                response.headers["Cache-Control"] = "private, no-store"
            return response

    @app.context_processor
    def inject_globals():
        return {
            "csrf_token": session.get("csrf_token", ""),
            "current_user_name": session.get("user_name"),
            "is_authenticated": "user_id" in session,
            "gemini_configured": bool(app.config.get("GEMINI_API_KEY")),
        }

    # Register modular route blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(report_bp)

    # Friendly error pages
    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/500.html", message="Security check failed or access denied (403)."), 403

    @app.errorhandler(500)
    def internal_error(error):
        return render_template("errors/500.html", message="Something went wrong on the server (500)."), 500

    @app.errorhandler(DatabaseError)
    def database_error(error):
        return render_template("errors/500.html", message="A database error occurred. Your data was rolled back safely."), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=app.config["DEBUG"], host="127.0.0.1", port=5000)

