"""
Everstory - account creation with email verification, and the second
check when logging in from a new device.

Sign-up
    1. The person fills in name, email and password.
    2. A 6-digit code is emailed. NO account exists yet.
    3. The account is created only after the right code is entered,
       which proves the email address is real and belongs to them.

Forgot password
    1. The person enters their email. If an account exists, a 6-digit code
       is emailed. The answer is the same whether or not it exists.
    2. They enter the code and a new password. The password changes only
       when the code is right; every other session and trusted device is
       signed out.

Login from a new device (only for people who set up voice unlock)
    1. Email + password are checked as usual.
    2. If this browser is not a "trusted device" for the account, the
       person must ALSO pass voice unlock, or enter a code sent to their
       email (the always-available fallback).
    3. After passing, "Trust this device for 30 days" skips that check on
       this browser next time. Trusted devices can be removed in Settings.
"""

import hashlib
import json
import re
import secrets
import time

from flask import (
    Blueprint,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for
)

from werkzeug.security import generate_password_hash

import config
import database
import mailer
import verification
import voiceprint
from auth_utils import is_safe_redirect_target

auth_bp = Blueprint("auth_flow", __name__)

PENDING_SECONDS = 10 * 60


# =========================================
# TRUSTED DEVICES
# =========================================

def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def device_label():
    """A friendly name such as "Chrome on Windows" from the browser's UA."""

    agent = request.headers.get("User-Agent", "")

    if "Edg/" in agent:
        browser = "Edge"
    elif "OPR/" in agent:
        browser = "Opera"
    elif "Firefox/" in agent:
        browser = "Firefox"
    elif "Chrome/" in agent or "CriOS/" in agent:
        browser = "Chrome"
    elif "Safari/" in agent:
        browser = "Safari"
    else:
        browser = "Browser"

    if "iPhone" in agent:
        system = "iPhone"
    elif "iPad" in agent:
        system = "iPad"
    elif "Android" in agent:
        system = "Android"
    elif "Windows" in agent:
        system = "Windows"
    elif "Mac OS X" in agent or "Macintosh" in agent:
        system = "Mac"
    elif "Linux" in agent:
        system = "Linux"
    else:
        system = "device"

    return f"{browser} on {system}"


def current_device_hash():
    token = request.cookies.get(config.DEVICE_COOKIE_NAME)

    return _token_hash(token) if token else None


def is_trusted_device(user_id):
    token_hash = current_device_hash()

    return bool(token_hash) and database.touch_trusted_device(
        user_id, token_hash
    )


def _attach_device_cookie(response, token):
    response.set_cookie(
        config.DEVICE_COOKIE_NAME,
        token,
        max_age=config.TRUSTED_DEVICE_DAYS * 86400,
        httponly=True,
        secure=config.IS_PRODUCTION,
        samesite="Lax",
        path="/"
    )


def _remember_device(user_id):
    """Create the trusted-device record; returns the cookie token."""

    token = secrets.token_urlsafe(32)
    database.add_trusted_device(user_id, _token_hash(token), device_label())

    return token


# =========================================
# STARTING A SESSION
# =========================================

def start_session(user):
    """Replace whatever the session held with a fresh signed-in one."""

    session.clear()

    session["user_id"] = user["id"]
    session["session_version"] = user["session_version"]
    session.permanent = True
    session["_last_activity"] = time.time()


def finish_login(user, next_target="", remember=False, welcome=None):
    start_session(user)

    flash(welcome or f"Welcome back to {config.APP_NAME}!", "success")

    target = (
        next_target if is_safe_redirect_target(next_target)
        else url_for("dashboard")
    )

    response = redirect(target)

    if remember:
        _attach_device_cookie(response, _remember_device(user["id"]))

    return response


def after_password_ok(user, next_target=""):
    """
    Called when email + password were correct. Either completes the login,
    or asks for the second check when this is a new device.
    """

    if (
        database.get_voice_profile(user["id"]) is not None
        and not is_trusted_device(user["id"])
    ):
        session.clear()

        session["pending_user_id"] = user["id"]
        session["pending_version"] = user["session_version"]
        session["pending_started"] = time.time()
        session["pending_next"] = (
            next_target if is_safe_redirect_target(next_target) else ""
        )

        return redirect(url_for("auth_flow.login_verify"))

    return finish_login(user, next_target)


