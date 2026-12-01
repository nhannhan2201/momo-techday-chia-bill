"""Tài khoản, bạn bè, nhóm (SQLite). Mật khẩu băm bằng scrypt của thư viện chuẩn, không lưu mật khẩu gốc."""
import hashlib
import hmac
import json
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


def normalize_phone(phone: str | None) -> str:
    """'+84 909 123 168' -> '0909123168'. Trống thì trả ''. Sai định dạng thì báo lỗi."""
    digits = re.sub(r"\D", "", phone or "")
    if not digits:
        return ""
    if digits.startswith("84") and len(digits) in (11, 12):
        digits = "0" + digits[2:]
    if not re.fullmatch(r"0\d{9,10}", digits):
        raise AccountError("Số điện thoại gồm 10 hoặc 11 chữ số, ví dụ 0909123168")
    return digits


def mask_phone(phone: str | None) -> str:
    """'0909123168' -> '0909 *** 168' (hiện cho người khác)."""
    p = phone or ""
    return f"{p[:4]} *** {p[-3:]}" if len(p) >= 9 else p


DEFAULT_SETTINGS = {
    "fee_by_share": True,  # chia phí phục vụ và VAT theo phần ăn
    "round": True,  # làm tròn 100đ, người trả quán gánh phần lẻ
    "auto_remind": True,  # tự nhắc người chưa trả sau 24 giờ
    "recap": True,  # có tên trong tổng kết tháng
    "tone": "khéo",  # kiểu nhắc nợ mặc định: khéo hoặc lầy
}


def register(username: str, display: str, password: str, phone: str = "") -> str:
    username = clean_username(username)
    display = (display or "").strip()
    if not 1 <= len(display) <= 30:
        raise AccountError("Tên hiển thị dài 1-30 ký tự")
    if len(password or "") < 6:
        raise AccountError("Mật khẩu tối thiểu 6 ký tự")
    phone = normalize_phone(phone)
    with store._lock, closing(store._conn()) as c:
        if c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise AccountError("Tên đăng nhập đã có người dùng")
        if phone and c.execute("SELECT 1 FROM users WHERE phone=?", (phone,)).fetchone():
            raise AccountError("Số điện thoại này đã có người dùng")
        c.execute(
            "INSERT INTO users (username, display, pw, phone) VALUES (?,?,?,?)", (username, display, _hash(password), phone)
        )
        c.commit()
    return username


def get_profile(username: str) -> dict | None:
    with closing(store._conn()) as c:
        row = c.execute("SELECT username, display, phone, settings FROM users WHERE username=?", (username,)).fetchone()
    if not row:
        return None
    try:
        saved = json.loads(row[3] or "{}")
    except ValueError:
        saved = {}
    return {"username": row[0], "display": row[1], "phone": row[2], "settings": {**DEFAULT_SETTINGS, **saved}}


def get_settings(username: str) -> dict:
    p = get_profile(username)
    return p["settings"] if p else dict(DEFAULT_SETTINGS)


def change_password(username: str, old: str, new: str) -> None:
    """Đổi mật khẩu: phải đúng mật khẩu cũ."""
    if len(new or "") < 6:
        raise AccountError("Mật khẩu mới tối thiểu 6 ký tự")
    with closing(store._conn()) as c:
        row = c.execute("SELECT pw FROM users WHERE username=?", (username,)).fetchone()
    if not row or not _check(old or "", row[0]):
        raise AccountError("Mật khẩu cũ chưa đúng")
    with store._lock, closing(store._conn()) as c:
        c.execute("UPDATE users SET pw=? WHERE username=?", (_hash(new), username))
        c.commit()


def update_profile(username: str, display: str | None = None, phone: str | None = None) -> dict:
    sets, args = [], []
    if display is not None:
        display = display.strip()
        if not 1 <= len(display) <= 30:
            raise AccountError("Tên hiển thị dài 1-30 ký tự")
        sets.append("display=?")
        args.append(display)
    with store._lock, closing(store._conn()) as c:
        if phone is not None:
            phone = normalize_phone(phone)
            if phone and c.execute("SELECT 1 FROM users WHERE phone=? AND username<>?", (phone, username)).fetchone():
                raise AccountError("Số điện thoại này đã có người dùng")
            sets.append("phone=?")
            args.append(phone)
        if sets:
            c.execute(f"UPDATE users SET {', '.join(sets)} WHERE username=?", (*args, username))
            c.commit()
    return get_profile(username)


