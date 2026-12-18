"""
Everstory self-check.

    python scripts/selfcheck.py

Runs the real photo / voice / video / time-capsule pipeline inside YOUR
Python, using a temporary database and folder (your diary is not touched),
and tells you exactly which step fails and why. If something is broken on
your computer, send the output of this command (it contains no private data).
"""

import io
import os
from datetime import datetime, timedelta
import platform
import re
import sqlite3
import sys
import tempfile
import traceback
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

# Use a throw-away data folder so nothing real is read or written.
WORK = Path(tempfile.mkdtemp(prefix="everstory_selfcheck_"))
os.environ["EVERSTORY_DATA_DIR"] = str(WORK)
os.environ["EVERSTORY_SECRET_KEY"] = "selfcheck-only-secret-key-0123456789abcdefghijk"
os.environ["EVERSTORY_DISABLE_FILE_LOG"] = "1"
os.environ["EVERSTORY_ENV"] = "development"
os.environ["EVERSTORY_EMAIL_BACKEND"] = "memory"

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
       b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xcf"
       b"\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82")
WEBM_AUDIO = b"\x1a\x45\xdf\xa3" + b"\x00" * 40 + b"A_OPUS" + b"\x00" * 3000
MP4_VIDEO = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 3000

results = []
NEXT_YEAR = (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d")


def step(name):
    def decorator(function):
        try:
            detail = function()
            results.append((name, True, detail or ""))
            print(f"  OK    {name}")
        except Exception:
            results.append((name, False, traceback.format_exc()))
            print(f"  FAIL  {name}")
            print("        " + traceback.format_exc().strip().replace("\n", "\n        "))
        return function
    return decorator


print("Everstory self-check")
print("  Python    :", sys.version.split()[0], "|", platform.platform())
print("  SQLite    :", sqlite3.sqlite_version)

try:
    import flask, werkzeug
    from importlib.metadata import version
    print("  Flask     :", version("flask"), "| Werkzeug:", version("werkzeug"))
except Exception:
    pass

print()

import database          # noqa: E402
import app as app_module  # noqa: E402

app = app_module.app
app.config["PROPAGATE_EXCEPTIONS"] = True      # show the real error, not a 500 page
client = app.test_client()


def csrf(path):
    html = client.get(path).get_data(as_text=True)
    found = (re.search(r'name="csrf_token" value="([^"]+)"', html)
             or re.search(r'name="csrf-token" content="([^"]+)"', html))
    assert found, f"no CSRF token on {path}"
    return found.group(1)


@step("database upgrade created every table")
def _():
    with database.get_connection() as c:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = {"users", "diary_entries", "entry_media", "time_capsules"} - tables
    assert not missing, f"missing tables: {missing}"


@step("create an account and log in")
def _():
    t = csrf("/register")
    client.post("/register", data={"csrf_token": t, "full_name": "Self Check", "email": "check@example.com",
                                   "password": "password123", "confirm_password": "password123"})
    # (account creation may need an email code; create directly if so)
    if database.get_user_by_email("check@example.com") is None:
        from werkzeug.security import generate_password_hash
        database.create_user("Self Check", "check@example.com", generate_password_hash("password123"))
    t = csrf("/login")
    r = client.post("/login", data={"csrf_token": t, "email": "check@example.com", "password": "password123"})
    assert r.status_code == 302, f"login returned {r.status_code}"


uid = None


@step("write a text memory")
def _():
    global uid
    uid = database.get_user_by_email("check@example.com")["id"]
    r = client.post("/api/entries", json={"client_id": "selfcheck-0001", "title": "t", "content": "c"},
                    headers={"X-CSRFToken": csrf("/settings")})
    assert r.status_code == 201, r.status_code


def post_entry(files):
    data = {"csrf_token": csrf("/entries/new"), "title": "With files", "content": "text"}
    data["media"] = [(io.BytesIO(b), n) for n, b in files]
    return client.post("/entries/new", data=data, content_type="multipart/form-data")


@step("memory with a photo (multipart upload)")
def _():
    r = post_entry([("photo.png", PNG)])
    assert r.status_code == 302, f"status {r.status_code}"


@step("memory with a voice note")
def _():
    r = post_entry([("voice-note.webm", WEBM_AUDIO)])
    assert r.status_code == 302, f"status {r.status_code}"


@step("memory with a video")
def _():
    r = post_entry([("clip.mp4", MP4_VIDEO)])
    assert r.status_code == 302, f"status {r.status_code}"


@step("memory with photo + voice + video together")
def _():
    r = post_entry([("a.png", PNG), ("b.webm", WEBM_AUDIO), ("c.mp4", MP4_VIDEO)])
    assert r.status_code == 302, f"status {r.status_code}"
    with database.get_connection() as c:
        n = c.execute("SELECT COUNT(*) FROM entry_media").fetchone()[0]
    assert n == 6, f"expected 6 stored attachments, found {n}"


@step("uploaded photo is served back to its owner")
def _():
    with database.get_connection() as c:
        mid = c.execute("SELECT id FROM entry_media WHERE kind='photo' LIMIT 1").fetchone()[0]
    r = client.get(f"/media/{mid}")
    assert r.status_code == 200 and r.mimetype == "image/png", f"{r.status_code} {r.mimetype}"


@step("time capsule (text only)")
def _():
    t = csrf("/capsules/new")
    r = client.post("/capsules/new", data={"csrf_token": t, "title": "Cap", "content": "later",
                                           "unlock_date": NEXT_YEAR, "unlock_time": "09:00"},
                    content_type="multipart/form-data")
    assert r.status_code == 302, f"status {r.status_code}"


@step("time capsule with a photo")
def _():
    t = csrf("/capsules/new")
    r = client.post("/capsules/new", data={"csrf_token": t, "title": "Cap2", "content": "later",
                                           "unlock_date": NEXT_YEAR, "unlock_time": "09:00",
                                           "media": (io.BytesIO(PNG), "p.png")},
                    content_type="multipart/form-data")
    assert r.status_code == 302, f"status {r.status_code}"


@step("edit a memory and add an attachment")
def _():
    with database.get_connection() as c:
        eid = c.execute("SELECT id FROM diary_entries ORDER BY id DESC LIMIT 1").fetchone()[0]
    t = csrf(f"/entries/{eid}/edit")
    r = client.post(f"/entries/{eid}/edit", data={"csrf_token": t, "title": "Edited", "content": "x",
                                                  "media": (io.BytesIO(PNG), "p.png")},
                    content_type="multipart/form-data")
    assert r.status_code == 302, f"status {r.status_code}"
    assert client.get(f"/entries/{eid}").status_code == 200


@step("memory page, list and capsule list render")
def _():
    for path in ("/dashboard", "/entries", "/capsules", "/calendar", "/settings", "/assistant"):
        r = client.get(path)
        assert r.status_code == 200, f"{path} -> {r.status_code}"


print()
failed = [r for r in results if not r[1]]

if failed:
    print(f"{len(failed)} step(s) FAILED. Please send everything printed above.")
    sys.exit(1)

print("All steps passed: uploads and time capsules work on this computer.")
print("If the website still shows an error, copy the red text from the terminal")
print("where you ran `python app.py` (it starts with 'Traceback').")
