"""Đối soát: khớp giao dịch tiền vào với từng khoản cần thu, rồi kiểm tổng của cả bill.

Giao dịch khớp khoản nào là nhờ mã nội dung 6 ký tự (request["code"]). QR đã có sẵn số tiền nên chỉ tính khi ĐÚNG số tiền:
  đúng mã + đúng số tiền + khoản chưa nhận -> received
  mọi trường hợp khác (không có mã, sai số tiền, khoản đã nhận rồi) -> hàng chờ để người nhận tự xử lý
  cùng một giao dịch gửi hai lần -> bỏ qua lần sau (theo mã giao dịch của ngân hàng).
Số tiền nhận được = tiền khớp từ ngân hàng (paid_amount) + phần người nhận tự xác nhận (manual_amount)."""
import hmac
import json
import os
import re
import threading
import time
from contextlib import closing

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel

from . import notifications, store
from .accounts_api import current_user
from .vietqr import strip_accents

router = APIRouter(prefix="/api")
_lock = threading.RLock()  # xử lý từng giao dịch một, tránh cộng trùng khi webhook đến cùng lúc


# ---------- trạng thái từng khoản và tổng bill ----------

def received_total(req: dict) -> int:
    return req.get("paid_amount", 0) + req.get("manual_amount", 0)


def _refresh(req: dict) -> None:
    if received_total(req) >= req["amount"]:
        req["status"] = "received"
        req.setdefault("paid_at", time.strftime("%Y-%m-%d %H:%M:%S"))  # để xếp hạng "ai trả nhanh nhất"
    elif req["status"] != "claimed_paid":
        req["status"] = "pending"


def summary(bill: dict) -> dict:
    """Tổng cần thu và tổng đã nhận của bill. Bill chỉ 'hoàn tất' khi mọi khoản đủ và hai tổng bằng nhau."""
    reqs = bill.get("requests", [])
    expected = sum(r["amount"] for r in reqs)
    got = sum(received_total(r) for r in reqs)
    by_hand = sum(r.get("manual_amount", 0) for r in reqs)
    res = bill.get("result") or {}
    payer_share = (res.get("per_person") or {}).get(bill.get("payer", ""), 0)
    return {
        "expected": expected,
        "received": got,
        "by_bank": got - by_hand,
        "by_hand": by_hand,
        "outstanding": [
            {"member": r["member"], "missing": r["amount"] - received_total(r)}
            for r in reqs if received_total(r) < r["amount"]
        ],
        "settled": bool(reqs) and got == expected and all(r["status"] == "received" for r in reqs),
        # phần cần thu + phần người trả quán tự chịu phải bằng tổng hóa đơn
        "consistent": expected + payer_share == res.get("total") if res else None,
    }


def new_request_fields() -> dict:
    """sent_at: lúc gửi yêu cầu. opened_at: lần đầu người trả mở khoản này. agreed_at: bấm "đồng ý phần này".
    paid_at: lúc đủ tiền (đặt trong _refresh). reminders: các lần nhắc đã gửi."""
    return {
        "paid_amount": 0, "manual_amount": 0, "txs": [],
        "sent_at": time.strftime("%Y-%m-%d %H:%M:%S"), "opened_at": None, "agreed_at": None, "reminders": [],
    }


# ---------- giao dịch từ ngân hàng ----------

def _int(v) -> int:
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return 0


def normalize(payload: dict) -> list[dict]:
    """Đưa dữ liệu webhook về dạng chung. Hỗ trợ dạng giống SePay (một giao dịch) và giống Casso ({data: [...]}),
    viết theo hiểu biết về tài liệu hai dịch vụ, CHƯA thử với webhook thật."""
    items = payload["data"] if isinstance(payload.get("data"), list) else [payload]
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        amount = _int(it.get("transferAmount", it.get("amount")))
        out.append(
            {
                "id": str(it.get("id") or it.get("tid") or it.get("referenceCode") or "").strip(),
                "amount": amount,
                "incoming": str(it.get("transferType", "in")).lower() != "out" and amount > 0,
                "content": str(it.get("content") or it.get("description") or ""),
                "account_no": str(it.get("accountNumber") or it.get("account_no") or it.get("subAccId") or ""),
                "at": str(it.get("transactionDate") or it.get("when") or it.get("time") or time.strftime("%Y-%m-%d %H:%M:%S")),
            }
        )
    return out


