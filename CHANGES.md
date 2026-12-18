# What changed in version 1.1

## Start here: your two bug reports

### 1. "Invalid email or password" for your old accounts

**What I found.** I took a copy of your real database, set a known password on one
of your existing accounts (same hash format as all four of yours), and logged in
through a real browser: it works, also when the email is typed in capitals. Your
old accounts use exactly the same password format as new ones, so the code does
not treat them differently.

**What most likely happened (about 90% sure).** The app was running from a *new
folder* and started with a brand-new, empty `alaala.db` there. Your old accounts
are still in the `alaala.db` of your old project folder; only accounts created in
the new folder exist in the new database. That matches "only new accounts can log in".
I left your database out of the zip on purpose (so extracting could never overwrite
it), but my last message with these instructions was cut off, so you never saw them.

**How to check.** When you start `python app.py` it now prints a line like
`Everstory 1.1.0 | database: C:\...\alaala.db | 2 account(s), 0 memories`.
If your old accounts are missing from that count, this is the empty database.

### Moving your data (pick one)

1. **Simplest: replace.** Close the app. Copy your OLD `alaala.db` over the one in the
   new folder. If you see `alaala.db-wal` and `alaala.db-shm` next to it, copy those
   too. Start the app. (Accounts created in the new folder are lost.)
2. **Keep both: merge.** Close the app, then in the new folder:
   ```bat
   python scripts\merge_database.py "C:\path\to\old\alaala.db"
   ```
   This only *previews* what it would do. If it looks right, run it again with `--apply`.
   It makes a backup first, keeps old passwords working, matches accounts by email and
   never creates duplicates. I tested it on a copy of your database.
3. **Or** extract this zip *over* your old project folder (choose "replace files").
   Your old `alaala.db` stays where it is and is upgraded automatically.

### 2. Error 500 on voice / photo / video uploads and Time Capsules

**What I found.** I could **not reproduce it**. Uploads and capsules work in my tests,
including against a copy of your real database and with your exact Flask 3.1.3 and
Werkzeug 3.1.9. The one thing I cannot run is your Python 3.15 on Windows, and only
the upload forms (not the plain text forms) use the machinery that could differ there.

So instead of guessing, I did four things:

* Uploads no longer depend on file seeking or Werkzeug's "spooled" temp files, and a
  folder that cannot be created now gives a friendly message instead of a crash.
* **Every server error now has an Error ID**, is written to `logs\everstory.log`, and
  when you run the app on your own computer the error page also shows the technical
  reason. That tells us exactly what failed.
* **`python scripts\selfcheck.py`** runs the real upload, voice-note, video and capsule
  pipeline inside *your* Python, with a temporary database (your diary is not touched),
  and prints which step fails and why.
* The terminal where you started `python app.py` also shows the full red traceback.

If uploads still fail, please send me the output of `selfcheck.py` (it contains no private data).

## What's new

| You asked for | What you get |
|---|---|
| Offline Use unclear | Settings → Offline use now says **READY / UNAVAILABLE** for *this* browser, explains how it works in 5 lines and how to test it (F12 → Network → Offline). It needs `https://` or `http://localhost`; it cannot work on a plain `http://192.168…` address. |
| Voice: 3 samples | Done (was 5). |
| Voice as 2nd authentication on new devices | After the password, a **new browser** must also pass voice unlock or enter a **code emailed to you**. "Trust this device for 30 days" skips it next time. Settings lists trusted devices and removes them; changing your password removes all of them. Voice unlock cannot be turned on if the server can't send email (otherwise a failed voice on a new device could lock you out). |
| Ollama assistant | Real conversation with a model on your computer: streaming answers, Markdown, model picker, new chat. "Use my memories" lets it read the memories relevant to your question; switch it off and diary text is never sent. Chat history lives only in the open page. If Ollama is off, the old built-in search still answers and tells you how to start Ollama. |
| User profile | Name, @username, bio and profile picture (move and zoom it before saving). Profile page with Memories / Media / Favorites tabs and your stats. |
| Email verification at sign-up | A 6-digit code is emailed first; **the account does not exist until the code is entered.** Codes expire in 10 minutes, allow 5 tries, can be re-sent once a minute, and are stored only as a keyed hash. |
| Threads-like look | New layout everywhere: icon rail (bottom bar on phones), one rounded centre column, memories shown as posts, black/white palette with a seasonal accent, dark mode, relative times ("3h"). |

