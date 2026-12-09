"""SQLite helpers for SIMSelect.

Everything that touches the database lives here so the routes stay short.
List-like fields (keywords, capabilities, ...) are stored as JSON text; with
~75 items that is simpler than extra tables and is still easy to query/export.
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, g

LIST_FIELDS = ("capabilities", "contents", "keywords", "resources", "photos")

SCHEMA = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS equipment (
    id                 TEXT PRIMARY KEY,
    name               TEXT NOT NULL,
    category           TEXT,
    description        TEXT,
    quantity           INTEGER,
    unit               TEXT,
    location           TEXT,
    status             TEXT NOT NULL DEFAULT 'Listed',
    active             INTEGER NOT NULL DEFAULT 1,
    capabilities       TEXT NOT NULL DEFAULT '[]',
    contents           TEXT NOT NULL DEFAULT '[]',
    keywords           TEXT NOT NULL DEFAULT '[]',
    resources          TEXT NOT NULL DEFAULT '[]',
    photos             TEXT NOT NULL DEFAULT '[]',
    inventory_notes    TEXT,
    verification_notes TEXT,
    last_verified      TEXT,
    updated_at         TEXT NOT NULL,
    updated_by         TEXT
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    equipment_id TEXT NOT NULL,
    username     TEXT NOT NULL,
    action       TEXT NOT NULL,
    changes      TEXT NOT NULL,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_equipment ON audit_log (equipment_id, id DESC);

"""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today():
    return datetime.now(timezone.utc).date().isoformat()


# ---------------------------------------------------------------- connection

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db(app):
    """Create tables and, the first time, load the bundled inventory."""
    path = Path(app.config["DATABASE"])
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM equipment").fetchone()[0] == 0:
            seed = Path(app.config["SEED_FILE"])
            if seed.exists():
                _seed(conn, seed)
        conn.commit()
    finally:
        conn.close()


def _seed(conn, seed_path):
    records = json.loads(Path(seed_path).read_text(encoding="utf-8"))
    now = utc_now()
    for record in records:
        conn.execute(
            """INSERT INTO equipment
               (id, name, category, description, quantity, unit, location, status, active,
                capabilities, contents, keywords, resources, photos,
                inventory_notes, verification_notes, last_verified, updated_at, updated_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                record["id"], record["name"], record.get("category"), record.get("description"),
                record.get("quantity"), record.get("unit"), record.get("location"),
                record.get("status") or "Listed", 1 if record.get("active", True) else 0,
                _dump(record.get("capabilities")), _dump(record.get("contents")),
                _dump(record.get("keywords")), _dump(record.get("resources")),
                _dump(record.get("photos")),
                record.get("inventoryNotes"), record.get("verificationNotes"),
                None, now, "import",
            ),
        )


def _dump(value):
    return json.dumps(value or [], ensure_ascii=False)


# ------------------------------------------------------------------- queries

def row_to_item(row):
    item = dict(row)
    for field in LIST_FIELDS:
        item[field] = json.loads(item[field] or "[]")
    item["active"] = bool(item["active"])
    return item


def all_items(conn):
    return [row_to_item(r) for r in conn.execute("SELECT * FROM equipment ORDER BY id")]


def get_item(conn, item_id):
    row = conn.execute("SELECT * FROM equipment WHERE id = ?", (item_id,)).fetchone()
    return row_to_item(row) if row else None


def next_id(conn):
    highest = 0
    for (value,) in conn.execute("SELECT id FROM equipment"):
        try:
            highest = max(highest, int(value.rsplit("-", 1)[-1]))
        except ValueError:
            continue
    return f"SIM-{highest + 1:03d}"


def public_item(item):
    """What visitors may see. Internal notes are deliberately left out."""
    return {
        "id": item["id"],
        "name": item["name"],
        "category": item["category"],
        "description": item["description"],
        "quantity": item["quantity"],
        "unit": item["unit"],
        "location": item["location"],
        "capabilities": item["capabilities"],
        "contents": item["contents"],
        "keywords": item["keywords"],
        "resources": item["resources"],
        "photos": item["photos"],
    }


def backup_item(item):
    """Full record including internal notes (admin export)."""
    data = public_item(item)
    data["active"] = item["active"]
    data["inventoryNotes"] = item["inventory_notes"]
    data["verificationNotes"] = item["verification_notes"]
    data["updatedAt"] = item["updated_at"]
    data["updatedBy"] = item["updated_by"]
    return data


def _encode(field, value):
    if field in LIST_FIELDS:
        return json.dumps(value, ensure_ascii=False)
    if field == "active":
        return 1 if value else 0
    return value


def insert_item(conn, values, username):
    item_id = next_id(conn)
    columns = ["id", "updated_at", "updated_by"] + list(values)
    params = [item_id, utc_now(), username] + [_encode(k, v) for k, v in values.items()]
    conn.execute(
        f"INSERT INTO equipment ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        params,
    )
    log_audit(conn, item_id, username, "created", {"name": [None, values.get("name")]})
    conn.commit()
    return item_id


def update_item(conn, item_id, values, username, action="edited"):
    """Apply `values` to an item and record exactly what changed. Returns the change dict."""
    current = get_item(conn, item_id)
    changes = {k: [current[k], v] for k, v in values.items() if current[k] != v}
    if not changes:
        return {}
    assignments = ", ".join(f"{field} = ?" for field in changes)
    params = [_encode(field, new) for field, (_old, new) in changes.items()]
    conn.execute(
        f"UPDATE equipment SET {assignments}, updated_at = ?, updated_by = ? WHERE id = ?",
        params + [utc_now(), username, item_id],
    )
    log_audit(conn, item_id, username, action, changes)
    conn.commit()
    return changes


def delete_item(conn, item_id, username):
    item = get_item(conn, item_id)
    conn.execute("DELETE FROM equipment WHERE id = ?", (item_id,))
    log_audit(conn, item_id, username, "deleted", {"name": [item["name"], None]})
    conn.commit()


def log_audit(conn, item_id, username, action, changes):
    conn.execute(
        "INSERT INTO audit_log (equipment_id, username, action, changes, created_at) VALUES (?,?,?,?,?)",
        (item_id, username, action, json.dumps(changes, ensure_ascii=False), utc_now()),
    )


def recent_audit(conn, item_id, limit=10):
    rows = conn.execute(
        "SELECT * FROM audit_log WHERE equipment_id = ? ORDER BY id DESC LIMIT ?", (item_id, limit)
    ).fetchall()
    entries = []
    for row in rows:
        entry = dict(row)
        entry["changes"] = json.loads(entry["changes"])
        entries.append(entry)
    return entries
