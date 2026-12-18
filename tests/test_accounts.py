"""
Everstory - tests for sign-up with email verification, the second check
when logging in from a new device (voice or emailed code, trusted
devices), and user profiles with profile pictures.

Each run uses its own temporary database and upload folder.
"""

import email
import io
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import unittest
import uuid

from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if not (
    os.environ.get("EVERSTORY_SECRET_KEY")
    or os.environ.get("ALAALA_SECRET_KEY")
):
    os.environ["EVERSTORY_SECRET_KEY"] = (
        "test-only-secret-key-never-use-in-production-0123456789"
    )

os.environ.setdefault("EVERSTORY_EMAIL_BACKEND", "memory")
os.environ.setdefault("EVERSTORY_DISABLE_FILE_LOG", "1")
os.environ["EVERSTORY_TESTING"] = "1"

import database

_saved_database_path = [database.DATABASE_PATH]
_temp_database_path = (
    Path(tempfile.gettempdir()) / f"everstory_accounts_{uuid.uuid4().hex}.db"
)

database.DATABASE_PATH = _temp_database_path
database.initialize_database()

import app as app_module
import config
import mailer
import verification
import voiceprint

from werkzeug.security import generate_password_hash

flask_app = app_module.app

PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xcf"
    b"\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
)

CHROME_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
SAFARI_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 "
    "Safari/604.1"
)


def setUpModule():
    _saved_database_path[0] = database.DATABASE_PATH
    database.DATABASE_PATH = _temp_database_path
    database.initialize_database()
    flask_app.config["UPLOAD_FOLDER"] = tempfile.mkdtemp(prefix="everstory_acc_")


def tearDownModule():
    database.DATABASE_PATH = _saved_database_path[0]

    for suffix in ("", "-wal", "-shm"):
        Path(str(_temp_database_path) + suffix).unlink(missing_ok=True)


def csrf_from(client, path):
    page = client.get(path).get_data(as_text=True)
    match = (
        re.search(r'name="csrf_token" value="([^"]+)"', page)
        or re.search(r'name="csrf-token" content="([^"]+)"', page)
    )
    assert match, f"No CSRF token found on {path}"
    return match.group(1)


def last_code():
    return re.search(r"code is: (\d{6})", mailer.outbox[-1]["text"]).group(1)


def vector(offset=0.0, jitter=0.0, seed=0):
    import random
    rnd = random.Random(seed)
    base = [(i + 1) * 0.1 for i in range(28)]
    return [
        v + offset + (rnd.uniform(-jitter, jitter) if jitter else 0.0)
        for v in base
    ]


class AccountTestCase(unittest.TestCase):

    def setUp(self):
        database.DATABASE_PATH = _temp_database_path
        mailer.outbox.clear()
        self.client = flask_app.test_client()

        # Every test client shares one IP address, and the app (rightly)
        # limits attempts per address, so each test starts with a clean slate.
        with database.get_connection() as connection:
            connection.execute("DELETE FROM login_attempts")

    def new_email(self):
        return f"{uuid.uuid4().hex[:10]}@example.com"

    def make_user(self, email_address=None, with_voice=False):
        email_address = email_address or self.new_email()
        user_id = database.create_user(
            "Test Person", email_address, generate_password_hash("password123")
        )

        if with_voice:
            template = voiceprint.build_template(
                [vector(jitter=0.02, seed=i) for i in range(3)]
            )
            database.save_voice_profile(user_id, json.dumps(template), 3)

        return user_id, email_address

    def login(self, client, email_address, **headers):
        token = csrf_from(client, "/login")
        return client.post("/login", data={
            "csrf_token": token, "email": email_address,
            "password": "password123"
        }, headers=headers)

    def start_signup(self, client=None, email_address=None, **overrides):
        client = client or self.client
        email_address = email_address or self.new_email()
        data = {
            "csrf_token": csrf_from(client, "/register"),
            "full_name": "New Person", "email": email_address,
            "password": "password123", "confirm_password": "password123"
        }
        data.update(overrides)
        return client.post("/register", data=data), email_address

    def submit_code(self, client, code):
        token = csrf_from(client, "/register/verify")
        return client.post("/register/verify", data={
            "csrf_token": token, "code": code
        })