### Setting up the new things

* **Email codes:** on your own computer nothing is needed (the code prints in the terminal).
  For real email, fill the `EVERSTORY_SMTP_*` lines in `.env` (a Gmail example is in
  `.env.example`). A live site refuses sign-up until email works, so verification can
  never be silently skipped.
* **Ollama:** install it from ollama.com, run `ollama pull llama3.2`, open the Assistant.
  Nothing to configure unless Ollama runs on another computer (`EVERSTORY_OLLAMA_URL`);
  note that then your diary text goes to that computer.

## Decisions I made for you

1. **Existing accounts are not asked to verify their email**; only new sign-ups are.
2. **Trusted device = 30 days**, with the box ticked by default (you said "new devices").
3. **Voice still also protects opening Time Capsules** (with the password as fallback there).
4. **The look is inspired by Threads**, not a copy: the icons, colours and layout are my own.
5. **No new Python packages** (Ollama and email use only Python's standard library).

## Honest limitations

* **Ollama** was tested against a mock server that speaks its documented protocol, **not
  against real Ollama or real models**. Speed and answer quality depend on your model and computer.
* **Email** was tested against a small local mail server, **not Gmail or another provider**.
* **Voice unlock with 3 recordings** works, but some voices get wrongly rejected more often
  than with 5 (in simulation about 6% on average, much more for hard voices). That is what the
  email-code fallback is for. It was only tested on simulated voices, and it cannot tell a live
  voice from a recording.
* I could **not test Windows / Python 3.15, Safari, Firefox, phones, Docker, nginx** or a live HTTPS site.
* Sealed capsules are sealed by the *app*; the diary is not encrypted inside the database.

## How it was tested

* **165 automated tests** (your 34 + 131 new): `python -m unittest discover -s tests`.
  They pass with deprecation warnings treated as errors, and they can never touch your real
  `alaala.db` (a guard makes that fail loudly).
* **232 checks in a real browser** (sign-up with code, login, writing, uploads, security, dark mode,
  text size, mobile, calendar, capsules, profile + picture cropping, streaming chat with a mock
  Ollama, offline/sync, voice recorder, new-device login, impostor voices, email-code fallback).
* Your real database was copied, upgraded and every page rendered for all 4 accounts, plus an
  old account's login and uploads: no errors, data unchanged.
* Bugs the tests found and I fixed: a reply stalling halfway through broke the chat stream; a wrong
  password forgot which page you were heading to; my own tests could have written into a real database.

## Files

**Added:** `auth_flow.py` `verification.py` `mailer.py` `profile.py` `ollama_client.py` `icons.py`
`static/css/everstory.css` `public.css`, `scripts/selfcheck.py` `merge_database.py`, templates
(`profile` `profile_edit` `register_verify` `login_verify`), scripts (`assistant.js` rewritten,
`login-verify.js` `profile.js`), `tests/test_accounts.py` `test_ollama.py`.

**Removed:** the old stylesheets (`dashboard.css` `theme.css` `app.css` `calendar.css`
`settings.css` `style.css` `auth.css`). If you extract over an old folder, delete any that remain.

**Unchanged for you:** your `alaala.db` (not in the zip), `requirements.txt`, and the database upgrades
itself (only adds tables and columns).


# Forgot password

* **Login page -> "Forgot your password?"** (`/forgot-password`): enter your email, get a
  6-digit code, enter it with a new password (`/forgot-password/reset`).
* Uses the same email-code system as sign-up (expires in 10 min, 5 wrong tries, 1 resend per
  minute, 5 codes per hour). Only a keyed hash of the code is stored.
* The answer is identical whether or not the email has an account, so it cannot be used to
  discover who is registered. Nothing is sent for unknown emails.
* A wrong or mistyped password does not use up a code try (the password is checked first).
* After a reset every other browser is signed out, trusted devices must prove themselves
  again, and a login lock-out for that email is cleared. You are then sent to log in.
* Without email set up, the page says so (development mode prints the code in the terminal).
* Sign-up email verification was already in this version and is unchanged.
* Files: `auth_flow.py` (new routes), `templates/forgot_password.html`,
  `templates/reset_password.html` (new), `templates/login.html`, `static/css/public.css`,
  `DEPLOYMENT.md`, and 16 new tests in `tests/test_accounts.py`. No database changes.
* Tests: 181 pass (your 165 + 16 new).