def _find_request(content: str) -> tuple[dict, dict] | None:
    text = re.sub(r"[^A-Z0-9]", "", strip_accents(content).upper())
    for bill in store.all_bills():
        for req in bill.get("requests", []):
            if req.get("code") and req["code"] in text:
                return bill, req
    return None


def _owner_of_account(account_no: str) -> str | None:
    if not account_no:
        return None
    with closing(store._conn()) as c:
        row = c.execute("SELECT owner FROM payees WHERE account_no=?", (account_no,)).fetchone()
    if row:
        return row[0]
    for b in store.all_bills():
        if b.get("payee", {}).get("account_no") == account_no:
            return b.get("owner")
    return None


def _insert(tx: dict, state: str, bill_id=None, member=None, owner=None) -> None:
    with closing(store._conn()) as c:
        c.execute(
            "INSERT INTO bank_txs VALUES (?,?,?,?,?,?,?,?,?)",
            (tx["id"], tx["amount"], tx["content"], tx["account_no"], tx["at"], state, bill_id, member, owner),
        )
        c.commit()


def _credit(bill: dict, req: dict, tx: dict) -> None:
    req["paid_amount"] = req.get("paid_amount", 0) + tx["amount"]
    req.setdefault("txs", []).append({"id": tx["id"], "amount": tx["amount"], "at": tx["at"]})
    was = req["status"]
    _refresh(req)
    store.save(bill)
    if was != "received" and req["status"] == "received" and bill.get("owner"):
        notifications.notify(
            bill["owner"], "received", f"{req['member']} đã trả {notifications.money(req['amount'])}",
            f"Tiền về khớp mã {req['code']} cho kèo {bill.get('title') or ''}".strip(),
            {"bill_id": bill["id"], "member": req["member"]},
        )


def apply(tx: dict) -> dict:
    """Xử lý một giao dịch. Trả {state: matched|unmatched|ignored|duplicate, ...}."""
    if not tx["id"]:
        raise ValueError("Giao dịch thiếu mã")
    with _lock:
        with closing(store._conn()) as c:
            old = c.execute("SELECT state, bill_id, member FROM bank_txs WHERE tx_id=?", (tx["id"],)).fetchone()
        if old:
            return {"state": "duplicate", "was": old[0], "bill_id": old[1], "member": old[2]}
        if not tx["incoming"]:
            _insert(tx, "ignored")
            return {"state": "ignored"}
        found = _find_request(tx["content"])
        if not found or tx["amount"] != found[1]["amount"] or received_total(found[1]) > 0:
            # không có mã, sai số tiền, hoặc khoản này đã nhận rồi: không tự tính, để người nhận xem
            owner = found[0].get("owner") if found else _owner_of_account(tx["account_no"])
            _insert(tx, "unmatched", owner=owner)
            return {"state": "unmatched"}
        bill, req = found
        _insert(tx, "matched", bill["id"], req["member"], bill.get("owner"))  # ghi trước: khóa chính chặn cộng trùng
        try:
            _credit(bill, req, tx)
        except Exception:
            with closing(store._conn()) as c:
                c.execute("DELETE FROM bank_txs WHERE tx_id=?", (tx["id"],))
                c.commit()
            raise
        return {"state": "matched", "bill_id": bill["id"], "member": req["member"], "status": req["status"]}


def assign(owner: str, tx_id: str, bill_id: str, member: str) -> dict:
    """Người nhận gán tay một giao dịch chưa khớp vào khoản của người đang thiếu."""
    with _lock:
        with closing(store._conn()) as c:
            row = c.execute(
                "SELECT amount, content, account_no, at, state, owner FROM bank_txs WHERE tx_id=?", (tx_id,)
            ).fetchone()
        if not row or row[4] != "unmatched" or row[5] != owner:
            raise HTTPException(404, "Không có giao dịch chưa khớp này")
        bill = store.load(bill_id)
        if not bill or bill.get("owner") != owner:
            raise HTTPException(404, "Không tìm thấy bill")
        req = next((r for r in bill.get("requests", []) if r["member"] == member), None)
        if not req:
            raise HTTPException(404, "Không có người này trong bill")
        if received_total(req) > 0:
            raise HTTPException(409, "Khoản này đã nhận rồi")
        if row[0] != req["amount"]:
            raise HTTPException(400, f"Số tiền giao dịch ({row[0]:,}đ) khác số cần thu ({req['amount']:,}đ). Hãy dùng \"Đã nhận (xác nhận tay)\" cho khoản này")
        _credit(bill, req, {"id": tx_id, "amount": row[0], "at": row[3]})
        with closing(store._conn()) as c:
            c.execute("UPDATE bank_txs SET state='matched', bill_id=?, member=? WHERE tx_id=?", (bill_id, member, tx_id))
            c.commit()
        return {"status": req["status"]}