# ============================================================
class SignupVerificationTests(AccountTestCase):

    def test_no_account_exists_until_the_code_is_entered(self):
        response, address = self.start_signup()

        self.assertEqual(response.status_code, 302)
        self.assertIn("/register/verify", response.headers["Location"])
        self.assertIsNone(database.get_user_by_email(address))
        self.assertEqual(len(mailer.outbox), 1)
        self.assertEqual(mailer.outbox[0]["to"], address)

        response = self.submit_code(self.client, last_code())
        self.assertEqual(response.status_code, 302)
        self.assertIsNotNone(database.get_user_by_email(address))

    def test_verified_signup_logs_the_person_in(self):
        _response, address = self.start_signup()
        response = self.submit_code(self.client, last_code())

        self.assertTrue(response.headers["Location"].endswith("/dashboard"))
        self.assertEqual(self.client.get("/dashboard").status_code, 200)

    def test_wrong_code_does_not_create_the_account(self):
        _response, address = self.start_signup()
        real = last_code()
        wrong = "000000" if real != "000000" else "111111"

        response = self.submit_code(self.client, wrong)
        self.assertIn("/register/verify", response.headers["Location"])
        self.assertIsNone(database.get_user_by_email(address))

        # ...and the right one still works afterwards.
        self.submit_code(self.client, real)
        self.assertIsNotNone(database.get_user_by_email(address))

    def test_a_code_works_only_once(self):
        _response, address = self.start_signup()
        code = last_code()
        self.submit_code(self.client, code)

        again = flask_app.test_client()
        again.get("/register")
        with again.session_transaction() as session:
            session["signup_email"] = address

        self.assertIn("/register", again.get("/register/verify").headers["Location"])

    def test_code_expires(self):
        _response, address = self.start_signup()
        code = last_code()

        with database.get_connection() as connection:
            connection.execute(
                "UPDATE email_codes SET expires_at = ? WHERE email = ?",
                (time.time() - 5, address)
            )

        response = self.submit_code(self.client, code)
        self.assertIsNone(database.get_user_by_email(address))
        page = self.client.get(response.headers["Location"]).get_data(as_text=True)
        self.assertIn("expired", page)

    def test_five_wrong_tries_burn_the_code(self):
        _response, address = self.start_signup()
        real = last_code()
        wrong = "000000" if real != "000000" else "111111"

        for _ in range(5):
            self.submit_code(self.client, wrong)

        # The code is burned: the verify page sends the person back to start
        # again, and the right code no longer creates anything.
        response = self.client.get("/register/verify")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/register"))
        self.assertIsNone(database.get_user_by_email(address))
        self.assertIsNone(database.get_email_code("signup", address))

    def test_the_code_is_not_stored_in_plain_text(self):
        _response, address = self.start_signup()
        code = last_code()

        with database.get_connection() as connection:
            row = connection.execute(
                "SELECT * FROM email_codes WHERE email = ?", (address,)
            ).fetchone()

        self.assertNotIn(code, " ".join(str(v) for v in dict(row).values()))
        self.assertEqual(len(row["code_hash"]), 64)
        self.assertNotIn("password123", row["payload"])

    def test_resend_has_a_cooldown(self):
        _response, address = self.start_signup()
        token = csrf_from(self.client, "/register/verify")
        self.client.post("/register/resend", data={"csrf_token": token})
        self.assertEqual(len(mailer.outbox), 1)

        with database.get_connection() as connection:
            connection.execute(
                "UPDATE email_codes SET last_sent_at = ? WHERE email = ?",
                (time.time() - 120, address)
            )

        token = csrf_from(self.client, "/register/verify")
        self.client.post("/register/resend", data={"csrf_token": token})
        self.assertEqual(len(mailer.outbox), 2)

        # the new code replaces the old one
        self.submit_code(self.client, last_code())
        self.assertIsNotNone(database.get_user_by_email(address))

    def test_too_many_codes_per_hour_are_refused(self):
        address = self.new_email()

        for _ in range(7):
            client = flask_app.test_client()
            self.start_signup(client, address)

            with database.get_connection() as connection:
                connection.execute(
                    "UPDATE email_codes SET last_sent_at = ? WHERE email = ?",
                    (time.time() - 120, address)
                )

        self.assertLessEqual(len(mailer.outbox), config.CODE_MAX_SENDS_PER_HOUR)

    def test_existing_email_gets_no_code(self):
        _user_id, address = self.make_user()
        response, _address = self.start_signup(email_address=address)

        self.assertIn("/register", response.headers["Location"])
        self.assertNotIn("/verify", response.headers["Location"])
        self.assertEqual(len(mailer.outbox), 0)

    def test_verify_page_needs_a_started_signup(self):
        response = self.client.get("/register/verify")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/register"))

    def test_cancel_removes_the_pending_signup(self):
        _response, address = self.start_signup()
        token = csrf_from(self.client, "/register/verify")
        self.client.post("/register/cancel", data={"csrf_token": token})

        self.assertIsNone(database.get_email_code("signup", address))

    def test_email_is_checked_and_password_rules_still_apply(self):
        for overrides in ({"email": "not-an-email"},
                          {"password": "short", "confirm_password": "short"},
                          {"confirm_password": "different123"},
                          {"full_name": "x" * 101}):
            mailer.outbox.clear()
            self.start_signup(**overrides)
            self.assertEqual(len(mailer.outbox), 0, overrides)

    def test_live_site_without_email_setup_refuses_to_skip_verification(self):
        with mock.patch.dict(os.environ, {"EVERSTORY_EMAIL_BACKEND": "console"}), \
             mock.patch.object(config, "IS_PRODUCTION", True):
            response, address = self.start_signup()
            page = self.client.get(response.headers["Location"]).get_data(as_text=True)

        self.assertIn("cannot send email", page)
        self.assertIsNone(database.get_user_by_email(address))
        self.assertIsNone(database.get_email_code("signup", address))

    def test_development_console_backend_prints_the_code(self):
        with mock.patch.dict(os.environ, {"EVERSTORY_EMAIL_BACKEND": "console"}), \
             mock.patch("builtins.print") as printed:
            self.start_signup()

        text = " ".join(str(c.args[0]) for c in printed.call_args_list if c.args)
        self.assertRegex(text, r"code is: \d{6}")
        self.assertIn("nothing was sent", text)