def update_settings(username: str, changes: dict) -> dict:
    current = get_settings(username)
    for k, v in (changes or {}).items():
        if k not in DEFAULT_SETTINGS:
            raise AccountError(f"Không có cài đặt '{k}'")
        if k == "tone":
            if v not in ("khéo", "lầy"):
                raise AccountError("Kiểu nhắc phải là 'khéo' hoặc 'lầy'")
        elif not isinstance(v, bool):
            raise AccountError(f"Cài đặt '{k}' phải là true hoặc false")
        current[k] = v
    with store._lock, closing(store._conn()) as c:
        c.execute("UPDATE users SET settings=? WHERE username=?", (json.dumps(current, ensure_ascii=False), username))
        c.commit()
    return current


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
    """Tìm theo tên đăng nhập (từ 2 ký tự, khớp phần đầu) hoặc theo đúng số điện thoại."""
    q = (q or "").strip().lower()
    if len(q) < 2:
        return []
    digits = re.sub(r"\D", "", q)
    if len(digits) >= 9 and len(digits) >= len(q.replace(" ", "").replace("+", "")) - 1:
        try:
            phone = normalize_phone(q)
        except AccountError:
            return []
        with closing(store._conn()) as c:
            rows = c.execute(
                "SELECT username, display, phone FROM users WHERE phone=? AND username<>?", (phone, me)
            ).fetchall()
        return [{"username": u, "display": d, "phone": mask_phone(p)} for u, d, p in rows]
    with closing(store._conn()) as c:
        rows = c.execute(
            "SELECT username, display, phone FROM users WHERE username LIKE ? ESCAPE '\\' AND username<>? ORDER BY username LIMIT 10",
            (q.replace("%", "").replace("_", r"\_") + "%", me),
        ).fetchall()
    return [{"username": u, "display": d, "phone": mask_phone(p)} for u, d, p in rows]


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
            """SELECT f.a, f.b, f.requested_by, f.status, u.username, u.display, u.phone FROM friends f
               JOIN users u ON u.username = CASE WHEN f.a=? THEN f.b ELSE f.a END
               WHERE f.a=? OR f.b=?""",
            (me, me, me),
        ).fetchall()
    out = {"friends": [], "incoming": [], "outgoing": []}
    for _a, _b, by, status, uname, disp, phone in rows:
        item = {"username": uname, "display": disp, "phone": mask_phone(phone)}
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


def create_group(me: str, name: str, members: list[str], icon: str = "", auto_remind: bool = True) -> dict:
    name = (name or "").strip()
    if not 1 <= len(name) <= 40:
        raise AccountError("Tên nhóm dài 1-40 ký tự")
    members = list(dict.fromkeys(m.strip().lower() for m in members if m.strip() and m.strip().lower() != me))
    gid = store.new_id()
    with store._lock, closing(store._conn()) as c:
        for m in members:
            if not _are_friends(c, me, m):
                raise AccountError(f"'{m}' chưa là bạn bè của bạn nên chưa thêm vào nhóm được")
        c.execute(
            "INSERT INTO groups (id, name, owner, icon, auto_remind) VALUES (?,?,?,?,?)",
            (gid, name, me, (icon or "")[:20], 1 if auto_remind else 0),
        )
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
        g = c.execute("SELECT id, name, owner, icon, auto_remind FROM groups WHERE id=?", (gid,)).fetchone()
        mem = c.execute(
            "SELECT u.username, u.display FROM group_members m JOIN users u ON u.username=m.username "
            "WHERE m.group_id=? ORDER BY u.display",
            (gid,),
        ).fetchall()
    if not g or me not in [m[0] for m in mem]:
        raise AccountError("Không tìm thấy nhóm")
    return {
        "id": g[0], "name": g[1], "owner": g[2], "icon": g[3], "auto_remind": bool(g[4]),
        "members": [{"username": u, "display": d} for u, d in mem],
    }


def update_group(me: str, gid: str, name: str | None = None, icon: str | None = None, auto_remind: bool | None = None) -> dict:
    get_group(me, gid)  # kiểm tra mình thuộc nhóm
    sets, args = [], []
    if name is not None:
        name = name.strip()
        if not 1 <= len(name) <= 40:
            raise AccountError("Tên nhóm dài 1-40 ký tự")
        sets.append("name=?")
        args.append(name)
    if icon is not None:
        sets.append("icon=?")
        args.append(icon[:20])
    if auto_remind is not None:
        sets.append("auto_remind=?")
        args.append(1 if auto_remind else 0)
    if sets:
        with store._lock, closing(store._conn()) as c:
            c.execute(f"UPDATE groups SET {', '.join(sets)} WHERE id=?", (*args, gid))
            c.commit()
    return get_group(me, gid)


def leave_group(me: str, gid: str) -> None:
    get_group(me, gid)
    with store._lock, closing(store._conn()) as c:
        c.execute("DELETE FROM group_members WHERE group_id=? AND username=?", (gid, me))
        c.commit()


def group_auto_remind(gid: str) -> bool:
    if not gid:
        return True
    with closing(store._conn()) as c:
        row = c.execute("SELECT auto_remind FROM groups WHERE id=?", (gid,)).fetchone()
    return bool(row[0]) if row else True


def displays(usernames: list[str]) -> dict[str, str]:
    """Tên hiển thị của nhiều người cùng lúc."""
    if not usernames:
        return {}
    with closing(store._conn()) as c:
        rows = c.execute(
            f"SELECT username, display FROM users WHERE username IN ({','.join('?' * len(usernames))})", list(usernames)
        ).fetchall()
    return dict(rows)


def are_friends(x: str, y: str) -> bool:
    with closing(store._conn()) as c:
        return _are_friends(c, x, y)


def list_groups(me: str) -> list[dict]:
    with closing(store._conn()) as c:
        ids = [r[0] for r in c.execute("SELECT group_id FROM group_members WHERE username=?", (me,)).fetchall()]
    return [get_group(me, i) for i in ids]
