"""Tài khoản, bạn bè, nhóm (SQLite). Mật khẩu băm bằng scrypt của thư viện chuẩn, không lưu mật khẩu gốc."""
import hashlib
import hmac
import re
import secrets
from contextlib import closing

from . import store

USERNAME_RE = re.compile(r"^[a-z0-9_]{3,20}$")


class AccountError(ValueError):
    """Lỗi nghiệp vụ, thông báo hiển thị được cho người dùng."""


def _hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"{salt.hex()}${h.hex()}"


def _check(password: str, stored: str) -> bool:
    salt_hex, h_hex = stored.split("$")
    return hmac.compare_digest(_hash(password, bytes.fromhex(salt_hex)).split("$")[1], h_hex)


def clean_username(u: str) -> str:
    u = (u or "").strip().lower()
    if not USERNAME_RE.match(u):
        raise AccountError("Tên đăng nhập gồm 3-20 ký tự: chữ thường không dấu, số, dấu gạch dưới")
    return u


def register(username: str, display: str, password: str) -> str:
    username = clean_username(username)
    display = (display or "").strip()
    if not 1 <= len(display) <= 30:
        raise AccountError("Tên hiển thị dài 1-30 ký tự")
    if len(password or "") < 6:
        raise AccountError("Mật khẩu tối thiểu 6 ký tự")
    with store._lock, closing(store._conn()) as c:
        if c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise AccountError("Tên đăng nhập đã có người dùng")
        c.execute("INSERT INTO users VALUES (?,?,?)", (username, display, _hash(password)))
        c.commit()
    return username


def login(username: str, password: str) -> str:
    """Trả về mã phiên. Sai tên hoặc sai mật khẩu đều báo cùng một lỗi."""
    username = (username or "").strip().lower()
    with closing(store._conn()) as c:
        row = c.execute("SELECT pw FROM users WHERE username=?", (username,)).fetchone()
    if not row or not _check(password or "", row[0]):
        raise AccountError("Sai tên đăng nhập hoặc mật khẩu")
    sid = secrets.token_urlsafe(24)
    with store._lock, closing(store._conn()) as c:
        c.execute("INSERT INTO sessions VALUES (?,?)", (sid, username))
        c.commit()
    return sid


def logout(sid: str) -> None:
    with store._lock, closing(store._conn()) as c:
        c.execute("DELETE FROM sessions WHERE sid=?", (sid,))
        c.commit()


def user_by_session(sid: str | None) -> dict | None:
    if not sid:
        return None
    with closing(store._conn()) as c:
        row = c.execute(
            "SELECT u.username, u.display FROM sessions s JOIN users u ON u.username=s.username WHERE s.sid=?", (sid,)
        ).fetchone()
    return {"username": row[0], "display": row[1]} if row else None


def search_users(me: str, q: str) -> list[dict]:
    q = (q or "").strip().lower()
    if len(q) < 2:
        return []
    with closing(store._conn()) as c:
        rows = c.execute(
            "SELECT username, display FROM users WHERE username LIKE ? ESCAPE '\\' AND username<>? ORDER BY username LIMIT 10",
            (q.replace("%", "").replace("_", r"\_") + "%", me),
        ).fetchall()
    return [{"username": u, "display": d} for u, d in rows]


def _pair(x: str, y: str) -> tuple[str, str]:
    return (x, y) if x < y else (y, x)


def _exists(c, username: str) -> bool:
    return c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone() is not None


def request_friend(me: str, other: str) -> str:
    other = (other or "").strip().lower()
    if other == me:
        raise AccountError("Không thể tự kết bạn với chính mình")
    a, b = _pair(me, other)
    with store._lock, closing(store._conn()) as c:
        if not _exists(c, other):
            raise AccountError("Không tìm thấy người dùng này")
        row = c.execute("SELECT requested_by, status FROM friends WHERE a=? AND b=?", (a, b)).fetchone()
        if row:
            if row[1] == "accepted":
                return "accepted"
            if row[0] == other:  # họ đã mời mình trước -> coi như đồng ý
                c.execute("UPDATE friends SET status='accepted' WHERE a=? AND b=?", (a, b))
                c.commit()
                return "accepted"
            return "pending"
        c.execute("INSERT INTO friends VALUES (?,?,?, 'pending')", (a, b, me))
        c.commit()
    return "pending"


