"""API cho app di động: trang chủ, danh sách chờ thu / đang nợ, theo dõi một kèo, nhắc nợ.

Mọi con số do code tính từ bill đã lưu (AI chỉ viết lời nhắc). Mỗi lần gọi đọc lại toàn bộ bill: đủ dùng cho bản thi."""
import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from src import llm
from src.calc import norm

from . import notifications, reconcile, store
from .accounts_api import current_user

router = APIRouter(prefix="/api")

FMT = "%Y-%m-%d %H:%M:%S"
REMIND_COOLDOWN_H = 12  # mỗi người tối đa một lời nhắc mỗi 12 giờ, tránh spam
TONES = {"kheo": "khéo", "lay": "lầy"}


# ---------- tiện ích ----------

def _parse(ts: str | None) -> datetime | None:
    try:
        return datetime.strptime(ts, FMT) if ts else None
    except ValueError:
        return None


def _now() -> datetime:
    return datetime.now()


def title_of(bill: dict) -> str:
    if bill.get("title"):
        return bill["title"]
    d = _parse(bill.get("created"))
    return f"Kèo {d.strftime('%d/%m')}" if d else "Kèo"


def _days_since(ts: str | None, now: datetime) -> int:
    t = _parse(ts)
    return max(0, (now - t).days) if t else 0


def request_state(req: dict, now: datetime | None = None) -> dict:
    """Trạng thái một khoản để app hiện chip. `code`: received | claimed_paid | agreed | not_opened | opened.
    `days`: số ngày từ lúc gửi yêu cầu. `label`: câu tiếng Việt gợi ý để hiện thẳng."""
    now = now or _now()
    days = _days_since(req.get("sent_at"), now)
    if req["status"] == "received" or reconcile.received_total(req) >= req["amount"]:
        code, label = "received", "Đã trả"
    elif req["status"] == "claimed_paid":
        code, label = "claimed_paid", "Đã báo chuyển"
    elif req.get("agreed_at"):
        code, label = "agreed", "Đã đồng ý · đang chuyển"
    elif not req.get("opened_at"):
        code, label = "not_opened", "Chưa mở link" + (f" · {days} ngày rồi" if days >= 1 else "")
    else:
        code, label = "opened", f"{days} ngày rồi" if days >= 1 else "Đã mở"
    return {"code": code, "days": days, "label": label}


def _last_reminder_age_h(req: dict, now: datetime) -> float | None:
    last = _parse((req.get("reminders") or [{}])[-1].get("at")) if req.get("reminders") else None
    return (now - last).total_seconds() / 3600 if last else None


def can_remind(req: dict, now: datetime) -> bool:
    age = _last_reminder_age_h(req, now)
    return req["status"] != "received" and (age is None or age >= REMIND_COOLDOWN_H)


def _owed(req: dict) -> int:
    return max(0, req["amount"] - reconcile.received_total(req))


def _bill_status(bill: dict) -> dict:
    """Trạng thái cả kèo cho chip ở trang chủ."""
    reqs = bill.get("requests", [])
    if bill["status"] != "requested":
        return {"code": bill["status"], "label": "Nháp" if bill["status"] != "needs_clarification" else "Cần trả lời AI", "waiting": 0}
    waiting = sum(1 for r in reqs if _owed(r) > 0)
    if waiting == 0:
        return {"code": "settled", "label": "Xong rồi", "waiting": 0}
    return {"code": "collecting", "label": f"Chờ {waiting} người", "waiting": waiting}


def viewer_state(bill: dict, me: str, now: datetime | None = None) -> dict:
    """Trạng thái kèo nhìn từ phía mình, cho chip ở danh sách kèo (lịch sử nhóm, kèo gần đây).
    Mình trả quán: "Thu đủ rồi" / "Cần nhắc N người" (có người trễ từ 1 ngày) / "Chờ thu X".
    Mình được chia: "Bạn nợ X" / "Bạn đã trả". `tone`: màu chip (g xanh, y vàng, r đỏ)."""
    if bill["status"] != "requested":
        return {**_bill_status(bill), "tone": "r" if bill["status"] == "needs_clarification" else ""}
    now = now or _now()
    reqs = bill.get("requests", [])
    if bill.get("owner") == me:
        owing = [r for r in reqs if _owed(r) > 0]
        if not owing:
            return {"code": "settled", "label": "Thu đủ rồi", "tone": "g", "missing": 0, "late": 0}
        missing = sum(_owed(r) for r in owing)
        late = sum(1 for r in owing if (st := request_state(r, now))["code"] in ("not_opened", "opened") and st["days"] >= 1)
        if late:
            return {"code": "remind", "label": f"Cần nhắc {late} người", "tone": "r", "missing": missing, "late": late}
        return {"code": "collecting", "label": f"Chờ thu {notifications.money(missing)}", "tone": "y", "missing": missing, "late": 0}
    mine = next((r for r in reqs if r.get("username") == me), None)
    if mine is None:
        return {**_bill_status(bill), "tone": ""}
    owed = _owed(mine)
    if owed:
        return {"code": "owe", "label": f"Bạn nợ {notifications.money(owed)}", "tone": "r", "missing": owed}
    return {"code": "paid", "label": "Bạn đã trả", "tone": "g", "missing": 0}


