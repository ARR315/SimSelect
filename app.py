"""SIMSelect: simulation equipment finder for the Pitt School of Nursing.

Run locally:   flask --app app run --debug
Create staff:  flask --app app create-admin YOUR_USERNAME
"""
import os
import secrets
from datetime import timedelta
from pathlib import Path

import click
from flask import Flask, jsonify, render_template, request
from werkzeug.security import generate_password_hash

import admin
import db as store

BASE = Path(__file__).resolve().parent


def _secret_key(app):
    from_env = os.environ.get("SIMSELECT_SECRET_KEY")
    if from_env:
        return from_env
    # Development fallback: generate once and keep it in the (git-ignored) instance folder.
    path = Path(app.instance_path) / "secret_key"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return path.read_text().strip()


def create_app(overrides=None):
    app = Flask(
        __name__,
        instance_path=(overrides or {}).get("INSTANCE_PATH"),  # tests use a temp folder
        instance_relative_config=True,
    )
    app.config.update(
        DATABASE=str(Path(app.instance_path) / "simselect.db"),
        SEED_FILE=str(BASE / "data" / "equipment.seed.json"),
        UPLOAD_DIR=str(BASE / "static" / "images" / "equipment"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SIMSELECT_HTTPS") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
    )
    app.config.update(overrides or {})
    if not app.config.get("SECRET_KEY"):  # Flask pre-defines SECRET_KEY as None
        app.config["SECRET_KEY"] = _secret_key(app)

    store.init_db(app)
    app.teardown_appcontext(store.close_db)
    app.jinja_env.globals["csrf_token"] = admin.csrf_token
    app.register_blueprint(admin.bp)
    register_routes(app)
    register_headers(app)
    register_commands(app)
    return app


def register_routes(app):
    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/api/equipment")
    def api_equipment():
        conn = store.get_db()
        items = [store.public_item(i) for i in store.all_items(conn) if i["active"]]
        response = jsonify(items)
        response.headers["Cache-Control"] = "no-cache"  # edits show up right away
        return response

    @app.route("/healthz")
    def healthz():
        store.get_db().execute("SELECT 1")
        return jsonify(status="ok")

    @app.errorhandler(413)
    def too_large(_error):
        return "That upload is too large (limit 5 MB per photo). Go back and try a smaller file.", 413


def register_headers(app):
    @app.after_request
    def add_headers(response):
        is_admin = request.path.startswith("/admin")
        policy = "default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'"
        if is_admin:
            policy += "; frame-ancestors 'none'"  # staff pages can never be put in a frame
        response.headers["Content-Security-Policy"] = policy
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if is_admin:
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Cache-Control"] = "no-store"
        return response


def register_commands(app):
    @app.cli.command("create-admin")
    @click.argument("username")
    def create_admin(username):
        """Create a staff account, or reset its password if it already exists."""
        username = username.strip()
        if not username or len(username) > 80:
            raise click.ClickException("Username must be 1-80 characters.")
        password = click.prompt("Password (12+ characters)", hide_input=True, confirmation_prompt=True)
        if len(password) < 12:
            raise click.ClickException("Use a password of at least 12 characters.")
        conn = store.get_db()
        hashed = generate_password_hash(password)
        existing = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if existing:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hashed, existing["id"]))
            message = f"Password updated for {username}."
        else:
            conn.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?,?,?)",
                (username, hashed, store.utc_now()),
            )
            message = f"Created staff account {username}."
        conn.commit()
        click.echo(message)

    @app.cli.command("delete-admin")
    @click.argument("username")
    def delete_admin(username):
        """Remove a staff account."""
        conn = store.get_db()
        row = conn.execute(
            "SELECT id, username FROM users WHERE username = ?", (username.strip(),)
        ).fetchone()
        if row is None:
            raise click.ClickException(f"There is no staff account named {username}.")
        question = f"Delete staff account {row['username']}?"
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1:
            question += " It is the ONLY account, so nobody can sign in until you create another."
        if not click.confirm(question):
            click.echo("Nothing was deleted.")
            return
        conn.execute("DELETE FROM users WHERE id = ?", (row["id"],))
        conn.commit()
        click.echo(f"Deleted staff account {row['username']}.")
        click.echo("If they are signed in right now, they stay signed in until their session ends (up to 8 hours).")


if __name__ == "__main__":
    create_app().run()