# ============================================================
class SmtpDeliveryTests(AccountTestCase):
    """A real SMTP conversation with a tiny local mail server."""

    def test_message_is_delivered_over_smtp(self):
        received = []
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]

        def serve():
            connection, _ = server.accept()
            reader = connection.makefile("rb")
            connection.sendall(b"220 sink ready\r\n")
            data_mode, lines = False, []

            while True:
                line = reader.readline()
                if not line:
                    break
                if data_mode:
                    if line == b".\r\n":
                        received.append(b"".join(lines))
                        data_mode = False
                        connection.sendall(b"250 queued\r\n")
                    else:
                        lines.append(line)
                    continue
                command = line.upper()
                if command.startswith((b"EHLO", b"HELO")):
                    connection.sendall(b"250 sink\r\n")
                elif command.startswith(b"DATA"):
                    data_mode = True
                    connection.sendall(b"354 go\r\n")
                elif command.startswith(b"QUIT"):
                    connection.sendall(b"221 bye\r\n")
                    break
                else:
                    connection.sendall(b"250 ok\r\n")

            connection.close()
            server.close()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()

        settings = {
            "EVERSTORY_EMAIL_BACKEND": "smtp",
            "EVERSTORY_SMTP_HOST": "127.0.0.1",
            "EVERSTORY_SMTP_PORT": str(port),
            "EVERSTORY_SMTP_SECURITY": "none",
            "EVERSTORY_SMTP_FROM": "diary@example.com",
        }

        with mock.patch.dict(os.environ, settings):
            self.assertEqual(
                mailer.send_email("friend@example.com", "Hello", "Body text", "<p>Body</p>"),
                "smtp"
            )

        thread.join(timeout=5)
        self.assertEqual(len(received), 1)

        message = email.message_from_bytes(received[0])
        self.assertEqual(message["To"], "friend@example.com")
        self.assertEqual(message["Subject"], "Hello")
        self.assertIn("diary@example.com", message["From"])
        self.assertIn("Body text", message.get_payload(0).get_payload())

    def test_unreachable_smtp_gives_a_friendly_error(self):
        settings = {
            "EVERSTORY_EMAIL_BACKEND": "smtp",
            "EVERSTORY_SMTP_HOST": "127.0.0.1",
            "EVERSTORY_SMTP_PORT": "1",
            "EVERSTORY_SMTP_SECURITY": "none",
        }

        with mock.patch.dict(os.environ, settings):
            response, address = self.start_signup()
            page = self.client.get(response.headers["Location"]).get_data(as_text=True)

        self.assertIn("could not send the email", page.lower())
        self.assertIsNone(database.get_user_by_email(address))
        self.assertIsNone(database.get_email_code("signup", address))