def _get_owned(bill_id: str, user: dict) -> dict:
    bill = store.load(bill_id)
    if not bill:
        raise HTTPException(404, "Không tìm thấy kèo")
    if bill.get("owner") != user["username"]:
        raise HTTPException(403, "Bạn không phải người tạo kèo này")
    return bill


# ---------- trang chủ ----------

def _receivable_bills(username: str) -> list[dict]:
    return [
        b for b in store.all_bills()
        if b.get("owner") == username and b["status"] == "requested" and any(_owed(r) > 0 for r in b["requests"])
    ]


def _payable_requests(username: str) -> list[tuple[dict, dict]]:
    return [
        (b, r) for b in store.all_bills() for r in b.get("requests", [])
        if r.get("username") == username and _owed(r) > 0
    ]


@router.get("/home")
def home(user: dict = Depends(current_user)):
    me = user["username"]
    recv = _receivable_bills(me)
    pay = _payable_requests(me)
    recv_people = [r for b in recv for r in b["requests"] if _owed(r) > 0]

    mine = []  # kèo mình tạo, hoặc kèo đã gửi yêu cầu mà mình có tên
    for b in store.all_bills():
        is_owner = b.get("owner") == me
        if is_owner or (b["status"] == "requested" and me in b.get("people", {}).values()):
            mine.append(b)
    mine.sort(key=lambda b: b["created"], reverse=True)

    return {
        "user": user,
        "receivable": {  # "Bạn đang chờ thu"
            "amount": sum(_owed(r) for r in recv_people),
            "bills": len(recv),
            "people": len(recv_people),
        },
        "payable": {  # "Bạn đang nợ"
            "amount": sum(_owed(r) for _, r in pay),
            "bills": len(pay),
            "payers": list(dict.fromkeys(b["payer"] for b, _ in pay)),
        },
        "unread_notifications": notifications.unread_count(me),
        "recent": [
            {
                "bill_id": b["id"], "title": title_of(b), "created": b["created"],
                "total": (b.get("result") or {}).get("total"), "is_owner": b.get("owner") == me,
                "status": _bill_status(b), "me_state": viewer_state(b, me),
            }
            for b in mine[:3]
        ],
    }


@router.get("/home/receivable")
def receivable(user: dict = Depends(current_user)):
    """Danh sách "chờ thu": mỗi kèo mình đã trả quán mà còn người chưa trả."""
    now = _now()
    out = []
    for b in sorted(_receivable_bills(user["username"]), key=lambda b: b["created"], reverse=True):
        reqs = b["requests"]
        to_collect = sum(r["amount"] for r in reqs)
        got = sum(min(reconcile.received_total(r), r["amount"]) for r in reqs)
        out.append(
            {
                "bill_id": b["id"], "title": title_of(b), "created": b["created"], "group": b["group"]["name"],
                "paid_count": sum(1 for r in reqs if _owed(r) == 0), "total_count": len(reqs),
                "remaining": to_collect - got,
                "progress": round(got * 100 / to_collect) if to_collect else 0,
                "people": [
                    {
                        "member": r["member"], "username": r["username"], "amount": r["amount"], "missing": _owed(r),
                        "state": request_state(r, now), "can_remind": can_remind(r, now),
                    }
                    for r in reqs if _owed(r) > 0
                ],
            }
        )
    return out


@router.get("/home/payable")
def payable(user: dict = Depends(current_user)):
    """Danh sách "đang nợ": các khoản mình phải chuyển, mới nhất trước."""
    now = _now()
    rows = sorted(_payable_requests(user["username"]), key=lambda br: br[0]["created"], reverse=True)
    return [
        {
            "bill_id": b["id"], "title": title_of(b), "created": b["created"], "group": b["group"]["name"],
            "payer": b["payer"], "payer_username": b.get("owner"), "amount": r["amount"], "missing": _owed(r),
            "token": r["token"], "state": request_state(r, now), "reminders": len(r.get("reminders") or []),
            "people_in_bill": len(b.get("members", [])),
        }
        for b, r in rows
    ]


# ---------- theo dõi một kèo ----------

@router.get("/bills/{bill_id}/tracking")
def tracking(bill_id: str, user: dict = Depends(current_user)):
    bill = _get_owned(bill_id, user)
    if bill["status"] != "requested":
        raise HTTPException(409, "Kèo chưa gửi yêu cầu nên chưa có gì để theo dõi")
    return tracking_data(bill)


