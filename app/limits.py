"""Giới hạn đơn giản trong bộ nhớ (một tiến trình): chống dò mật khẩu và giới hạn số kèo mỗi ngày
(mỗi kèo gọi model AI bằng key của nhóm). Đủ cho bản thi chạy một worker."""
import os
import threading
import time

_lock = threading.Lock()
_fails: dict[str, list[float]] = {}
_bills: dict[str, list[float]] = {}

LOGIN_MAX_FAILS = 5  # mỗi tài khoản trên mỗi máy (IP): gõ sai 5 lần thì đợi
LOGIN_MAX_FAILS_ALL = 30  # mỗi tài khoản trên mọi máy cộng lại: chặn dò mật khẩu từ nhiều nơi
LOGIN_WINDOW_S = 10 * 60


def _recent(rows: list[float], window: float, now: float) -> list[float]:
    return [t for t in rows if now - t < window]


def _k(key: str) -> str:
    """Tách theo file dữ liệu để mỗi môi trường (và mỗi test) có bộ đếm riêng."""
    return f"{os.getenv('BILLS_DB', '')}|{key}"


def login_blocked(username: str, ip: str = "") -> bool:
    """Một người gõ sai nhiều lần chỉ khóa máy của người đó, không khóa tài khoản dùng chung (vd tài khoản giám khảo)."""
    now = time.time()
    with _lock:
        mine = _fails[_k(f"{username}|{ip}")] = _recent(_fails.get(_k(f"{username}|{ip}"), []), LOGIN_WINDOW_S, now)
        everyone = _fails[_k(username)] = _recent(_fails.get(_k(username), []), LOGIN_WINDOW_S, now)
        return len(mine) >= LOGIN_MAX_FAILS or len(everyone) >= LOGIN_MAX_FAILS_ALL


def login_failed(username: str, ip: str = "") -> None:
    now = time.time()
    with _lock:
        _fails.setdefault(_k(f"{username}|{ip}"), []).append(now)
        _fails.setdefault(_k(username), []).append(now)


def login_ok(username: str, ip: str = "") -> None:
    with _lock:
        _fails.pop(_k(f"{username}|{ip}"), None)


def bill_allowed(username: str) -> bool:
    """Mỗi người tối đa MAX_BILLS_PER_DAY kèo trong 24 giờ (mặc định 40)."""
    limit = int(os.getenv("MAX_BILLS_PER_DAY", "40") or 40)
    username = _k(username)
    now = time.time()
    with _lock:
        rows = _bills[username] = _recent(_bills.get(username, []), 24 * 3600, now)
        if len(rows) >= limit:
            return False
        rows.append(now)
        return True


def reset() -> None:
    """Dùng trong test."""
    with _lock:
        _fails.clear()
        _bills.clear()
