# Everstory

A private diary for your memories, with a Threads-inspired look. Write
entries, attach photos, voice notes and videos, browse them on a calendar,
chat with an AI that runs on your own computer, seal messages in time
capsules, and keep writing when the internet drops.

Built with Flask and SQLite. No tracking, no cloud AI, no new Python packages.

## Run it on your computer

```bat
.venv\Scripts\activate
pip install -r requirements.txt
python generate_secret_key.py        :: copy the printed line into a new file called .env
python app.py                        :: then open http://127.0.0.1:5000
```

When it starts, the terminal shows **which database it is using and how many
accounts it holds**. If your old accounts are missing, see "Moving your data"
in [CHANGES.md](CHANGES.md).

Creating an account asks for a 6-digit code. Until you set up email (see
`.env.example`), the code is **printed in the terminal window** instead.

Something not working (uploads, errors)? Run `python scripts/selfcheck.py`.

Run the tests: `python -m unittest discover -s tests` (165 tests; they never
touch your real `alaala.db`).

Going live? **[DEPLOYMENT.md](DEPLOYMENT.md)**. What changed: **[CHANGES.md](CHANGES.md)**.

## What is in the app

| Area | What it does |
|---|---|
| Home / Memories | A feed of your memories. Search, favorites, pages of 10, "on this day". |
| Write | Title, text, photos, video, and voice notes recorded in the browser. Drafts are saved as you type. |
| Calendar | Dots on days with memories. |
| Assistant | Chat with a local AI through Ollama (streaming, Markdown, can read your memories if you let it). If Ollama is off, built-in search still answers. |
| Time capsules | Sealed until a date you choose. The text isn't even loaded from the database before then. |
| Profile | Name, @username, bio, profile picture (cropped in your browser). |
| Accounts | Email-verified sign-up. Optional voice unlock adds a second check on new devices (or an emailed code). |
| Offline | Installable app; write offline and sync later; optional read-only offline copy. |
| Appearance | Light / dark / system, seasonal accent, font, text size, reduced motion. |
| Security | CSRF everywhere, strict CSP, rate-limited login, owner-only files, 30-minute idle logout. |

## Where things are

```
app.py            pages and routes
config.py         app name, settings, limits (one place)
database.py       all database access and the automatic upgrade
auth_flow.py      email-verified sign-up, new-device second check, trusted devices
verification.py   email codes      mailer.py   sending email
profile.py        profile + picture
assistant.py      memory search engine + chat endpoints
ollama_client.py  talking to Ollama
media.py          photo/voice/video validation, storage, serving
capsules.py       time capsules   voiceprint.py   voice matching
sync_api.py       offline sync    icons.py        inline icons
templates/        pages (base_app.html is the shared layout)
static/css, js    everstory.css (app) public.css (log in, landing); scripts
tests/            165 automated tests
scripts/          backup_db, merge_database, selfcheck, cleanup_orphan_uploads
wsgi.py, gunicorn.conf.py, Dockerfile, docker-compose.yml   deployment
```

## Changing the app's name

One line: `APP_NAME` in `config.py`. (The database file is still `alaala.db` and
the old `ALAALA_*` settings still work, so nothing of yours breaks.)