def tracking_data(bill: dict) -> dict:
    """Số liệu trang theo dõi kèo. Người tạo kèo xem đủ; trang "cả kèo" của người được chia (main.pay_board)
    dùng lại rồi bỏ phần nhắc nợ."""
    now = _now()
    reqs = bill["requests"]
    to_collect = sum(r["amount"] for r in reqs)
    collected = sum(min(reconcile.received_total(r), r["amount"]) for r in reqs)

    ranked = []
    for r in reqs:
        paid, sent = _parse(r.get("paid_at")), _parse(r.get("sent_at"))
        if r["status"] == "received" and paid and sent:
            ranked.append((max(0, int((paid - sent).total_seconds())), r))
    ranked.sort(key=lambda x: x[0])

    return {
        "bill_id": bill["id"], "title": title_of(bill), "created": bill["created"],
        "total": (bill.get("result") or {}).get("total"),
        "collected": collected, "remaining": to_collect - collected, "to_collect": to_collect,
        "progress": round(collected * 100 / to_collect) if to_collect else 0,
        "settled": reconcile.summary(bill)["settled"],
        "segments": [  # thanh tiến độ chia theo người
            {"member": r["member"], "amount": r["amount"], "pct": round(r["amount"] * 100 / to_collect, 2) if to_collect else 0,
             "paid": _owed(r) == 0}
            for r in reqs
        ],
        "ranking": [  # "Ai trả nhanh nhất?", tối đa 3 người
            {"rank": i + 1, "member": r["member"], "amount": r["amount"], "seconds_after_sent": secs}
            for i, (secs, r) in enumerate(ranked[:3])
        ],
        "owing": [
            {
                "member": r["member"], "username": r["username"], "amount": r["amount"], "missing": _owed(r),
                "state": request_state(r, now), "reminders": len(r.get("reminders") or []),
                "can_remind": can_remind(r, now),
            }
            for r in reqs if _owed(r) > 0
        ],
        "payer": bill["payer"],
        "people": [  # mọi người được chia, ai trả rồi ai chưa (trang cả kèo của người được chia)
            {"member": r["member"], "amount": r["amount"], "missing": _owed(r), "paid": _owed(r) == 0,
             "state": request_state(r, now)}
            for r in reqs
        ],
    }


# ---------- nhắc nợ ----------

class RemindBody(BaseModel):
    member: str | None = None  # trống = nhắc mọi người còn nợ trong kèo
    tone: str = "khéo"  # "khéo" hoặc "lầy"


def _tone(raw: str) -> str:
    t = TONES.get(norm(raw))
    if not t:
        raise HTTPException(400, "Kiểu nhắc phải là 'khéo' hoặc 'lầy'")
    return t


def _fallback_text(payer: str, member: str, amount: int, title: str, tone: str) -> str:
    money = notifications.money(amount)
    if tone == "lầy":
        return f"{member} ơi, {money} tiền {title} của {payer} đang nằm chờ bạn đó. Ví bạn bị khóa hay sao ấy? 😏"
    return f"{member} ơi, nhắc nhẹ nhé: phần {money} của {title} bạn gửi {payer} giúp mình với. Cảm ơn bạn!"


@router.post("/bills/{bill_id}/remind")
def remind(bill_id: str, body: RemindBody, user: dict = Depends(current_user)):
    tone = _tone(body.tone)
    bill = _get_owned(bill_id, user)
    if bill["status"] != "requested":
        raise HTTPException(409, "Kèo chưa gửi yêu cầu nên chưa nhắc được")
    now = _now()
    targets = [
        r for r in bill["requests"]
        if _owed(r) > 0 and (body.member is None or norm(r["member"]) == norm(body.member))
    ]
    if body.member is not None and not targets:
        raise HTTPException(404, "Không có người này đang nợ trong kèo")

    title = title_of(bill)
    # viết lời nhắc (gọi model, chậm) ngoài khóa, chỉ cho người còn nhắc được
    texts: dict[str, str] = {}
    for r in targets:
        if can_remind(r, now):
            try:
                texts[r["member"]] = llm.write_reminder(bill["payer"], r["member"], _owed(r), title, tone, request_state(r, now)["days"])
            except Exception:  # noqa: BLE001 - model lỗi thì dùng câu mẫu, không để việc nhắc thất bại
                texts[r["member"]] = _fallback_text(bill["payer"], r["member"], _owed(r), title, tone)

    results = []
    target_names = {t["member"] for t in targets}
    with reconcile._lock:
        bill = store.load(bill_id)  # đọc lại trong khóa để không đè kết quả của webhook
        for r in bill["requests"]:
            if r["member"] not in target_names:
                continue
            now = _now()
            if _owed(r) == 0:
                results.append({"member": r["member"], "sent": False, "reason": "paid"})
            elif r["member"] not in texts or not can_remind(r, now):
                results.append({"member": r["member"], "sent": False, "reason": "cooldown"})
            else:
                text = texts[r["member"]]
                r.setdefault("reminders", []).append({"at": time.strftime(FMT), "tone": tone, "text": text})
                notifications.notify(
                    r["username"], "reminder", f"{bill['payer']} nhắc bạn trả {notifications.money(_owed(r))}", text,
                    {"bill_id": bill["id"], "token": r["token"]},
                )
                results.append({"member": r["member"], "sent": True, "text": text, "tone": tone})
        store.save(bill)
    return {"results": results, "cooldown_hours": REMIND_COOLDOWN_H}
