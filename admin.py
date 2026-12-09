"""Staff-only admin area (/admin): sign in, then add, edit, and remove equipment."""
import hmac
import json
import re
import secrets
import time
import uuid
from pathlib import Path

from flask import (Blueprint, Response, abort, current_app, flash, g, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db as store

bp = Blueprint("admin", __name__, url_prefix="/admin")

MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PHOTOS_PER_ITEM = 8
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 5
# Compared against when the username does not exist, so timing doesn't reveal valid usernames.
_DUMMY_HASH = generate_password_hash("not-a-real-password")


# --------------------------------------------------------------------- security

def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def _failures(key):
    attempts = current_app.extensions.setdefault("login_attempts", {})
    cutoff = time.time() - LOGIN_WINDOW_SECONDS
    attempts[key] = [t for t in attempts.get(key, []) if t > cutoff]
    return attempts[key]


@bp.before_request
def guard():
    if request.method == "POST":
        expected = session.get("_csrf")
        sent = request.form.get("csrf_token", "")
        if not expected or not hmac.compare_digest(sent, expected):
            abort(400, "Your form expired. Go back, reload the page, and try again.")
    if request.endpoint != "admin.login" and "user" not in session:
        return redirect(url_for("admin.login"))
    if "user" in session:
        g.user = session["user"]


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()[:80]
        password = request.form.get("password", "")[:200]
        key = (request.remote_addr, username.lower())
        if len(_failures(key)) >= LOGIN_MAX_FAILURES:
            flash("Too many failed attempts. Wait 15 minutes and try again.", "error")
            return render_template("admin/login.html"), 429
        row = store.get_db().execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        valid = check_password_hash(row["password_hash"] if row else _DUMMY_HASH, password)
        if row and valid:
            current_app.extensions.get("login_attempts", {}).pop(key, None)
            session.clear()  # fresh session on sign-in
            session["user"] = row["username"]
            session.permanent = True
            return redirect(url_for("admin.dashboard"))
        _failures(key).append(time.time())
        flash("Incorrect username or password.", "error")
        return render_template("admin/login.html"), 401
    if "user" in session:
        return redirect(url_for("admin.dashboard"))
    return render_template("admin/login.html")


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# -------------------------------------------------------------------- the list

@bp.route("/")
def dashboard():
    items = store.all_items(store.get_db())
    needle = request.args.get("q", "").strip()[:80]
    if needle:
        items = [i for i in items if needle.lower() in i["name"].lower()]
    return render_template("admin/dashboard.html", items=items, needle=needle)


# ------------------------------------------------------------------ edit / create

def parse_lines(text, label, errors, limit=50, max_len=200):
    lines, seen = [], set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.lower() in seen:
            continue
        if len(line) > max_len:
            errors.append(f"{label}: a line is longer than {max_len} characters.")
            continue
        seen.add(line.lower())
        lines.append(line)
    if len(lines) > limit:
        errors.append(f"{label}: no more than {limit} lines.")
    return lines


def parse_links(text, errors):
    """One link per line: 'Title | https://address'. Titles may contain '|' themselves."""
    links = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        title, separator, url = line.rpartition("|")
        title, url = title.strip(), url.strip()
        if not separator or not title:
            errors.append(f"Links, line {number}: use  Title | https://address")
        elif len(title) > 200:
            errors.append(f"Links, line {number}: the title is over 200 characters.")
        elif not re.fullmatch(r"https?://[^\s]+", url) or len(url) > 500:
            errors.append(f"Links, line {number}: the address must start with http:// or https://")
        else:
            links.append({"type": "link", "title": title, "url": url})
    if len(links) > 30:
        errors.append("Links: no more than 30.")
    return links


def parse_form(form):
    errors = []
    values = {}

    def text(field, label, max_len, required=False):
        value = form.get(field, "").strip()
        if required and not value:
            errors.append(f"{label} is required.")
        if len(value) > max_len:
            errors.append(f"{label} must be {max_len} characters or fewer.")
        return value or None

    values["name"] = text("name", "Name", 120, required=True)
    values["category"] = text("category", "Category", 80)
    values["description"] = text("description", "Description", 1000)
    values["unit"] = text("unit", "Unit", 30)
    values["location"] = text("location", "Storage location", 120)

    raw_quantity = form.get("quantity", "").strip()
    if raw_quantity == "":
        values["quantity"] = None
    elif raw_quantity.isdigit() and int(raw_quantity) <= 100000:
        values["quantity"] = int(raw_quantity)
    else:
        errors.append("Quantity must be a whole number (0 or more), or left blank if unknown.")
        values["quantity"] = None

    values["active"] = "active" in form
    values["capabilities"] = parse_lines(form.get("capabilities", ""), "Capabilities", errors)
    values["contents"] = parse_lines(form.get("contents", ""), "Contents", errors)
    values["keywords"] = parse_lines(form.get("keywords", ""), "Keywords", errors)
    values["resources"] = parse_links(form.get("links", ""), errors)
    return values, errors


def form_values(item):
    """Turn a stored item into the strings shown in the edit form."""
    if item is None:
        return {"active": True, "unit": "Units"}
    return {
        "name": item["name"], "category": item["category"] or "",
        "description": item["description"] or "",
        "quantity": "" if item["quantity"] is None else str(item["quantity"]),
        "unit": item["unit"] or "", "location": item["location"] or "",
        "active": item["active"],
        "capabilities": "\n".join(item["capabilities"]),
        "contents": "\n".join(item["contents"]),
        "keywords": "\n".join(item["keywords"]),
        "links": "\n".join(f"{r['title']} | {r['url']}" for r in item["resources"]),
    }


def _categories(conn):
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT category FROM equipment WHERE category IS NOT NULL ORDER BY category")]


@bp.route("/item/new", methods=["GET", "POST"], defaults={"item_id": None})
@bp.route("/item/<item_id>", methods=["GET", "POST"])
def edit(item_id):
    conn = store.get_db()
    item = None
    if item_id is not None:
        item = store.get_item(conn, item_id)
        if item is None:
            abort(404)

    errors = []
    form = form_values(item)
    status_code = 200
    if request.method == "POST":
        values, errors = parse_form(request.form)
        form = {**request.form.to_dict(), "active": "active" in request.form}
        if errors:
            status_code = 400
        else:
            if item is None:
                item_id = store.insert_item(conn, values, g.user)
                flash("Item added. You can add photos below.", "ok")
            else:
                changed = store.update_item(conn, item_id, values, g.user)
                flash("Saved." if changed else "No changes to save.", "ok")
            return redirect(url_for("admin.edit", item_id=item_id))

    return render_template(
        "admin/edit.html", item=item, form=form, errors=errors,
        categories=_categories(conn), max_photos=MAX_PHOTOS_PER_ITEM,
    ), status_code


@bp.route("/item/<item_id>/delete", methods=["GET", "POST"])
def delete(item_id):
    conn = store.get_db()
    item = store.get_item(conn, item_id) or abort(404)
    if request.method == "POST":
        store.delete_item(conn, item_id, g.user)
        flash(f"Deleted “{item['name']}”.", "ok")
        return redirect(url_for("admin.dashboard"))
    return render_template("admin/delete.html", item=item)


# ----------------------------------------------------------------------- photos

def sniff_image(data):
    """Identify the real file type from its first bytes (never trust the filename)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


@bp.post("/item/<item_id>/photos")
def add_photo(item_id):
    conn = store.get_db()
    item = store.get_item(conn, item_id) or abort(404)
    upload = request.files.get("photo")
    alt = request.form.get("alt", "").strip()
    problem = None
    if upload is None or not upload.filename:
        problem = "Choose a photo to upload."
    elif not alt or len(alt) > 200:
        problem = "Describe the photo in a few words (this is read aloud by screen readers)."
    elif len(item["photos"]) >= MAX_PHOTOS_PER_ITEM:
        problem = f"Limit reached: {MAX_PHOTOS_PER_ITEM} photos per item."
    if problem is None:
        data = upload.read(MAX_PHOTO_BYTES + 1)
        if len(data) > MAX_PHOTO_BYTES:
            problem = "That photo is over 5 MB. Resize it and try again."
        else:
            extension = sniff_image(data)
            if extension is None:
                problem = "Only JPG, PNG, or WebP photos are accepted."
    if problem:
        flash(problem, "error")
        return redirect(url_for("admin.edit", item_id=item_id))

    folder = Path(current_app.config["UPLOAD_DIR"])
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{item_id.lower()}-{uuid.uuid4().hex[:8]}.{extension}"
    (folder / filename).write_bytes(data)
    photos = item["photos"] + [{"src": f"images/equipment/{filename}", "alt": alt}]
    store.update_item(conn, item_id, {"photos": photos}, g.user, action="photo added")
    flash("Photo added.", "ok")
    return redirect(url_for("admin.edit", item_id=item_id))


@bp.post("/item/<item_id>/photos/<int:index>/<action>")
def change_photo(item_id, index, action):
    conn = store.get_db()
    item = store.get_item(conn, item_id) or abort(404)
    photos = list(item["photos"])
    if action not in ("remove", "primary") or not 0 <= index < len(photos):
        abort(404)
    if action == "remove":
        photos.pop(index)  # the file stays on disk; only the link is removed
        label = "photo removed"
    else:
        photos.insert(0, photos.pop(index))
        label = "photo set as main"
    store.update_item(conn, item_id, {"photos": photos}, g.user, action=label)
    flash("Photos updated.", "ok")
    return redirect(url_for("admin.edit", item_id=item_id))


# ----------------------------------------------------------------------- backup

@bp.route("/export.json")
def export():
    items = [store.backup_item(i) for i in store.all_items(store.get_db())]
    name = f"simselect-backup-{store.today()}.json"
    return Response(
        json.dumps(items, indent=2, ensure_ascii=False), mimetype="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