# ============================================================
class NewDeviceLoginTests(AccountTestCase):

    def voice_payload(self, **overrides):
        body = {"features": vector(jitter=0.02, seed=99), "voiced_ms": 1500,
                "remember": True}
        body.update(overrides)
        return body

    def post_voice(self, client, agent=None, **overrides):
        token = csrf_from(client, "/login/verify")
        headers = {"X-CSRFToken": token}

        if agent:
            headers["User-Agent"] = agent

        return client.post(
            "/api/login/voice", json=self.voice_payload(**overrides),
            headers=headers
        )

    def test_people_without_voice_unlock_log_in_normally(self):
        _id, address = self.make_user()
        response = self.login(self.client, address)
        self.assertTrue(response.headers["Location"].endswith("/dashboard"))

    def test_new_device_must_pass_a_second_check(self):
        _id, address = self.make_user(with_voice=True)
        response = self.login(self.client, address)

        self.assertIn("/login/verify", response.headers["Location"])

        # Not logged in yet: private pages stay closed.
        for path in ("/dashboard", "/entries", "/settings", "/profile"):
            self.assertEqual(self.client.get(path).status_code, 302, path)

        self.assertEqual(self.client.get("/login/verify").status_code, 200)

    def test_matching_voice_completes_the_login_and_trusts_the_device(self):
        _id, address = self.make_user(with_voice=True)
        self.login(self.client, address)

        response = self.post_voice(self.client)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])
        self.assertEqual(self.client.get("/dashboard").status_code, 200)

        cookie = response.headers.get("Set-Cookie", "")
        self.assertIn(config.DEVICE_COOKIE_NAME, cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

        # Log out, log in again on the same browser: no second check now.
        token = csrf_from(self.client, "/settings")
        self.client.post("/logout", data={"csrf_token": token})
        response = self.login(self.client, address)
        self.assertTrue(response.headers["Location"].endswith("/dashboard"))

    def test_not_trusting_the_device_asks_again_next_time(self):
        _id, address = self.make_user(with_voice=True)
        self.login(self.client, address)
        response = self.post_voice(self.client, remember=False)
        self.assertTrue(response.get_json()["ok"])
        self.assertNotIn(config.DEVICE_COOKIE_NAME, response.headers.get("Set-Cookie", ""))

        token = csrf_from(self.client, "/settings")
        self.client.post("/logout", data={"csrf_token": token})
        response = self.login(self.client, address)
        self.assertIn("/login/verify", response.headers["Location"])

    def test_wrong_voice_is_rejected_and_rate_limited(self):
        _id, address = self.make_user(with_voice=True)
        self.login(self.client, address)

        codes = []
        for _ in range(8):
            response = self.post_voice(
                self.client, features=vector(offset=3.0)
            )
            codes.append(response.status_code)
            self.assertFalse(response.get_json()["ok"])
            self.assertNotIn("distance", response.get_data(as_text=True))

        self.assertIn(429, codes)
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

    def test_email_code_is_the_fallback(self):
        _id, address = self.make_user(with_voice=True)
        self.login(self.client, address)

        token = csrf_from(self.client, "/login/verify")
        self.client.post("/login/verify/email/send", data={"csrf_token": token})
        self.assertEqual(mailer.outbox[-1]["to"], address)

        token = csrf_from(self.client, "/login/verify")
        wrong = self.client.post("/login/verify/email", data={
            "csrf_token": token, "code": "000000"
        })
        self.assertIn("/login/verify", wrong.headers["Location"])
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

        token = csrf_from(self.client, "/login/verify")
        right = self.client.post("/login/verify/email", data={
            "csrf_token": token, "code": last_code(), "remember": "1"
        })
        self.assertTrue(right.headers["Location"].endswith("/dashboard"))
        self.assertIn(config.DEVICE_COOKIE_NAME, right.headers.get("Set-Cookie", ""))
        self.assertEqual(self.client.get("/dashboard").status_code, 200)

    def test_pending_login_expires(self):
        _id, address = self.make_user(with_voice=True)
        self.login(self.client, address)

        with self.client.session_transaction() as session:
            session["pending_started"] = time.time() - 3600

        response = self.client.get("/login/verify")
        self.assertTrue(response.headers["Location"].endswith("/login"))
        self.assertEqual(self.post_voice_expired().status_code, 401)

    def post_voice_expired(self):
        return self.client.post(
            "/api/login/voice", json=self.voice_payload(),
            headers={"X-CSRFToken": csrf_from(self.client, "/login")}
        )

    def test_a_trusted_device_is_trusted_for_that_person_only(self):
        _a, address_a = self.make_user(with_voice=True)
        _b, address_b = self.make_user(with_voice=True)

        self.login(self.client, address_a)
        self.post_voice(self.client)

        token = csrf_from(self.client, "/settings")
        self.client.post("/logout", data={"csrf_token": token})

        # The same browser (with person A's device cookie) logs in as B.
        response = self.login(self.client, address_b)
        self.assertIn("/login/verify", response.headers["Location"])

    def test_changing_the_password_forgets_trusted_devices(self):
        user_id, address = self.make_user(with_voice=True)
        self.login(self.client, address)
        self.post_voice(self.client)
        self.assertEqual(len(database.list_trusted_devices(user_id)), 1)

        token = csrf_from(self.client, "/settings")
        self.client.post("/settings/change-password", data={
            "csrf_token": token, "current_password": "password123",
            "new_password": "another-password-456",
            "confirm_password": "another-password-456"
        })

        self.assertEqual(database.list_trusted_devices(user_id), [])

    def test_trusted_devices_can_be_listed_and_removed(self):
        user_id, address = self.make_user(with_voice=True)
        self.login(self.client, address)
        self.post_voice(self.client, agent=CHROME_WINDOWS)

        device = database.list_trusted_devices(user_id)[0]
        self.assertEqual(device["label"], "Chrome on Windows")

        page = self.client.get("/settings").get_data(as_text=True)
        self.assertIn("Chrome on Windows", page)
        self.assertIn("THIS DEVICE", page)

        token = csrf_from(self.client, "/settings")
        self.client.post(
            f"/settings/devices/{device['id']}/remove", data={"csrf_token": token}
        )
        self.assertEqual(database.list_trusted_devices(user_id), [])

    def test_nobody_can_remove_someone_elses_device(self):
        owner_id, address = self.make_user(with_voice=True)
        self.login(self.client, address)
        self.post_voice(self.client)
        device = database.list_trusted_devices(owner_id)[0]

        _other_id, other_address = self.make_user()
        stranger = flask_app.test_client()
        self.login(stranger, other_address)
        token = csrf_from(stranger, "/settings")
        stranger.post(
            f"/settings/devices/{device['id']}/remove", data={"csrf_token": token}
        )

        self.assertEqual(len(database.list_trusted_devices(owner_id)), 1)

    def test_voice_unlock_is_refused_when_the_fallback_cannot_work(self):
        user_id, address = self.make_user()
        self.login(self.client, address)
        samples = [
            {"features": vector(jitter=0.02, seed=i), "voiced_ms": 1500}
            for i in range(3)
        ]

        with mock.patch.dict(os.environ, {"EVERSTORY_EMAIL_BACKEND": "console"}), \
             mock.patch.object(config, "IS_PRODUCTION", True):
            token = csrf_from(self.client, "/settings")
            response = self.client.post(
                "/api/voice/enroll",
                json={"password": "password123", "samples": samples},
                headers={"X-CSRFToken": token}
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("locked out", response.get_json()["message"])
        self.assertIsNone(database.get_voice_profile(user_id))

    def test_device_names_are_friendly(self):
        _id, address = self.make_user(with_voice=True)
        client = flask_app.test_client()
        self.login(client, address)
        self.post_voice(client, agent=SAFARI_IPHONE)
        self.assertEqual(
            database.list_trusted_devices(
                database.get_user_by_email(address)["id"]
            )[0]["label"],
            "Safari on iPhone"
        )

    def test_second_check_endpoints_need_a_pending_login(self):
        token = csrf_from(self.client, "/login")
        for path, kwargs in (
            ("/api/login/voice", {"json": self.voice_payload()}),
            ("/login/verify/email/send", {"data": {"csrf_token": token}}),
            ("/login/verify/email", {"data": {"csrf_token": token, "code": "123456"}}),
        ):
            headers = {"X-CSRFToken": token} if "json" in kwargs else {}
            response = self.client.post(path, headers=headers, **kwargs)
            self.assertIn(response.status_code, (302, 401), path)
            self.assertEqual(self.client.get("/dashboard").status_code, 302)


# ============================================================
class ProfileTests(AccountTestCase):

    def setUp(self):
        super().setUp()
        self.user_id, self.address = self.make_user()
        self.login(self.client, self.address)

    def save_profile(self, client=None, **fields):
        client = client or self.client
        data = {"csrf_token": csrf_from(client, "/profile/edit"),
                "full_name": "Maria Santos", "handle": "", "bio": ""}
        data.update(fields)
        return client.post("/profile/edit", data=data)

    def test_name_handle_and_bio_are_saved(self):
        response = self.save_profile(
            full_name="Maria Santos", handle="@Maria.S", bio="Writing it all down."
        )
        self.assertEqual(response.status_code, 302)

        user = database.get_user_by_id(self.user_id)
        self.assertEqual(
            (user["full_name"], user["handle"], user["bio"]),
            ("Maria Santos", "maria.s", "Writing it all down.")
        )

        page = self.client.get("/profile").get_data(as_text=True)
        self.assertIn("@maria.s", page)
        self.assertIn("Writing it all down.", page)

    def test_handles_must_be_unique_and_valid(self):
        self.save_profile(handle="maria")

        _id, other_address = self.make_user()
        other = flask_app.test_client()
        self.login(other, other_address)

        self.assertEqual(self.save_profile(other, handle="MARIA").status_code, 400)

        for bad in ("ab", "a" * 25, "has space", ".dot", "dot.", "two..dots", "emoji😀", "a/b"):
            self.assertEqual(self.save_profile(other, handle=bad).status_code, 400, bad)

        self.assertIsNone(database.get_user_by_id(
            database.get_user_by_email(other_address)["id"])["handle"])

    def test_empty_or_oversized_fields_are_rejected(self):
        self.assertEqual(self.save_profile(full_name="  ").status_code, 400)
        self.assertEqual(self.save_profile(full_name="x" * 51).status_code, 400)
        self.assertEqual(self.save_profile(bio="x" * 161).status_code, 400)
        self.assertEqual(database.get_user_by_id(self.user_id)["full_name"], "Test Person")

    def test_profile_text_is_escaped(self):
        self.save_profile(full_name="<b>Bold</b>", bio="<script>alert(1)</script>")
        page = self.client.get("/profile").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def upload(self, name, data, client=None):
        client = client or self.client
        token = csrf_from(client, "/profile/edit")
        return client.post(
            "/profile/avatar",
            data={"csrf_token": token, "avatar": (io.BytesIO(data), name)},
            content_type="multipart/form-data"
        )

    def test_profile_picture_upload_serve_replace_and_remove(self):
        self.assertEqual(self.client.get("/me/avatar").status_code, 404)

        self.upload("me.png", PNG_BYTES)
        user = database.get_user_by_id(self.user_id)
        self.assertRegex(user["avatar_name"], r"^[0-9a-f]{32}\.png$")

        response = self.client.get("/me/avatar")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/png")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        response.close()

        first = user["avatar_name"]
        self.upload("again.png", PNG_BYTES)
        second = database.get_user_by_id(self.user_id)["avatar_name"]
        self.assertNotEqual(first, second)

        with flask_app.app_context():
            from media import stored_file_path
            self.assertFalse(stored_file_path(self.user_id, first).exists())
            self.assertTrue(stored_file_path(self.user_id, second).exists())

        token = csrf_from(self.client, "/profile/edit")
        self.client.post("/profile/avatar/remove", data={"csrf_token": token})
        self.assertIsNone(database.get_user_by_id(self.user_id)["avatar_name"])
        self.assertEqual(self.client.get("/me/avatar").status_code, 404)

    def test_bad_pictures_are_rejected(self):
        for name, data in (
            ("evil.png", b"<html><script>alert(1)</script></html>"),
            ("evil.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>"),
            ("empty.png", b""),
            ("huge.png", PNG_BYTES + b"\x00" * (config.AVATAR_MAX_BYTES + 10)),
            ("clip.webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 40 + b"A_OPUS" + b"\x00" * 100),
        ):
            self.upload(name, data)
            self.assertIsNone(
                database.get_user_by_id(self.user_id)["avatar_name"], name
            )

    def test_pictures_are_private_to_their_owner(self):
        self.upload("me.png", PNG_BYTES)
        anonymous = flask_app.test_client()
        self.assertEqual(anonymous.get("/me/avatar").status_code, 302)

        _id, other_address = self.make_user()
        other = flask_app.test_client()
        self.login(other, other_address)
        self.assertEqual(other.get("/me/avatar").status_code, 404)

    def test_profile_tabs_show_memories_favorites_and_media(self):
        first = database.create_entry(self.user_id, "Beach day", "Sun and sand")
        database.create_entry(self.user_id, "Quiet day", "Nothing much")
        database.set_entry_favorite(first, self.user_id, True)
        database.create_media(
            self.user_id, "photo", "a.png", "a" * 32 + ".png", "image/png", 10,
            entry_id=first
        )

        memories = self.client.get("/profile").get_data(as_text=True)
        self.assertIn("Beach day", memories)
        self.assertIn("Quiet day", memories)
        self.assertIn("<b>2</b> memories", memories)

        favorites = self.client.get("/profile?tab=favorites").get_data(as_text=True)
        self.assertIn("Beach day", favorites)
        self.assertNotIn("Quiet day", favorites)

        media = self.client.get("/profile?tab=media").get_data(as_text=True)
        self.assertIn('class="media-grid"', media)

        self.assertEqual(self.client.get("/profile?tab=nonsense").status_code, 200)

    def test_profile_pages_require_login(self):
        anonymous = flask_app.test_client()
        for path in ("/profile", "/profile/edit", "/me/avatar"):
            response = anonymous.get(path)
            self.assertEqual(response.status_code, 302, path)

    def test_profile_changes_need_csrf(self):
        for path in ("/profile/edit", "/profile/avatar", "/profile/avatar/remove"):
            self.assertEqual(self.client.post(path, data={"full_name": "x"}).status_code, 400)


# ============================================================
class ForgotPasswordTests(AccountTestCase):

    def ask_for_code(self, client, address):
        token = csrf_from(client, "/forgot-password")
        return client.post("/forgot-password", data={
            "csrf_token": token, "email": address
        })

    def submit_reset(self, client, code, password="brand-new-pass-1",
                     confirm=None):
        token = csrf_from(client, "/forgot-password/reset")
        return client.post("/forgot-password/reset", data={
            "csrf_token": token, "code": code, "new_password": password,
            "confirm_password": password if confirm is None else confirm
        })

    def can_log_in(self, address, password):
        client = flask_app.test_client()
        token = csrf_from(client, "/login")
        response = client.post("/login", data={
            "csrf_token": token, "email": address, "password": password
        })
        return response.headers["Location"].endswith("/dashboard")

    def test_login_page_links_to_forgot_password(self):
        html = self.client.get("/login").get_data(as_text=True)
        self.assertIn("/forgot-password", html)
        self.assertEqual(self.client.get("/forgot-password").status_code, 200)

    def test_full_reset_flow(self):
        _uid, address = self.make_user()

        response = self.ask_for_code(self.client, address)
        self.assertIn("/forgot-password/reset", response.headers["Location"])
        self.assertEqual(len(mailer.outbox), 1)
        self.assertEqual(mailer.outbox[0]["to"], address)

        response = self.submit_reset(self.client, last_code())
        self.assertTrue(response.headers["Location"].endswith("/login"))

        self.assertFalse(self.can_log_in(address, "password123"))
        self.assertTrue(self.can_log_in(address, "brand-new-pass-1"))

    def test_unknown_email_looks_exactly_the_same_and_sends_nothing(self):
        known = self.make_user()[1]
        a = self.ask_for_code(flask_app.test_client(), known)
        mailer.outbox.clear()
        b = self.ask_for_code(flask_app.test_client(), self.new_email())

        self.assertEqual(a.status_code, b.status_code)
        self.assertEqual(a.headers["Location"], b.headers["Location"])
        self.assertEqual(mailer.outbox, [])

        # The code page cannot be used to tell them apart either.
        client = flask_app.test_client()
        self.ask_for_code(client, self.new_email())
        response = self.submit_reset(client, "123456")
        self.assertIn("/forgot-password/reset", response.headers["Location"])

    def test_wrong_code_changes_nothing_and_five_tries_burn_it(self):
        _uid, address = self.make_user()
        self.ask_for_code(self.client, address)
        real = last_code()
        wrong = "000000" if real != "000000" else "111111"

        for _ in range(5):
            self.submit_reset(self.client, wrong)

        self.assertTrue(self.can_log_in(address, "password123"))

        # Even the right code no longer works after five wrong tries.
        self.submit_reset(self.client, real)
        self.assertTrue(self.can_log_in(address, "password123"))
        self.assertFalse(self.can_log_in(address, "brand-new-pass-1"))

    def test_code_works_once_and_expires(self):
        _uid, address = self.make_user()
        self.ask_for_code(self.client, address)
        code = last_code()
        self.submit_reset(self.client, code)

        # Used code, same browser: the reset session is gone.
        token = csrf_from(self.client, "/forgot-password")
        response = self.client.post("/forgot-password/reset", data={
            "csrf_token": token, "code": code,
            "new_password": "second-pass-22",
            "confirm_password": "second-pass-22"
        })
        self.assertIn("/forgot-password", response.headers["Location"])
        self.assertFalse(self.can_log_in(address, "second-pass-22"))

        # Expired code.
        other = self.make_user()[1]
        client = flask_app.test_client()
        self.ask_for_code(client, other)
        with database.get_connection() as connection:
            connection.execute(
                "UPDATE email_codes SET expires_at = ? WHERE email = ?",
                (time.time() - 5, other)
            )
        self.submit_reset(client, last_code())
        self.assertTrue(self.can_log_in(other, "password123"))

    def test_bad_new_password_does_not_use_up_a_code_try(self):
        _uid, address = self.make_user()
        self.ask_for_code(self.client, address)
        code = last_code()

        for password, confirm in (("short", "short"),
                                  ("long-enough-1", "different-2"),
                                  ("p" * 129, "p" * 129)):
            self.submit_reset(self.client, code, password, confirm)

        row = database.get_email_code("reset", address)
        self.assertEqual(row["attempts"], 0)
        self.assertTrue(self.can_log_in(address, "password123"))

        self.submit_reset(self.client, code)
        self.assertTrue(self.can_log_in(address, "brand-new-pass-1"))

    def test_reset_signs_out_other_devices_and_forgets_trusted_ones(self):
        user_id, address = self.make_user(with_voice=True)

        other = flask_app.test_client()
        other.set_cookie(config.DEVICE_COOKIE_NAME, "x")
        database.add_trusted_device(user_id, "a" * 64, "Chrome on Windows")
        with other.session_transaction() as s:
            s["user_id"] = user_id
            s["session_version"] = database.get_user_by_id(user_id)["session_version"]
            s["_last_activity"] = time.time()
        self.assertEqual(other.get("/dashboard").status_code, 200)

        self.ask_for_code(self.client, address)
        self.submit_reset(self.client, last_code())

        self.assertEqual(other.get("/dashboard").status_code, 302)
        self.assertEqual(database.list_trusted_devices(user_id), [])

    def test_reset_clears_a_login_lockout(self):
        _uid, address = self.make_user()
        for _ in range(5):
            database.record_failed_login(address, "127.0.0.1")
        self.assertTrue(database.is_login_rate_limited(address, "127.0.0.1"))

        self.ask_for_code(self.client, address)
        self.submit_reset(self.client, last_code())

        self.assertFalse(database.is_login_rate_limited(address, "127.0.0.1"))

    def test_resend_has_a_cooldown_and_hourly_limit(self):
        _uid, address = self.make_user()
        self.ask_for_code(self.client, address)
        self.assertEqual(len(mailer.outbox), 1)

        token = csrf_from(self.client, "/forgot-password/reset")
        self.client.post("/forgot-password/resend", data={"csrf_token": token})
        self.assertEqual(len(mailer.outbox), 1)      # inside the 60 s cooldown

        with database.get_connection() as connection:
            connection.execute("UPDATE email_codes SET last_sent_at = 0")
        self.client.post("/forgot-password/resend", data={"csrf_token": token})
        self.assertEqual(len(mailer.outbox), 2)

        # The new code is the one that works.
        self.submit_reset(self.client, last_code())
        self.assertTrue(self.can_log_in(address, "brand-new-pass-1"))

    def test_asking_for_codes_is_limited_per_address(self):
        _uid, address = self.make_user()

        for _ in range(12):
            self.ask_for_code(self.client, address)
            with database.get_connection() as connection:
                connection.execute("UPDATE email_codes SET last_sent_at = 0")

        self.assertLessEqual(len(mailer.outbox), config.CODE_MAX_SENDS_PER_HOUR)

    def test_reset_page_needs_a_started_request(self):
        response = self.client.get("/forgot-password/reset")
        self.assertIn("/forgot-password", response.headers["Location"])
        self.assertNotIn("/reset", response.headers["Location"])

    def test_cancel_removes_the_code(self):
        _uid, address = self.make_user()
        self.ask_for_code(self.client, address)
        token = csrf_from(self.client, "/forgot-password/reset")
        self.client.post("/forgot-password/cancel", data={"csrf_token": token})

        self.assertIsNone(database.get_email_code("reset", address))
        response = self.client.get("/forgot-password/reset")
        self.assertIn("/forgot-password", response.headers["Location"])

    def test_signup_and_reset_codes_do_not_mix(self):
        _uid, address = self.make_user()
        self.ask_for_code(self.client, address)
        code = last_code()

        # A reset code is useless as a login second-check code.
        self.assertIsNone(database.get_email_code("login", address))
        self.assertIsNotNone(database.get_email_code("reset", address))
        self.assertIsNotNone(code)

    def test_forms_need_csrf_and_pages_are_csp_clean(self):
        for path in ("/forgot-password", "/forgot-password/reset",
                     "/forgot-password/resend", "/forgot-password/cancel"):
            response = self.client.post(path, data={"email": "a@b.co"})
            self.assertEqual(response.status_code, 400, path)

        self.ask_for_code(self.client, self.make_user()[1])
        for path in ("/forgot-password", "/forgot-password/reset"):
            html = self.client.get(path).get_data(as_text=True)
            self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), path)
            self.assertIsNone(re.search(r'\sstyle="', html), path)

    def test_invalid_email_is_rejected_without_sending(self):
        for bad in ("nope", "a@b", "x" * 300 + "@example.com"):
            response = self.ask_for_code(self.client, bad)
            self.assertIn("/forgot-password", response.headers["Location"])
        self.assertEqual(mailer.outbox, [])

    def test_live_site_without_email_setup_says_so(self):
        _uid, address = self.make_user()
        with mock.patch.object(config, "IS_PRODUCTION", True), \
                mock.patch.object(config, "email_backend", return_value="console"):
            response = self.ask_for_code(self.client, address)
        self.assertTrue(response.headers["Location"].endswith("/forgot-password"))
        self.assertEqual(mailer.outbox, [])


if __name__ == "__main__":
    unittest.main()
