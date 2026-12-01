"""Tab Tôi và Tổng kết tháng: hồ sơ, số điện thoại, cài đặt chia bill, chỉ số trả tiền, tổng kết "wrapped".

Mọi con số tính bằng code từ các kèo đã lưu (không dùng AI)."""
import re
import time
from collections import Counter
from datetime import datetime

import io

import qrcode
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from src.calc import norm

from . import accounts, store
from .accounts_api import current_user

router = APIRouter(prefix="/api")

FMT = "%Y-%m-%d %H:%M:%S"
TEA_PRICE = 35_000  # "≈ N ly trà đào"


def _parse(ts: str | None) -> datetime | None:
    try:
        return datetime.strptime(ts, FMT) if ts else None
    except ValueError:
        return None


def _hours(r: dict) -> float | None:
    """Số giờ từ lúc gửi link tới lúc đủ tiền."""
    sent, paid = _parse(r.get("sent_at")), _parse(r.get("paid_at"))
    if not sent or not paid or r.get("status") != "received":
        return None
    return max(0.0, (paid - sent).total_seconds() / 3600)


def _requested(bills: list[dict] | None = None) -> list[dict]:
    return [b for b in (bills if bills is not None else store.all_bills()) if b.get("status") == "requested"]


def _avg_hours_by_user(bills: list[dict]) -> dict[str, float]:
    rows: dict[str, list[float]] = {}
    for b in bills:
        for r in b.get("requests", []):
            h = _hours(r)
            if h is not None and r.get("username"):
                rows.setdefault(r["username"], []).append(h)
    return {u: sum(v) / len(v) for u, v in rows.items()}


def reputation(avg_hours: float | None) -> dict:
    if avg_hours is None:
        return {"code": "none", "label": "Chưa có"}
    if avg_hours <= 3:
        return {"code": "fast", "label": "Siêu tốc"}
    if avg_hours <= 24:
        return {"code": "good", "label": "Nhanh nhẹn"}
    if avg_hours <= 72:
        return {"code": "slow", "label": "Hơi chậm"}
    return {"code": "late", "label": "Hay quên"}


def stats_for(username: str) -> dict:
    bills = _requested()
    mine_debts = [r for b in bills for r in b.get("requests", []) if r.get("username") == username]
    delays = [h for h in (_hours(r) for r in mine_debts) if h is not None]
    avg = sum(delays) / len(delays) if delays else None
    others = _avg_hours_by_user(bills)
    others.pop(username, None)
    faster = round(100 * sum(1 for v in others.values() if v > avg) / len(others)) if (avg is not None and others) else None
    recent = time.strftime(FMT, time.localtime(time.time() - 30 * 86400))
    advanced_30d = sum(1 for b in bills if b.get("owner") == username and b["created"] >= recent)
    return {
        "bills_joined": sum(1 for b in bills if username in (b.get("people") or {}).values()),
        "advanced": sum(1 for b in bills if b.get("owner") == username),
        "advanced_30d": advanced_30d,
        "on_time_pct": round(100 * sum(1 for h in delays if h <= 24) / len(delays)) if delays else None,
        "avg_pay_hours": round(avg, 1) if avg is not None else None,
        "faster_than_pct": faster,
        "reputation": reputation(avg),
    }


def title_for(username: str, stats: dict) -> str:
    if stats["advanced_30d"] >= 3 or stats["advanced"] >= 5:
        return "Đại gia Lý Thường Kiệt"
    if stats["reputation"]["code"] == "fast":
        return "Thần tốc chuyển khoản"
    if stats["advanced"] >= 1:
        return "Hay ứng trước"
    return "Thành viên mới"


class ProfileBody(BaseModel):
    display: str | None = None
    phone: str | None = None


class SettingsBody(BaseModel):
    fee_by_share: bool | None = None
    round: bool | None = None
    auto_remind: bool | None = None
    recap: bool | None = None
    tone: str | None = None


def _profile_view(username: str) -> dict:
    p = accounts.get_profile(username)
    if not p:
        raise HTTPException(404, "Không tìm thấy người dùng")
    st = stats_for(username)
    return {**p, "phone_masked": accounts.mask_phone(p["phone"]), "stats": st, "title": title_for(username, st)}


@router.get("/me/profile")
def my_profile(user: dict = Depends(current_user)):
    return _profile_view(user["username"])


@router.get("/me/qr.png")
def my_qr(request: Request, user: dict = Depends(current_user)):
    """Mã QR kết bạn: bạn bè quét bằng camera điện thoại để mở link kết bạn."""
    link = f"{str(request.base_url).rstrip('/')}/#/ket-ban/{user['username']}"
    buf = io.BytesIO()
    qrcode.make(link, box_size=8, border=2).save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.put("/me/profile")
