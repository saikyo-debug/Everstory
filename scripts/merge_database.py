"""
Bring accounts and memories from an OLD alaala.db into the database the
app is using now, WITHOUT deleting anything in the current one.

Why you might need this: if you unpacked Everstory into a new folder, it
started with a brand-new empty database there, so your old accounts seem to
be gone (they are still in the old folder's alaala.db). New accounts you made
since then are in the new database. This tool combines them.

    python scripts/merge_database.py "C:\\path\\to\\old\\alaala.db"            (preview only)
    python scripts/merge_database.py "C:\\path\\to\\old\\alaala.db" --apply    (do it)

* An automatic backup of the current database is made first.
* Accounts are matched by email. An old account whose email already exists
  in the current database is NOT duplicated; its memories are added to the
  existing account (memories already there are skipped).
* Old passwords keep working: they are copied exactly as they were.
"""

import argparse
import shutil
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config  # noqa: E402


def columns(connection, schema, table):
    return [r[1] for r in connection.execute(f"PRAGMA {schema}.table_info({table})")]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("old_database", type=Path)
    parser.add_argument("--apply", action="store_true", help="actually make the changes")
    args = parser.parse_args()

    old_path = args.old_database.expanduser().resolve()
    current_path = config.DEFAULT_DATABASE_PATH

    if not old_path.is_file():
        sys.exit(f"Old database not found: {old_path}")

    if old_path == current_path.resolve():
        sys.exit("That is the database the app already uses. Nothing to merge.")

    if not current_path.is_file():
        sys.exit(f"Current database not found: {current_path}\n"
                 "Start the app once (python app.py) so it creates it, then run this again.")

    connection = sqlite3.connect(current_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("ATTACH DATABASE ? AS old", (str(old_path),))

    old_users = connection.execute("SELECT * FROM old.users ORDER BY id").fetchall()
    old_user_columns = columns(connection, "old", "users")
    old_entry_columns = columns(connection, "old", "diary_entries")

    plan = []
    for user in old_users:
        existing = connection.execute(
            "SELECT id FROM main.users WHERE email = ?", (user["email"],)
        ).fetchone()
        plan.append((user, existing["id"] if existing else None))

    print(f"Current database : {current_path}")
    print(f"Old database     : {old_path}\n")

    new_accounts = sum(1 for _u, existing in plan if existing is None)
    print(f"Accounts in old database      : {len(plan)}")
    print(f"  will be added               : {new_accounts}")
    print(f"  already exist (same email)  : {len(plan) - new_accounts}")

    if not args.apply:
        for user, existing in plan:
            print(f"   - {user['email']}  ->  " + ("already exists, memories will be merged" if existing else "will be added"))
        print("\nThis was only a preview. Run again with --apply to make the changes.")
        return

    backup = current_path.with_name(f"{current_path.stem}-before-merge-{time.strftime('%Y%m%d-%H%M%S')}.db")
    source = sqlite3.connect(current_path)
    target = sqlite3.connect(backup)
    source.backup(target)
    target.close()
    source.close()
    print(f"\nBackup of the current database: {backup}")

    added_users = added_entries = skipped_entries = 0

    with connection:
        for user, existing_id in plan:
            if existing_id is None:
                created = user["created_at"] if "created_at" in old_user_columns else None
                version = user["session_version"] if "session_version" in old_user_columns else 0
                cursor = connection.execute(
                    "INSERT INTO main.users (full_name, email, password_hash, session_version, created_at) "
                    "VALUES (?, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP))",
                    (user["full_name"], user["email"], user["password_hash"], version, created),
                )
                new_id = cursor.lastrowid
                added_users += 1

                # keep the person's appearance settings if the old database has them
                try:
                    prefs = connection.execute(
                        "SELECT * FROM old.user_preferences WHERE user_id = ?", (user["id"],)
                    ).fetchone()
                except sqlite3.Error:
                    prefs = None

                connection.execute("INSERT OR IGNORE INTO main.user_preferences (user_id) VALUES (?)", (new_id,))

                if prefs is not None:
                    allowed = set(columns(connection, "main", "user_preferences")) - {"id", "user_id"}
                    shared = [c for c in prefs.keys() if c in allowed]
                    if shared:
                        assignments = ", ".join(f"{c} = ?" for c in shared)
                        connection.execute(
                            f"UPDATE main.user_preferences SET {assignments} WHERE user_id = ?",
                            [prefs[c] for c in shared] + [new_id],
                        )
            else:
                new_id = existing_id

            for entry in connection.execute(
                "SELECT * FROM old.diary_entries WHERE user_id = ? ORDER BY id", (user["id"],)
            ).fetchall():
                duplicate = connection.execute(
                    "SELECT 1 FROM main.diary_entries WHERE user_id = ? AND title = ? AND created_at = ?",
                    (new_id, entry["title"], entry["created_at"]),
                ).fetchone()

                if duplicate:
                    skipped_entries += 1
                    continue

                favorite = entry["is_favorite"] if "is_favorite" in old_entry_columns else 0
                connection.execute(
                    "INSERT INTO main.diary_entries (user_id, title, content, created_at, updated_at, is_favorite) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (new_id, entry["title"], entry["content"], entry["created_at"], entry["updated_at"], favorite),
                )
                added_entries += 1

    connection.execute("DETACH DATABASE old")
    connection.close()

    print(f"Accounts added  : {added_users}")
    print(f"Memories added  : {added_entries}   (skipped {skipped_entries} already present)")
    print("\nDone. Restart the app and log in with your old email and password.")
    print("Photos/voice/video are not part of the old database (the old app had none).")


if __name__ == "__main__":
    main()
