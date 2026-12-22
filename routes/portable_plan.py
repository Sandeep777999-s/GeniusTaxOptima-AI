"""Carry one encrypted plan across ephemeral Vercel workers."""
import base64
import hashlib
import hmac
import json
import sqlite3

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app, g, request, session

from models.database import close_db, get_db, init_db, save_calculation
from services.recommender import generate_recommendations
from services.tax_engine import calculate_taxes


def key(purpose):
    secret = current_app.secret_key
    if isinstance(secret, str):
        secret = secret.encode()
    return hmac.digest(secret, purpose.encode(), hashlib.sha256)


def owner_tag(password_hash):
    # Sequential SQLite ids may belong to different people on different workers.
    return key("account:" + password_hash).hex()


def cipher():
    return Fernet(base64.urlsafe_b64encode(key("plan-v1:" + session["csrf_token"])))


def remember(calc_id, inputs):
    data = json.dumps([calc_id, inputs], ensure_ascii=False, separators=(",", ":"))
    session["latest_plan"] = cipher().encrypt(data.encode()).decode()


def restore():
    if not current_app.config["IS_VERCEL"] or "user_id" not in session:
        return
    if request.endpoint in (None, "static", "auth.logout", "dashboard.landing"):
        return
    uid = session["user_id"]
    row = get_db().execute("SELECT password_hash FROM users WHERE id=?", (uid,)).fetchone()
    if row and hmac.compare_digest(session.get("account_tag", ""), owner_tag(row[0])):
        latest = session.get("latest_id")
        if not latest or get_db().execute(
            "SELECT 1 FROM tax_calculations WHERE id=? AND user_id=?", (latest, uid)
        ).fetchone():
            return

    # Never borrow or modify another worker's local account, even if its id matches.
    close_db()
    g.db = sqlite3.connect(":memory:")
    g.db.row_factory = sqlite3.Row
    init_db(current_app, connection=g.db)
    g.db.execute(
        "INSERT INTO users(id, full_name, email, password_hash) VALUES (?, ?, ?, ?)",
        (uid, session.get("user_name") or "Guest", "temporary session", "!"),
    )
    g.db.commit()
    token = session.get("latest_plan")
    if not token:
        return
    try:
        calc_id, inputs = json.loads(cipher().decrypt(token.encode(), ttl=86400))
    except InvalidToken:
        session.pop("latest_plan", None)
        return
    fy = inputs["financial_year"]
    rule = current_app.config["TAX_RULES"].get(fy)
    if rule:
        results = calculate_taxes(inputs, rule)
        save_calculation(uid, inputs["label"] or f"Tax Plan — {fy}", fy, inputs,
                         results, generate_recommendations(inputs, results, rule),
                         plan_id=calc_id)
