"""
Everstory - email verification codes.

A code is a random 6-digit number. Only a keyed hash of it is stored, so
a copy of the database does not reveal live codes. Each code:

* expires after 10 minutes,
* allows 5 wrong tries, then must be re-sent,
* can be re-sent at most once a minute and 5 times an hour per address
  (and 15 times an hour per network address).
"""

import hashlib
import hmac
import secrets
import time

from flask import current_app, request

import config
import database
import mailer


class CodeError(Exception):
    """A problem the person can be told about."""


def new_code():
    return str(secrets.randbelow(10 ** config.CODE_LENGTH)).zfill(config.CODE_LENGTH)


def hash_code(purpose, email, code):
    key = current_app.secret_key
    key = key.encode("utf-8") if isinstance(key, str) else key

    return hmac.new(
        key,
        f"{purpose}:{email.strip().lower()}:{code}".encode("utf-8"),
        hashlib.sha256
    ).hexdigest()


def _client_ip():
    return request.remote_addr or "unknown"


def send_code(purpose, email, purpose_text, user_id=None, payload=None):
    """
    Create a fresh code and email it. Raises CodeError with a friendly
    message when the person must wait, or the email cannot be sent.
    """

    email = email.strip().lower()
    ip = _client_ip()
    now = time.time()

    existing = database.get_email_code(purpose, email)

    if existing and now - existing["last_sent_at"] < config.CODE_RESEND_SECONDS:
        wait = int(config.CODE_RESEND_SECONDS - (now - existing["last_sent_at"])) + 1
        raise CodeError(f"Please wait {wait} seconds before asking for another code.")

    rate_key = f"emailsend:{purpose}:{email}"

    if database.is_login_rate_limited(
        rate_key, ip,
        max_attempts=config.CODE_MAX_SENDS_PER_HOUR,
        window_seconds=3600,
        max_ip_attempts=config.CODE_MAX_SENDS_PER_HOUR * 3
    ):
        raise CodeError(
            "Too many codes were requested. Please try again in an hour."
        )

    if not mailer.can_deliver():
        raise CodeError(
            "This server cannot send email yet, so accounts cannot be "
            "verified. The site owner needs to set up email (see DEPLOYMENT.md)."
        )

    code = new_code()

    database.save_email_code(
        purpose, email, hash_code(purpose, email, code),
        config.CODE_LIFETIME_SECONDS, user_id=user_id, payload=payload
    )

    text, html = mailer.code_email(
        code, purpose_text, config.CODE_LIFETIME_SECONDS // 60
    )

    try:
        mailer.send_email(
            email, f"{code} is your {config.APP_NAME} code", text, html
        )
    except mailer.EmailNotConfigured as error:
        database.delete_email_code(purpose, email)
        raise CodeError(str(error)) from error
    except mailer.EmailSendError:
        database.delete_email_code(purpose, email)
        raise CodeError(
            "We could not send the email. Please check the address and "
            "try again in a moment."
        )

    database.record_failed_login(rate_key, ip)     # counts this send


def check_code(purpose, email, submitted):
    """
    Return the stored row when the code is right (and remove it, so it
    works once). Raises CodeError with a friendly message otherwise.
    """

    email = email.strip().lower()
    row = database.get_email_code(purpose, email)

    if row is None or row["expires_at"] < time.time():
        raise CodeError("That code has expired. Please ask for a new one.")

    if row["attempts"] >= config.CODE_MAX_ATTEMPTS:
        database.delete_email_code(purpose, email)
        raise CodeError("Too many wrong tries. Please ask for a new code.")

    submitted = "".join(ch for ch in (submitted or "") if ch.isdigit())

    expected = row["code_hash"]
    actual = hash_code(purpose, email, submitted)

    if len(submitted) != config.CODE_LENGTH or not hmac.compare_digest(expected, actual):
        database.add_email_code_attempt(purpose, email)
        left = config.CODE_MAX_ATTEMPTS - row["attempts"] - 1

        if left <= 0:
            database.delete_email_code(purpose, email)
            raise CodeError("Too many wrong tries. Please ask for a new code.")

        raise CodeError(f"That code is not right. {left} {'try' if left == 1 else 'tries'} left.")

    database.delete_email_code(purpose, email)

    return row


def mask_email(email):
    name, _, domain = email.partition("@")

    if len(name) <= 2:
        masked = name[:1] + "*"
    else:
        masked = name[0] + "*" * (len(name) - 2) + name[-1]

    return f"{masked}@{domain}"