def update_my_profile(body: ProfileBody, user: dict = Depends(current_user)):
    try:
        accounts.update_profile(user["username"], body.display, body.phone)
    except accounts.AccountError as e:
        raise HTTPException(400, str(e)) from e
    return _profile_view(user["username"])


@router.put("/me/settings")
def update_my_settings(body: SettingsBody, user: dict = Depends(current_user)):
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    try:
        return accounts.update_settings(user["username"], changes)
    except accounts.AccountError as e:
        raise HTTPException(400, str(e)) from e


# ---------- tổng kết tháng ----------

RECAP_MIN_BILLS = 3


def group_title(total: int) -> str:
    if total >= 4_000_000:
        return "Đại gia Lý Thường Kiệt"
    if total >= 2_000_000:
        return "Hội ăn chơi có tâm"
    if total >= 500_000:
        return "Hội tiết kiệm có kế hoạch"
    return "Hội mới nhập môn"


def recap_for(me: str, month: str | None = None, group_id: str | None = None) -> dict:
    bills = [b for b in _requested() if me in (b.get("people") or {}).values()]
    months = sorted({b["created"][:7] for b in bills}, reverse=True)
    if month is None:  # tháng gần nhất có đủ chuyện để kể (từ RECAP_MIN_BILLS kèo), không có thì tháng gần nhất có kèo
        per_month = Counter(b["created"][:7] for b in bills)
        full = [m for m in months if per_month[m] >= RECAP_MIN_BILLS]
        month = full[0] if full else (months[0] if months else time.strftime("%Y-%m"))
    in_month = [b for b in bills if b["created"].startswith(month)]
    counts = Counter((b.get("group") or {}).get("id", "") for b in in_month)
    named = {(b.get("group") or {}).get("id", ""): (b.get("group") or {}).get("name", "") for b in in_month}
    if group_id is None:
        with_group = [(g, n) for g, n in counts.most_common() if g]
        group_id = with_group[0][0] if with_group else ""
    sel = [b for b in in_month if (b.get("group") or {}).get("id", "") == group_id] if group_id else in_month
    total = sum((b.get("result") or {}).get("total") or 0 for b in sel)

    usernames = {u for b in sel for u in (b.get("people") or {}).values() if u}
    shown = accounts.displays(sorted(usernames))
    hidden = {u for u in usernames if not accounts.get_settings(u).get("recap", True)}
    awards = []

    owners = Counter(b["owner"] for b in sel if b.get("owner") and b["owner"] not in hidden)
    if owners:
        who, n = owners.most_common(1)[0]
        awards.append({"key": "phu_ba", "title": "PHÚ BÀ", "who": shown.get(who, who), "username": who,
                       "why": f"Ứng tiền trước {n}/{len(sel)} kèo"})

    late = {u: h for u, h in _avg_hours_by_user(sel).items() if u not in hidden}
    if late:
        who = max(late, key=late.get)
        days = late[who] / 24
        why = f"Trung bình {days:.1f} ngày".replace(".", ",") if days >= 1 else f"Trung bình {late[who]:.0f} giờ"
        awards.append({"key": "tra_muon", "title": "TRẢ MUỘN NHẤT", "who": shown.get(who, who), "username": who, "why": why})

    dishes: Counter = Counter()
    label: dict[str, str] = {}
    for b in sel:
        seen = set()
        for it in (b.get("receipt") or {}).get("items", []):
            k = norm(re.sub(r"\(.*?\)", "", it.get("name", "")))  # "Lẩu Thái (lớn)" tính chung với "Lẩu Thái"
            if k and k not in seen:
                seen.add(k)
                dishes[k] += 1
                label.setdefault(k, re.sub(r"\s*\(.*?\)", "", it["name"]).strip())
    if dishes:
        k, n = dishes.most_common(1)[0]
        awards.append({"key": "mon_ruot", "title": "MÓN RUỘT", "who": label[k], "why": f"Gọi {n} lần trong tháng"})

    return {
        "month": month,
        "months": months,
        "group": {"id": group_id, "name": named.get(group_id, "") if group_id else "Tất cả các kèo"},
        "groups": [{"id": g, "name": named.get(g, ""), "bills": n} for g, n in counts.most_common() if g],
        "bills": len(sel),
        "total": total,
        "teas": round(total / TEA_PRICE) if total else 0,
        "title": group_title(total),
        "awards": awards,
    }


@router.get("/recap")
def recap(month: str | None = None, group_id: str | None = None, user: dict = Depends(current_user)):
    """Tổng kết tháng (story 9:16). Mặc định: tháng gần nhất có từ 3 kèo (chưa có thì tháng gần nhất có kèo), nhóm đi nhiều nhất."""
    if month is not None and not (len(month) == 7 and month[4] == "-" and month.replace("-", "").isdigit()):
        raise HTTPException(400, "month có dạng YYYY-MM")
    return recap_for(user["username"], month, group_id)