def unmatched_for(owner: str) -> dict:
    with closing(store._conn()) as c:
        rows = c.execute(
            "SELECT tx_id, amount, content, at FROM bank_txs WHERE state='unmatched' AND owner=? ORDER BY at DESC", (owner,)
        ).fetchall()
    targets = [
        {"bill_id": b["id"], "member": r["member"], "amount": r["amount"], "missing": r["amount"] - received_total(r)}
        for b in store.all_bills() if b.get("owner") == owner
        for r in b.get("requests", []) if received_total(r) < r["amount"]
    ]
    txs = []
    for r in rows:
        t = dict(zip(("id", "amount", "content", "at"), r, strict=True))
        found = _find_request(t["content"])
        t["hint"] = (
            f"Có mã của {found[1]['member']} nhưng " + ("khoản này đã nhận rồi" if received_total(found[1]) > 0
                                                       else f"số tiền khác (cần {found[1]['amount']:,}đ)")
            if found else "Không thấy mã nào trong nội dung"
        )
        txs.append(t)
    return {"transactions": txs, "targets": targets}


def dismiss(owner: str, tx_id: str) -> None:
    """Bỏ qua một giao dịch chưa khớp (không liên quan tới bill nào)."""
    with _lock, closing(store._conn()) as c:
        n = c.execute("UPDATE bank_txs SET state='ignored' WHERE tx_id=? AND state='unmatched' AND owner=?", (tx_id, owner)).rowcount
        c.commit()
    if not n:
        raise HTTPException(404, "Không có giao dịch chưa khớp này")


def confirm_by_hand(req: dict) -> None:
    """Người nhận tự xác nhận đã nhận đủ (ví dụ tài khoản không có webhook)."""
    req["manual_amount"] = req.get("manual_amount", 0) + max(0, req["amount"] - received_total(req))
    _refresh(req)


# ---------- API ----------

def _authorized(authorization: str | None, secure_token: str | None) -> bool:
    secret = os.getenv("WEBHOOK_SECRET", "")
    if not secret:
        return False
    given = [secure_token or ""]
    if authorization:
        given.append(authorization.split(" ", 1)[-1].strip())  # "Apikey xxx" hoặc "Bearer xxx"
    return any(hmac.compare_digest(g, secret) for g in given if g)


@router.post("/webhook/bank")
async def bank_webhook(request: Request, authorization: str | None = Header(None), secure_token: str | None = Header(None)):
    """Nhận thông báo giao dịch từ dịch vụ như SePay hoặc Casso. Cần đặt WEBHOOK_SECRET."""
    if not os.getenv("WEBHOOK_SECRET"):
        raise HTTPException(503, "Chưa cấu hình WEBHOOK_SECRET")
    if not _authorized(authorization, secure_token):
        raise HTTPException(401, "Sai khóa xác thực")
    try:
        txs = normalize(await request.json())
    except (ValueError, json.JSONDecodeError) as e:
        raise HTTPException(400, "Dữ liệu không đúng định dạng JSON") from e
    results = []
    for tx in txs:
        try:
            results.append(apply(tx))
        except ValueError as e:
            results.append({"state": "rejected", "reason": str(e)})
    return {"success": True, "results": results}


class AssignBody(BaseModel):
    bill_id: str
    member: str


@router.get("/transactions/unmatched")
def unmatched(user: dict = Depends(current_user)):
    return unmatched_for(user["username"])


@router.post("/transactions/{tx_id}/dismiss")
def dismiss_tx(tx_id: str, user: dict = Depends(current_user)):
    dismiss(user["username"], tx_id)
    return {"ok": True}


@router.post("/transactions/{tx_id}/assign")
def assign_tx(tx_id: str, body: AssignBody, user: dict = Depends(current_user)):
    return assign(user["username"], tx_id, body.bill_id, body.member)
