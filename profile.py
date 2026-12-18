"""
Everstory - user profile: display name, @handle, bio and profile picture.

The profile is private to the signed-in person (this is a personal diary,
not a social network), so the picture is served only to its owner.
"""

import math
import re
import secrets

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for
)

import config
import database
from assistant import writing_streak
from auth_utils import current_user, login_required
from media import detect_media_type, stored_file_path, upload_root

profile_bp = Blueprint("profile", __name__)

HANDLE_PATTERN = re.compile(
    r"^(?![._])(?!.*[._]$)(?!.*\.\.)[a-z0-9._]{3,24}$"
)

AVATAR_TYPES = {".jpg", ".png", ".webp", ".gif"}
PER_PAGE = 10


def clean_handle(raw):
    """Lower-case, without the leading @. Returns None when left empty."""

    handle = (raw or "").strip().lstrip("@").lower()

    return handle or None


def validate_profile(full_name, handle, bio):
    """Return an error message, or None when everything is fine."""

    if not full_name:
        return "Please enter your name."

    if len(full_name) > config.MAX_NAME_LENGTH:
        return f"Your name must not exceed {config.MAX_NAME_LENGTH} characters."

    if handle is not None and not HANDLE_PATTERN.match(handle):
        return (
            "Your @username must be 3 to 24 characters: letters, numbers, "
            "dots and underscores (not starting or ending with a dot)."
        )

    if len(bio) > config.MAX_BIO_LENGTH:
        return f"Your bio must not exceed {config.MAX_BIO_LENGTH} characters."

    return None


# =========================================
# PAGES
# =========================================

@profile_bp.route("/profile")
@login_required
def view():
    user = current_user()

    tab = request.args.get("tab", "memories")

    if tab not in ("memories", "media", "favorites"):
        tab = "memories"

    try:
        page = max(1, int(request.args.get("page", 1)))
    except (TypeError, ValueError):
        page = 1

    stats = database.get_entry_stats(user["id"])
    entries = database.get_entries_for_assistant(user["id"], limit=2000)
    streak = writing_streak(entries, database.get_local_time().date())

    posts, total, media_items = [], 0, []

    if tab == "media":
        media_items = database.get_recent_media(user["id"])
    else:
        posts, total = database.get_entries_page(
            user["id"],
            favorites_only=(tab == "favorites"),
            page=page,
            per_page=PER_PAGE
        )

    total_pages = max(1, math.ceil(total / PER_PAGE))

    return render_template(
        "profile.html",
        user=user,
        stats=stats,
        streak=streak,
        tab=tab,
        posts=posts,
        media_summary=database.get_media_summary_for_entries(
            user["id"], [post["id"] for post in posts]
        ),
        media_items=media_items,
        page=page,
        total_pages=total_pages
    )


@profile_bp.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit():
    user = current_user()

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        handle = clean_handle(request.form.get("handle"))
        bio = request.form.get("bio", "").strip()

        problem = validate_profile(full_name, handle, bio)

        if problem:
            flash(problem, "error")
            return render_template(
                "profile_edit.html", user=user,
                form={"full_name": full_name, "handle": handle or "", "bio": bio}
            ), 400

        if not database.update_profile(user["id"], full_name, handle, bio):
            flash("That @username is already taken. Please choose another.", "error")
            return render_template(
                "profile_edit.html", user=user,
                form={"full_name": full_name, "handle": handle or "", "bio": bio}
            ), 400

        flash("Your profile has been updated. 💜", "success")

        return redirect(url_for("profile.view"))

    return render_template(
        "profile_edit.html",
        user=user,
        form={
            "full_name": user["full_name"],
            "handle": user["handle"] or "",
            "bio": user["bio"] or ""
        }
    )


# =========================================
# PROFILE PICTURE
# =========================================

@profile_bp.route("/profile/avatar", methods=["POST"])
@login_required
def upload_avatar():
    user = current_user()
    storage = request.files.get("avatar")

    if storage is None or not storage.filename:
        flash("Please choose a picture first.", "error")
        return redirect(url_for("profile.edit"))

    data = storage.stream.read(config.AVATAR_MAX_BYTES + 1)

    if not data:
        flash("That file is empty.", "error")
        return redirect(url_for("profile.edit"))

    if len(data) > config.AVATAR_MAX_BYTES:
        flash("Please choose a picture under 2 MB.", "error")
        return redirect(url_for("profile.edit"))

    detected = detect_media_type(data[:8192])

    if detected is None or detected[0] != "photo" or detected[2] not in AVATAR_TYPES:
        flash("That is not a supported picture (use JPG, PNG, WebP or GIF).", "error")
        return redirect(url_for("profile.edit"))

    extension = detected[2]
    stored_name = secrets.token_hex(16) + extension
    folder = upload_root() / str(user["id"])

    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / stored_name).write_bytes(data)
    except OSError:
        current_app.logger.exception("Could not save a profile picture.")
        flash("We could not save your picture. Please try again.", "error")
        return redirect(url_for("profile.edit"))

    previous = database.set_avatar(user["id"], stored_name)

    if previous:
        old_path = stored_file_path(user["id"], previous)

        if old_path is not None:
            old_path.unlink(missing_ok=True)

    flash("Your profile picture has been updated. 💜", "success")

    return redirect(url_for("profile.edit"))


@profile_bp.route("/profile/avatar/remove", methods=["POST"])
@login_required
def remove_avatar():
    user = current_user()
    previous = database.set_avatar(user["id"], None)

    if previous:
        path = stored_file_path(user["id"], previous)

        if path is not None:
            path.unlink(missing_ok=True)

    flash("Your profile picture was removed.", "success")

    return redirect(url_for("profile.edit"))


@profile_bp.route("/me/avatar")
@login_required
def avatar():
    user = current_user()

    if not user["avatar_name"]:
        abort(404)

    path = stored_file_path(user["id"], user["avatar_name"])

    if path is None or not path.is_file():
        abort(404)

    mimetype = {
        ".jpg": "image/jpeg", ".png": "image/png",
        ".webp": "image/webp", ".gif": "image/gif"
    }.get(path.suffix, "application/octet-stream")

    response = send_file(path, mimetype=mimetype, conditional=True, max_age=0)
    response.headers["Cache-Control"] = "private, max-age=86400"
    response.headers["X-Content-Type-Options"] = "nosniff"

    return response
