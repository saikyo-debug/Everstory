"""
Everstory - central configuration.

Everything that differs between your laptop and a production server is
read from environment variables here, so the rest of the code never has
to guess where it is running.

Environment variables (EVERSTORY_* names are preferred; the older
ALAALA_* names keep working so your current setup does not break):

    EVERSTORY_SECRET_KEY   Required. At least 32 random characters.
    EVERSTORY_ENV          "development" (default) or "production".
    EVERSTORY_DATA_DIR     Folder holding the database and uploads.
                           Defaults to the project folder.
    EVERSTORY_TRUST_PROXY  "1" when running behind nginx / a platform
                           proxy that sets X-Forwarded-* headers.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# The product name is defined once, here. Change this single line to
# rename the app everywhere in the interface.
APP_NAME = "Everstory"
APP_TAGLINE = "Every memory deserves to be remembered."
APP_VERSION = "1.1.0"


def load_env_file(path=None):
    """
    Load KEY=VALUE pairs from a local .env file into os.environ.

    Real environment variables always win over the file. This is a
    tiny built-in loader so no extra dependency is needed.
    """

    env_path = Path(path) if path else BASE_DIR / ".env"

    if not env_path.is_file():
        return

    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return

    for raw_line in lines:
        line = raw_line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()

        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]

        if key:
            os.environ.setdefault(key, value)


load_env_file()


def env(*names, default=None):
    """Return the first environment variable that is set and non-empty."""

    for name in names:
        value = os.environ.get(name)

        if value is not None and value != "":
            return value

    return default


ENVIRONMENT = (
    env("EVERSTORY_ENV", "ALAALA_ENV", default="development")
).strip().lower()

IS_PRODUCTION = ENVIRONMENT == "production"

TRUST_PROXY = (
    env("EVERSTORY_TRUST_PROXY", "ALAALA_TRUST_PROXY", default="0")
).strip().lower() in ("1", "true", "yes", "on")

DATA_DIR = Path(
    env("EVERSTORY_DATA_DIR", "ALAALA_DATA_DIR", default=str(BASE_DIR))
).expanduser().resolve()

# The database keeps its original file name so existing data is found.
DEFAULT_DATABASE_PATH = DATA_DIR / "alaala.db"
DEFAULT_UPLOAD_DIR = DATA_DIR / "uploads"


def get_secret_key():
    """Return the configured secret key, or None if it is missing."""

    return env("EVERSTORY_SECRET_KEY", "ALAALA_SECRET_KEY")


# ----- Upload limits ------------------------------------------------

MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_VIDEO_BYTES = 50 * 1024 * 1024
MAX_MEDIA_PER_ITEM = 10

# Hard ceiling for a single upload request (several files at once).
MAX_UPLOAD_REQUEST_BYTES = 80 * 1024 * 1024

# Ordinary form posts stay small.
MAX_FORM_REQUEST_BYTES = 5 * 1024 * 1024

# ----- Text limits --------------------------------------------------

MAX_TITLE_LENGTH = 150
MAX_ENTRY_LENGTH = 50_000
MAX_PASSWORD_LENGTH = 128


# ----- Email (verification codes) ------------------------------------
#
# EVERSTORY_EMAIL_BACKEND
#   "smtp"     send real email through your SMTP provider (needs SMTP_HOST)
#   "console"  print the message in the terminal (development only)
#   "memory"   keep messages in memory (used by the automated tests)
# Default: "smtp" when SMTP_HOST is set, otherwise "console".

CODE_LENGTH = 6
CODE_LIFETIME_SECONDS = 10 * 60
CODE_MAX_ATTEMPTS = 5
CODE_RESEND_SECONDS = 60
CODE_MAX_SENDS_PER_HOUR = 5

TRUSTED_DEVICE_DAYS = 30
DEVICE_COOKIE_NAME = "everstory_device"

AVATAR_MAX_BYTES = 2 * 1024 * 1024
MAX_BIO_LENGTH = 160
MAX_NAME_LENGTH = 50


def smtp_settings():
    """SMTP details from the environment (read when needed, not at import)."""

    port_text = env("EVERSTORY_SMTP_PORT", "SMTP_PORT", default="587")

    try:
        port = int(port_text)
    except ValueError:
        port = 587

    return {
        "host": env("EVERSTORY_SMTP_HOST", "SMTP_HOST"),
        "port": port,
        "user": env("EVERSTORY_SMTP_USER", "SMTP_USER"),
        "password": env("EVERSTORY_SMTP_PASSWORD", "SMTP_PASSWORD"),
        "sender": env("EVERSTORY_SMTP_FROM", "SMTP_FROM"),
        # "starttls" (port 587), "ssl" (port 465) or "none"
        "security": (env("EVERSTORY_SMTP_SECURITY", "SMTP_SECURITY",
                         default="ssl" if port == 465 else "starttls")).lower(),
    }


def email_backend():
    chosen = env("EVERSTORY_EMAIL_BACKEND")

    if chosen:
        return chosen.strip().lower()

    return "smtp" if smtp_settings()["host"] else "console"


# ----- Ollama (local AI assistant) ------------------------------------

def ollama_url():
    return env("EVERSTORY_OLLAMA_URL", "OLLAMA_HOST",
               default="http://127.0.0.1:11434").rstrip("/")


def ollama_model():
    return env("EVERSTORY_OLLAMA_MODEL", "OLLAMA_MODEL", default="")


def ollama_timeout():
    try:
        return int(env("EVERSTORY_OLLAMA_TIMEOUT", default="180"))
    except ValueError:
        return 180


def ollama_max_streams():
    try:
        return max(1, int(env("EVERSTORY_OLLAMA_MAX_STREAMS", default="3")))
    except ValueError:
        return 3
