"""
Everstory - sending email (verification codes).

Backends (EVERSTORY_EMAIL_BACKEND, see config.py):

    smtp     real email through your SMTP provider
    console  prints the message in the terminal (development only: you read
             the code there instead of in an inbox)
    memory   keeps messages in `mailer.outbox` (used by the tests)

Nothing here is ever sent to a third party except the SMTP server you
configure yourself.
"""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

import config

logger = logging.getLogger("everstory.mail")

# Messages kept by the "memory" backend. Tests read the code from here.
outbox = []


class EmailNotConfigured(Exception):
    """Real email delivery is needed but no SMTP server is configured."""


class EmailSendError(Exception):
    """The SMTP server refused or could not be reached."""


def can_deliver():
    """
    True when an email sent now would really reach a person's inbox,
    or when we are in a development setup that prints it instead.
    """

    backend = config.email_backend()

    if backend == "smtp":
        return bool(config.smtp_settings()["host"])

    if backend == "memory":
        return True

    # "console": acceptable while developing, never on a live site.
    return not config.IS_PRODUCTION


def delivers_to_terminal():
    return config.email_backend() == "console"


def send_email(to_address, subject, text_body, html_body=None):
    backend = config.email_backend()

    if backend == "memory":
        outbox.append({
            "to": to_address, "subject": subject,
            "text": text_body, "html": html_body
        })
        return "memory"

    if backend == "console":
        if config.IS_PRODUCTION:
            raise EmailNotConfigured(
                "Email delivery is not configured. Set EVERSTORY_SMTP_HOST "
                "(see DEPLOYMENT.md)."
            )

        print()
        print("=" * 64)
        print(f"  [Everstory email - development mode, nothing was sent]")
        print(f"  To:      {to_address}")
        print(f"  Subject: {subject}")
        print("-" * 64)
        print("  " + text_body.strip().replace("\n", "\n  "))
        print("=" * 64)
        print(flush=True)
        return "console"

    settings = config.smtp_settings()

    if not settings["host"]:
        raise EmailNotConfigured(
            "Email delivery is not configured. Set EVERSTORY_SMTP_HOST "
            "(see DEPLOYMENT.md)."
        )

    sender = settings["sender"] or settings["user"] or "no-reply@localhost"

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr((config.APP_NAME, sender))
    message["To"] = to_address
    message["Message-ID"] = make_msgid()
    message.set_content(text_body)

    if html_body:
        message.add_alternative(html_body, subtype="html")

    try:
        if settings["security"] == "ssl":
            server = smtplib.SMTP_SSL(
                settings["host"], settings["port"], timeout=20,
                context=ssl.create_default_context()
            )
        else:
            server = smtplib.SMTP(settings["host"], settings["port"], timeout=20)

        try:
            server.ehlo()

            if settings["security"] == "starttls":
                server.starttls(context=ssl.create_default_context())
                server.ehlo()

            if settings["user"]:
                server.login(settings["user"], settings["password"] or "")

            server.send_message(message)
        finally:
            try:
                server.quit()
            except Exception:
                pass

    except (smtplib.SMTPException, OSError) as error:
        logger.exception("Could not send email to %s", to_address)
        raise EmailSendError(str(error)) from error

    return "smtp"


def code_email(code, purpose_text, minutes):
    """The text of a verification-code email."""

    text = (
        f"Your {config.APP_NAME} code is: {code}\n\n"
        f"Use it {purpose_text}. It expires in {minutes} minutes.\n\n"
        "If you did not ask for this, you can ignore this email. "
        "Nobody can use the code without your email account."
    )

    html = (
        f"<div style=\"font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        f"max-width:420px;margin:auto;padding:24px\">"
        f"<h2 style=\"margin:0 0 12px\">{config.APP_NAME}</h2>"
        f"<p>Your code is</p>"
        f"<p style=\"font-size:32px;letter-spacing:8px;font-weight:700;margin:8px 0 16px\">{code}</p>"
        f"<p>Use it {purpose_text}. It expires in {minutes} minutes.</p>"
        f"<p style=\"color:#777;font-size:13px\">If you did not ask for this, "
        f"you can ignore this email.</p></div>"
    )

    return text, html