def pending_user():
    """The person who passed the password step and now owes the second check."""

    user_id = session.get("pending_user_id")
    started = session.get("pending_started")

    if (
        not isinstance(user_id, int)
        or isinstance(user_id, bool)
        or not isinstance(started, (int, float))
        or time.time() - started > PENDING_SECONDS
    ):
        return None

    user = database.get_user_by_id(user_id)

    if user is None or user["session_version"] != session.get("pending_version"):
        return None

    return user


def _clear_pending():
    for key in ("pending_user_id", "pending_version",
                "pending_started", "pending_next"):
        session.pop(key, None)


def _expired_pending():
    _clear_pending()
    flash("That took too long. Please log in again.", "error")

    return redirect(url_for("login"))


# =========================================
# LOGIN FROM A NEW DEVICE
# =========================================

@auth_bp.route("/login/verify")
def login_verify():
    user = pending_user()

    if user is None:
        return _expired_pending()

    return render_template(
        "login_verify.html",
        email_masked=verification.mask_email(user["email"]),
        code_waiting=database.get_email_code("login", user["email"]) is not None,
        terminal_mode=mailer.delivers_to_terminal()
    )


@auth_bp.route("/api/login/voice", methods=["POST"])
def login_voice():
    user = pending_user()

    if user is None:
        return jsonify({
            "ok": False,
            "expired": True,
            "message": "That took too long. Please log in again."
        }), 401

    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return jsonify({"ok": False, "message": "Invalid request."}), 400

    key = f"voice2fa:{user['id']}"
    ip = request.remote_addr or "unknown"

    if database.is_login_rate_limited(
        key, ip,
        max_attempts=voiceprint.MAX_VERIFY_ATTEMPTS,
        window_seconds=voiceprint.VERIFY_WINDOW_SECONDS,
        max_ip_attempts=30
    ):
        return jsonify({
            "ok": False,
            "locked": True,
            "message": "Too many tries. Please use the email code instead."
        }), 429

    profile = database.get_voice_profile(user["id"])

    if profile is None:
        return jsonify({
            "ok": False, "message": "Please use the email code instead."
        }), 400

    outcome, message = voiceprint.evaluate_submission(profile, payload)

    if outcome == "invalid":
        return jsonify({"ok": False, "message": message}), 400

    if outcome == "short":
        return jsonify({"ok": False, "message": message})

    if outcome == "profile_error":
        return jsonify({"ok": False, "message": message}), 500

    if outcome == "mismatch":
        database.record_failed_login(key, ip)

        return jsonify({
            "ok": False,
            "message": message + " Or get an email code."
        })

    database.clear_login_attempts(key, ip)

    remember = bool(payload.get("remember"))
    target = session.get("pending_next", "")

    start_session(user)
    flash(f"Welcome back to {config.APP_NAME}!", "success")

    response = jsonify({
        "ok": True,
        "message": message,
        "redirect": (
            target if is_safe_redirect_target(target)
            else url_for("dashboard")
        )
    })

    if remember:
        _attach_device_cookie(response, _remember_device(user["id"]))

    return response


@auth_bp.route("/login/verify/email/send", methods=["POST"])
def login_email_send():
    user = pending_user()

    if user is None:
        return _expired_pending()

    try:
        verification.send_code(
            "login", user["email"],
            "to finish logging in on this device",
            user_id=user["id"]
        )
        flash(
            "We sent a code to " + verification.mask_email(user["email"]) + ".",
            "success"
        )
    except verification.CodeError as error:
        flash(str(error), "error")

    return redirect(url_for("auth_flow.login_verify"))


@auth_bp.route("/login/verify/email", methods=["POST"])
def login_email_check():
    user = pending_user()

    if user is None:
        return _expired_pending()

    try:
        verification.check_code(
            "login", user["email"], request.form.get("code", "")
        )
    except verification.CodeError as error:
        flash(str(error), "error")
        return redirect(url_for("auth_flow.login_verify"))

    return finish_login(
        user,
        session.get("pending_next", ""),
        remember=request.form.get("remember") == "1"
    )