def accept_friend(me: str, other: str) -> None:
    other = (other or "").strip().lower()
    a, b = _pair(me, other)
    with store._lock, closing(store._conn()) as c:
        row = c.execute("SELECT requested_by, status FROM friends WHERE a=? AND b=?", (a, b)).fetchone()
        if not row or row[1] != "pending" or row[0] == me:
            raise AccountError("Không có lời mời kết bạn từ người này")
        c.execute("UPDATE friends SET status='accepted' WHERE a=? AND b=?", (a, b))
        c.commit()


def remove_friend(me: str, other: str) -> None:
    """Từ chối lời mời, hủy lời mời đã gửi, hoặc xóa bạn."""
    a, b = _pair(me, (other or "").strip().lower())
    with store._lock, closing(store._conn()) as c:
        c.execute("DELETE FROM friends WHERE a=? AND b=?", (a, b))
        c.commit()


def friends_overview(me: str) -> dict:
    with closing(store._conn()) as c:
        rows = c.execute(
            """SELECT f.a, f.b, f.requested_by, f.status, u.username, u.display FROM friends f
               JOIN users u ON u.username = CASE WHEN f.a=? THEN f.b ELSE f.a END
               WHERE f.a=? OR f.b=?""",
            (me, me, me),
        ).fetchall()
    out = {"friends": [], "incoming": [], "outgoing": []}
    for _a, _b, by, status, uname, disp in rows:
        item = {"username": uname, "display": disp}
        if status == "accepted":
            out["friends"].append(item)
        elif by == me:
            out["outgoing"].append(item)
        else:
            out["incoming"].append(item)
    return out


def _are_friends(c, x: str, y: str) -> bool:
    a, b = _pair(x, y)
    return c.execute("SELECT 1 FROM friends WHERE a=? AND b=? AND status='accepted'", (a, b)).fetchone() is not None


def create_group(me: str, name: str, members: list[str]) -> dict:
    name = (name or "").strip()
    if not 1 <= len(name) <= 40:
        raise AccountError("Tên nhóm dài 1-40 ký tự")
    members = list(dict.fromkeys(m.strip().lower() for m in members if m.strip() and m.strip().lower() != me))
    gid = store.new_id()
    with store._lock, closing(store._conn()) as c:
        for m in members:
            if not _are_friends(c, me, m):
                raise AccountError(f"'{m}' chưa là bạn bè của bạn nên chưa thêm vào nhóm được")
        c.execute("INSERT INTO groups VALUES (?,?,?)", (gid, name, me))
        c.executemany("INSERT INTO group_members VALUES (?,?)", [(gid, u) for u in [me, *members]])
        c.commit()
    return get_group(me, gid)


def add_group_member(me: str, gid: str, other: str) -> dict:
    other = (other or "").strip().lower()
    with store._lock, closing(store._conn()) as c:
        if not c.execute("SELECT 1 FROM group_members WHERE group_id=? AND username=?", (gid, me)).fetchone():
            raise AccountError("Bạn không thuộc nhóm này")
        if not _are_friends(c, me, other):
            raise AccountError("Chỉ thêm được người đã là bạn bè của bạn")
        c.execute("INSERT OR IGNORE INTO group_members VALUES (?,?)", (gid, other))
        c.commit()
    return get_group(me, gid)


def get_group(me: str, gid: str) -> dict:
    with closing(store._conn()) as c:
        g = c.execute("SELECT id, name, owner FROM groups WHERE id=?", (gid,)).fetchone()
        mem = c.execute(
            "SELECT u.username, u.display FROM group_members m JOIN users u ON u.username=m.username "
            "WHERE m.group_id=? ORDER BY u.display",
            (gid,),
        ).fetchall()
    if not g or me not in [m[0] for m in mem]:
        raise AccountError("Không tìm thấy nhóm")
    return {"id": g[0], "name": g[1], "owner": g[2], "members": [{"username": u, "display": d} for u, d in mem]}


def list_groups(me: str) -> list[dict]:
    with closing(store._conn()) as c:
        ids = [r[0] for r in c.execute("SELECT group_id FROM group_members WHERE username=?", (me,)).fetchall()]
    return [get_group(me, i) for i in ids]
