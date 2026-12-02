"""Việc chạy nền: tự nhắc người chưa trả sau 24 giờ (bật/tắt ở tab Tôi và ở từng nhóm).

Chạy trong cùng tiến trình web (một luồng nền). Đủ cho bản thi chạy một worker; khi mở rộng thì chuyển sang cron."""
import logging
import os
import threading
import time
from datetime import datetime

from src import llm

from . import accounts, home, notifications, reconcile, store

AUTO_REMIND_AFTER_H = 24
log = logging.getLogger("jobs")


def _last_touch(r: dict) -> datetime | None:
    """Lần gần nhất người này được nhắc, hoặc lúc gửi link nếu chưa nhắc lần nào."""
    if r.get("reminders"):
        return home._parse(r["reminders"][-1].get("at"))
    return home._parse(r.get("sent_at"))


def _due(r: dict, now: datetime) -> bool:
    last = _last_touch(r)
    return bool(r.get("username")) and home._owed(r) > 0 and last is not None and (
        (now - last).total_seconds() >= AUTO_REMIND_AFTER_H * 3600
    )


def auto_remind_once(now: datetime | None = None) -> list[dict]:
    """Nhắc mọi khoản đến hạn. Trả về danh sách đã nhắc (để ghi log và test)."""
    now = now or home._now()
    sent: list[dict] = []
    for b in store.all_bills():
        if b.get("status") != "requested" or not b.get("owner"):
            continue
        st = accounts.get_settings(b["owner"])
        if not st.get("auto_remind", True) or not accounts.group_auto_remind((b.get("group") or {}).get("id", "")):
            continue
        tone = st.get("tone", "khéo")
        title = home.title_of(b)
        for r in b.get("requests", []):
            if not _due(r, now):
                continue
            days = home.request_state(r, now)["days"]
            try:
                text = llm.write_reminder(b["payer"], r["member"], home._owed(r), title, tone, days)
            except Exception:  # noqa: BLE001 - model lỗi thì dùng câu mẫu
                text = home._fallback_text(b["payer"], r["member"], home._owed(r), title, tone)
            with reconcile._lock:
                fresh = store.load(b["id"])
                req = next((x for x in fresh.get("requests", []) if x["token"] == r["token"]), None)
                if not req or not _due(req, now):
                    continue
                req.setdefault("reminders", []).append(
                    {"at": now.strftime(home.FMT), "tone": tone, "text": text, "auto": True}
                )
                store.save(fresh)
            notifications.notify(
                r["username"], "reminder", f"{b['payer']} nhắc bạn trả {notifications.money(home._owed(r))}", text,
                {"bill_id": b["id"], "token": r["token"]},
            )
            sent.append({"bill_id": b["id"], "member": r["member"], "tone": tone})
    return sent


def _loop(interval_s: int) -> None:
    while True:
        time.sleep(interval_s)
        try:
            done = auto_remind_once()
            if done:
                log.info("tự nhắc %d khoản", len(done))
        except Exception:  # noqa: BLE001 - không để luồng nền chết
            log.exception("tự nhắc lỗi")


def start_background() -> None:
    """Bật bằng AUTO_REMIND=1 (mặc định bật). AUTO_REMIND_INTERVAL_S: mấy giây kiểm tra một lần (mặc định 900)."""
    if os.getenv("AUTO_REMIND", "1") != "1":
        return
    interval = int(os.getenv("AUTO_REMIND_INTERVAL_S", "900") or 900)
    threading.Thread(target=_loop, args=(interval,), daemon=True, name="auto-remind").start()
