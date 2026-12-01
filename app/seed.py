"""Tạo tài khoản demo: ba người đã là bạn bè và có sẵn một nhóm. Chạy: python -m app.seed
Mật khẩu demo ghi công khai trong tài liệu nộp, chỉ dùng cho bản thi (đặt DEMO_PASSWORD để đổi)."""
import os
from contextlib import closing

from . import accounts, store

DEMO = [("nhan", "Nhân"), ("nam", "Nam"), ("khanh", "Khánh")]


def seed() -> None:
    password = os.getenv("DEMO_PASSWORD", "demo123")
    with closing(store._conn()) as c:
        have = {r[0] for r in c.execute("SELECT username FROM users").fetchall()}
    for u, d in DEMO:
        if u not in have:
            accounts.register(u, d, password)
    for u, _ in DEMO[1:]:
        accounts.request_friend("nhan", u)
    accounts.request_friend("nam", "khanh")
    for u, _ in DEMO[1:]:
        try:
            accounts.accept_friend(u, "nhan")
        except accounts.AccountError:
            pass
    try:
        accounts.accept_friend("khanh", "nam")
    except accounts.AccountError:
        pass
    if not accounts.list_groups("nhan"):
        accounts.create_group("nhan", "Nhóm đi ăn", ["nam", "khanh"])


if __name__ == "__main__":
    seed()
    print("Đã tạo tài khoản demo: nhan, nam, khanh")