@auth_bp.route("/login/verify/cancel", methods=["POST"])
def login_verify_cancel():
    _clear_pending()

    return redirect(url_for("login"))


# =========================================
# CREATING AN ACCOUNT (EMAIL VERIFIED)
# =========================================

def start_signup(full_name, email, password):
    """
    Send the code and remember the form (with the password already
    hashed). Returns None on success or an error message.
    """

    database.delete_expired_email_codes()

    payload = json.dumps({
        "full_name": full_name,
        "password_hash": generate_password_hash(password)
    })

    try:
        verification.send_code(
            "signup", email, "to finish creating your account",
            payload=payload
        )
    except verification.CodeError as error:
        return str(error)

    session["signup_email"] = email

    return None


def _signup_email():
    email = session.get("signup_email")

    if not isinstance(email, str):
        return None

    return email if database.get_email_code("signup", email) else None


@auth_bp.route("/register/verify", methods=["GET", "POST"])
def register_verify():
    email = _signup_email()

    if email is None:
        flash("Please start creating your account again.", "error")
        return redirect(url_for("register"))

    if request.method == "POST":
        try:
            row = verification.check_code(
                "signup", email, request.form.get("code", "")
            )
        except verification.CodeError as error:
            flash(str(error), "error")
            return redirect(url_for("auth_flow.register_verify"))

        details = json.loads(row["payload"] or "{}")

        if database.get_user_by_email(email):
            session.pop("signup_email", None)
            flash("An account with this email already exists. Please log in.", "error")
            return redirect(url_for("login"))

        user_id = database.create_user(
            details["full_name"], email, details["password_hash"]
        )

        session.pop("signup_email", None)

        user = database.get_user_by_id(user_id)

        return finish_login(
            user, "",
            welcome=f"Welcome to {config.APP_NAME}! Your email is verified. 💜"
        )

    return render_template(
        "register_verify.html",
        email=email,
        email_masked=verification.mask_email(email),
        terminal_mode=mailer.delivers_to_terminal()
    )


@auth_bp.route("/register/resend", methods=["POST"])
def register_resend():
    email = _signup_email()

    if email is None:
        flash("Please start creating your account again.", "error")
        return redirect(url_for("register"))

    try:
        verification.send_code(
            "signup", email, "to finish creating your account"
        )
        flash("We sent you a new code.", "success")
    except verification.CodeError as error:
        flash(str(error), "error")

    return redirect(url_for("auth_flow.register_verify"))


@auth_bp.route("/register/cancel", methods=["POST"])
def register_cancel():
    email = session.pop("signup_email", None)

    if isinstance(email, str):
        database.delete_email_code("signup", email)

    return redirect(url_for("register"))


# =========================================
# FORGOT PASSWORD (EMAIL CODE)
# =========================================

RESET_PURPOSE = "reset"
RESET_SESSION_SECONDS = 30 * 60

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _reset_email():
    """The address the person asked a reset code for (this browser only)."""

    email = session.get("reset_email")
    started = session.get("reset_started")

    if (
        not isinstance(email, str)
        or not isinstance(started, (int, float))
        or time.time() - started > RESET_SESSION_SECONDS
    ):
        return None

    return email


def _clear_reset():
    session.pop("reset_email", None)
    session.pop("reset_started", None)


