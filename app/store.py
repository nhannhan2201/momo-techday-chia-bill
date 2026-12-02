"""Lưu bill vào SQLite (mỗi bill là một JSON). Đủ dùng cho bản thi; sau này đổi sang Postgres."""
import json
import os
import secrets
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

_lock = threading.Lock()


def _db_path() -> Path:
    return Path(os.getenv("BILLS_DB", "store/bills.db"))


def _conn() -> sqlite3.Connection:
    p = _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(p)
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS bills (id TEXT PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, display TEXT NOT NULL, pw TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (sid TEXT PRIMARY KEY, username TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS friends (a TEXT NOT NULL, b TEXT NOT NULL, requested_by TEXT NOT NULL,
            status TEXT NOT NULL, PRIMARY KEY (a, b));
        CREATE TABLE IF NOT EXISTS groups (id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS payees (id TEXT PRIMARY KEY, owner TEXT NOT NULL, label TEXT NOT NULL,
            bin TEXT NOT NULL, account_no TEXT NOT NULL, account_name TEXT NOT NULL, payload TEXT NOT NULL,
            is_default INTEGER NOT NULL DEFAULT 0, UNIQUE (owner, bin, account_no));
        CREATE TABLE IF NOT EXISTS bank_txs (tx_id TEXT PRIMARY KEY, amount INTEGER NOT NULL, content TEXT NOT NULL,
            account_no TEXT NOT NULL, at TEXT NOT NULL, state TEXT NOT NULL, bill_id TEXT, member TEXT, owner TEXT);
        CREATE TABLE IF NOT EXISTS notifications (id TEXT PRIMARY KEY, username TEXT NOT NULL, kind TEXT NOT NULL,
            title TEXT NOT NULL, body TEXT NOT NULL, data TEXT NOT NULL, created TEXT NOT NULL,
            read INTEGER NOT NULL DEFAULT 0);
        CREATE INDEX IF NOT EXISTS notif_user ON notifications (username, created);
        CREATE TABLE IF NOT EXISTS group_members (group_id TEXT NOT NULL, username TEXT NOT NULL,
            PRIMARY KEY (group_id, username));
        """
    )
    _migrate(c, str(p))
    return c


_migrated: set[str] = set()


def _columns(c: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in c.execute(f"PRAGMA table_info({table})")}


def _migrate(c: sqlite3.Connection, key: str) -> None:
    """Thêm cột mới cho cơ sở dữ liệu cũ (chạy một lần mỗi file). Không xóa dữ liệu."""
    if key in _migrated:
        return
    added = {
        "users": [("phone", "TEXT NOT NULL DEFAULT ''"), ("settings", "TEXT NOT NULL DEFAULT '{}'")],
        "groups": [("icon", "TEXT NOT NULL DEFAULT ''"), ("auto_remind", "INTEGER NOT NULL DEFAULT 1")],
    }
    for table, cols in added.items():
        have = _columns(c, table)
        for name, decl in cols:
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
    c.commit()
    _migrated.add(key)


def new_id() -> str:
    return secrets.token_urlsafe(6)


def new_token() -> str:
    return secrets.token_urlsafe(9)


_CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # bỏ chữ dễ nhầm (I, L, O, 0, 1)


def new_code(taken: set[str] | None = None) -> str:
    """Mã nội dung chuyển khoản ngắn, riêng cho từng khoản, dùng để đối soát sau này."""
    used = set(taken or ())
    for b in all_bills():
        used.update(r.get("code", "") for r in b.get("requests", []))
    while True:
        code = "".join(secrets.choice(_CODE_CHARS) for _ in range(6))
        if code not in used:
            return code


def save(bill: dict) -> None:
    with _lock, closing(_conn()) as c:
        c.execute("INSERT OR REPLACE INTO bills (id, data) VALUES (?, ?)", (bill["id"], json.dumps(bill, ensure_ascii=False)))
        c.commit()


def delete(bill_id: str) -> None:
    with _lock, closing(_conn()) as c:
        c.execute("DELETE FROM bills WHERE id = ?", (bill_id,))
        c.commit()


def load(bill_id: str) -> dict | None:
    with closing(_conn()) as c:
        row = c.execute("SELECT data FROM bills WHERE id = ?", (bill_id,)).fetchone()
    return json.loads(row[0]) if row else None


def all_bills() -> list[dict]:
    with closing(_conn()) as c:
        rows = c.execute("SELECT data FROM bills").fetchall()
    return [json.loads(r[0]) for r in rows]


def find_by_token(token: str) -> tuple[dict, dict] | None:
    with closing(_conn()) as c:
        rows = c.execute("SELECT data FROM bills").fetchall()
    for (data,) in rows:
        bill = json.loads(data)
        for req in bill.get("requests", []):
            if secrets.compare_digest(req["token"], token):
                return bill, req
    return None
