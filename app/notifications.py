"""Hộp thông báo trong app. Người tạo kèo gửi yêu cầu, nhắc nợ, người trả báo đã chuyển... đều ghi vào đây;
app lấy bằng cách gọi /api/notifications (hoặc /api/notifications/count để hiện chấm đỏ).
CHƯA có thông báo đẩy tới điện thoại (cần Firebase), app tạm thời gọi định kỳ."""
import json
import time
from contextlib import closing

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from . import store
from .accounts_api import current_user

router = APIRouter(prefix="/api")

KINDS = {
    "request",  # có người rủ mình trả phần của kèo
    "reminder",  # người tạo kèo nhắc mình trả
    "agreed",  # người được chia bấm "đồng ý phần này"
    "claimed_paid",  # người được chia báo đã chuyển (chưa xác minh)
    "received",  # tiền về khớp mã và đúng số tiền
}


def money(n: int) -> str:
    return f"{n:,}".replace(",", ".") + "đ"


def notify(username: str, kind: str, title: str, body: str, data: dict | None = None) -> str:
    assert kind in KINDS, kind
    nid = store.new_id()
    with store._lock, closing(store._conn()) as c:
        c.execute(
            "INSERT INTO notifications (id, username, kind, title, body, data, created) VALUES (?,?,?,?,?,?,?)",
            (nid, username, kind, title, body, json.dumps(data or {}, ensure_ascii=False), time.strftime("%Y-%m-%d %H:%M:%S")),
        )
        c.commit()
    return nid


def _row(r) -> dict:
    return {"id": r[0], "kind": r[1], "title": r[2], "body": r[3], "data": json.loads(r[4]), "created": r[5], "read": bool(r[6])}


def list_for(username: str, unread_only: bool = False, limit: int = 50) -> list[dict]:
    sql = "SELECT id, kind, title, body, data, created, read FROM notifications WHERE username=?"
    if unread_only:
        sql += " AND read=0"
    sql += " ORDER BY created DESC, rowid DESC LIMIT ?"
    with closing(store._conn()) as c:
        return [_row(r) for r in c.execute(sql, (username, max(1, min(limit, 200)))).fetchall()]


def unread_count(username: str) -> int:
    with closing(store._conn()) as c:
        return c.execute("SELECT COUNT(*) FROM notifications WHERE username=? AND read=0", (username,)).fetchone()[0]


def mark_read(username: str, ids: list[str] | None) -> int:
    """`ids` trống hoặc None = đánh dấu đã đọc tất cả."""
    with store._lock, closing(store._conn()) as c:
        if ids:
            marks = ",".join("?" * len(ids))
            n = c.execute(f"UPDATE notifications SET read=1 WHERE username=? AND read=0 AND id IN ({marks})", (username, *ids)).rowcount
        else:
            n = c.execute("UPDATE notifications SET read=1 WHERE username=? AND read=0", (username,)).rowcount
        c.commit()
    return n


class ReadBody(BaseModel):
    ids: list[str] | None = None


@router.get("/notifications")
def get_notifications(unread_only: bool = False, limit: int = 50, user: dict = Depends(current_user)):
    return list_for(user["username"], unread_only, limit)


@router.get("/notifications/count")
def get_count(user: dict = Depends(current_user)):
    return {"unread": unread_count(user["username"])}


@router.post("/notifications/read")
def post_read(body: ReadBody, user: dict = Depends(current_user)):
    return {"marked": mark_read(user["username"], body.ids)}