def _send_reset_code(email):
    """
    Email a reset code when an account exists. Nothing visible changes
    when it does not, so this cannot be used to find out who has an
    account. Cooldown and hourly limits are applied silently for the
    same reason.
    """

    user = database.get_user_by_email(email)

    if user is None:
        return

    try:
        verification.send_code(
            RESET_PURPOSE, email, "to reset your password",
            user_id=user["id"]
        )
    except verification.CodeError:
        pass


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        ip = request.remote_addr or "unknown"

        if not email or len(email) > 254 or not _EMAIL_PATTERN.match(email):
            flash("Please enter a valid email address.", "error")
            return redirect(url_for("auth_flow.forgot_password"))

        if database.is_login_rate_limited(
            "forgot-form", ip,
            max_attempts=10, window_seconds=3600, max_ip_attempts=30
        ):
            flash(
                "Too many requests. Please try again in an hour.",
                "error"
            )
            return redirect(url_for("auth_flow.forgot_password"))

        database.record_failed_login("forgot-form", ip)

        # Same answer for everyone, so check this before looking anyone up.
        if not mailer.can_deliver():
            flash(
                "This server cannot send email yet, so passwords cannot "
                "be reset by email. The site owner needs to set up email "
                "(see DEPLOYMENT.md).",
                "error"
            )
            return redirect(url_for("auth_flow.forgot_password"))

        database.delete_expired_email_codes()
        _send_reset_code(email)

        session["reset_email"] = email
        session["reset_started"] = time.time()

        flash(
            "If an account exists for that email, we sent a 6-digit "
            "code to it.",
            "success"
        )

        return redirect(url_for("auth_flow.reset_password"))

    return render_template("forgot_password.html")


@auth_bp.route("/forgot-password/reset", methods=["GET", "POST"])
def reset_password():
    email = _reset_email()

    if email is None:
        flash("Please start again to reset your password.", "error")
        return redirect(url_for("auth_flow.forgot_password"))

    if request.method == "POST":
        code = request.form.get("code", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        # The password is checked first, so a typo here does not use up
        # one of the five tries allowed for the code.
        problem = None

        if not new_password or not confirm_password:
            problem = "Please complete all fields."
        elif len(new_password) < 8:
            problem = "Your password must contain at least 8 characters."
        elif len(new_password) > config.MAX_PASSWORD_LENGTH:
            problem = (
                "Your password must not exceed "
                f"{config.MAX_PASSWORD_LENGTH} characters."
            )
        elif new_password != confirm_password:
            problem = "Your passwords do not match."

        if problem:
            flash(problem, "error")
            return redirect(url_for("auth_flow.reset_password"))

        try:
            row = verification.check_code(RESET_PURPOSE, email, code)
        except verification.CodeError as error:
            flash(str(error), "error")
            return redirect(url_for("auth_flow.reset_password"))

        user = database.get_user_by_id(row["user_id"]) if row["user_id"] else None

        if user is None or user["email"].lower() != email:
            flash(
                "That code has expired. Please start again.",
                "error"
            )
            _clear_reset()
            return redirect(url_for("auth_flow.forgot_password"))

        new_version = database.update_user_password_hash(
            user["id"], generate_password_hash(new_password)
        )

        if new_version is None:
            flash(
                "We couldn't update your password. Please try again.",
                "error"
            )
            return redirect(url_for("auth_flow.forgot_password"))

        # Signs out every other browser (session version changed) and
        # makes trusted devices prove themselves again.
        database.delete_all_trusted_devices(user["id"])
        database.delete_email_code("login", email)
        database.clear_login_attempts(email, request.remote_addr or "unknown")

        session.clear()

        flash(
            "Your password has been reset. Please log in with your new "
            "password. 💜",
            "success"
        )

        return redirect(url_for("login"))

    return render_template(
        "reset_password.html",
        email_masked=verification.mask_email(email),
        terminal_mode=mailer.delivers_to_terminal()
    )


@auth_bp.route("/forgot-password/resend", methods=["POST"])
def reset_resend():
    email = _reset_email()

    if email is None:
        flash("Please start again to reset your password.", "error")
        return redirect(url_for("auth_flow.forgot_password"))

    ip = request.remote_addr or "unknown"

    if database.is_login_rate_limited(
        "forgot-form", ip,
        max_attempts=10, window_seconds=3600, max_ip_attempts=30
    ):
        flash("Too many requests. Please try again in an hour.", "error")
        return redirect(url_for("auth_flow.reset_password"))

    database.record_failed_login("forgot-form", ip)

    _send_reset_code(email)

    flash(
        "If an account exists for that email, we sent a new code. "
        "You can ask for one code per minute.",
        "success"
    )

    return redirect(url_for("auth_flow.reset_password"))


@auth_bp.route("/forgot-password/cancel", methods=["POST"])
def reset_cancel():
    email = _reset_email()

    if email:
        database.delete_email_code(RESET_PURPOSE, email)

    _clear_reset()

    return redirect(url_for("login"))
