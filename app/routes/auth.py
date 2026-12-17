from datetime import timedelta
from urllib.parse import urlparse
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import check_password_hash, generate_password_hash
from ..extensions import db
from ..models import User, utcnow
from ..services.audit import record

bp = Blueprint("auth", __name__, url_prefix="/auth")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated: return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        user = db.session.query(User).filter_by(username=username, active=True).first()
        locked = user.locked_until if user else None
        if locked and locked.tzinfo is None: locked=locked.replace(tzinfo=utcnow().tzinfo)
        if user and locked and locked > utcnow():
            flash("Account is temporarily locked after repeated failed sign-in attempts. Try again later.", "danger")
        elif user and check_password_hash(user.password_hash, request.form.get("password", "")):
            user.failed_login_attempts=0; user.locked_until=None
            login_user(user, remember=False)
            record("LOGIN", "User", user.id)
            db.session.commit()
            next_url=request.args.get("next","")
            parsed=urlparse(next_url)
            safe_next=next_url if next_url.startswith("/") and not next_url.startswith("//") and not parsed.scheme and not parsed.netloc else url_for("main.dashboard")
            return redirect(safe_next)
        else:
            if user:
                user.failed_login_attempts += 1
                if user.failed_login_attempts >= 5:
                    user.locked_until=utcnow()+timedelta(minutes=15); user.failed_login_attempts=0
                record("LOGIN_FAILED", "User", user.id, {"locked_until": user.locked_until})
                db.session.commit()
            flash("Invalid username or password.", "danger")
    return render_template("authentication/login.html")


@bp.post("/logout")
@login_required
def logout():
    record("LOGOUT", "User", current_user.id)
    db.session.commit()
    logout_user()
    return redirect(url_for("auth.login"))


@bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        old = request.form.get("old_password", "")
        password = request.form.get("new_password", "")
        if not check_password_hash(current_user.password_hash, old):
            flash("Current password is incorrect.", "danger")
        elif len(password) < 12:
            flash("Use at least 8 characters for your new password.", "danger")
        else:
            current_user.password_hash = generate_password_hash(password)
            record("PASSWORD_CHANGE", "User", current_user.id)
            db.session.commit()
            flash("Password updated.", "success")
            return redirect(url_for("main.dashboard"))
    return render_template("authentication/change_password.html")
