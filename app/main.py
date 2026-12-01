"""API web cho hướng A: AI chia bill, mỗi người nhận một yêu cầu kèm mã VietQR và tự chuyển tiền."""
import io
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
import qrcode
from pydantic import BaseModel

from src import pipeline
from src.calc import norm
from src.schemas import Receipt

from . import accounts, accounts_api, banks, payees, qrparse, reconcile, store, vietqr
from .accounts_api import current_user

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    if os.getenv("SEED_DEMO") == "1":  # tạo tài khoản demo khi khởi động
        from .seed import seed

        seed()
    yield


app = FastAPI(title="Trợ lý chia bill", lifespan=_lifespan)
app.include_router(accounts_api.router)
app.include_router(payees.router)
app.include_router(reconcile.router)

WEB = Path(__file__).resolve().parent.parent / "web"
UPLOADS = Path("uploads")
MAX_BYTES = 10 * 1024 * 1024
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
AUD_EXT = {".mp3", ".m4a", ".wav", ".webm", ".ogg", ".mp4"}


def _save_upload(bill_id: str, up: UploadFile, allowed: set[str], kind: str) -> str:
    ext = Path(up.filename or "").suffix.lower()
    if ext not in allowed:
        raise HTTPException(400, f"{kind}: định dạng '{ext or '?'}' không được hỗ trợ ({', '.join(sorted(allowed))})")
    data = up.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"{kind}: file quá lớn (tối đa 10MB)")
    UPLOADS.mkdir(exist_ok=True)
    path = UPLOADS / f"{bill_id}_{kind}{ext}"
    path.write_bytes(data)
    return str(path)


def _get_bill(bill_id: str, user: dict) -> dict:
    """Chỉ người tạo bill (cũng là người ứng tiền và nhận tiền) được xem và sửa bill."""
    bill = store.load(bill_id)
    if not bill:
        raise HTTPException(404, "Không tìm thấy bill")
    if bill.get("owner") != user["username"]:
        raise HTTPException(403, "Bạn không phải người tạo bill này")
    return bill


def _view(bill: dict) -> dict:
    """Bill kèm tổng cần thu và tổng đã nhận (tính lại mỗi lần, không lưu)."""
    return {**bill, "summary": reconcile.summary(bill)}


def _labels(people: list[dict]) -> dict[str, str]:
    """Tên AI dùng để gọi từng người. Trùng tên hiển thị thì thêm @tên đăng nhập để không bị lẫn."""
    count: dict[str, int] = {}
    for p in people:
        count[norm(p["display"])] = count.get(norm(p["display"]), 0) + 1
    return {
        p["username"]: p["display"] if count[norm(p["display"])] == 1 else f"{p['display']} (@{p['username']})"
        for p in people
    }


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/qr/decode")
def decode_qr(image: UploadFile = File(...)):
    """Đọc ảnh mã QR nhận tiền (VietQR) và trả về ngân hàng, số tài khoản, tên để điền sẵn vào form."""
    ext = Path(image.filename or "").suffix.lower()
    if ext not in IMG_EXT:
        raise HTTPException(400, f"Định dạng '{ext or '?'}' không được hỗ trợ ({', '.join(sorted(IMG_EXT))})")
    data = image.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File quá lớn (tối đa 10MB)")
    try:
        payload = qrparse.decode_qr_bytes(data)
        q = qrparse.parse_vietqr(payload)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {
        "payload": payload.strip(),
        "bank_id": q.bin,
        "account_no": q.account_no,
        "account_name": q.account_name,
        "has_amount": q.amount is not None,
        "amount": q.amount,
    }


def _resolve_payee(owner: str, payee_id: str, payload: str, bank_id: str, account_no: str, account_name: str) -> dict:
    """Nơi nhận tiền của bill: tài khoản đã lưu (payee_id, hoặc 'default'), hoặc một lần cho bill này
    (nội dung ảnh QR đã chụp, hoặc ngân hàng + số tài khoản nhập tay)."""
    if payee_id:
        p = payees.default_of(owner) if payee_id == "default" else payees.get(owner, payee_id)
        if not p:
            raise HTTPException(400, "Chưa có tài khoản nhận tiền mặc định" if payee_id == "default" else "Không tìm thấy tài khoản nhận tiền")
        return {"bank_id": p["bin"], "account_no": p["account_no"], "account_name": p["account_name"], "payload": p["payload"], "label": p["label"]}
    if payload:
        try:
            q = qrparse.parse_vietqr(payload)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"bank_id": q.bin, "account_no": q.account_no, "account_name": q.account_name, "payload": payload, "label": ""}
    bin_ = banks.to_bin(bank_id)
    if not bin_ or not vietqr.valid_account(account_no.strip()):
        raise HTTPException(400, "Hãy chọn tài khoản nhận tiền, hoặc nhập đúng ngân hàng (ví dụ VCB, MB) và số tài khoản")
    if bin_ == banks.MOMO_BIN:
        raise HTTPException(400, "Ví MoMo cần chụp mã QR nhận tiền, chưa hỗ trợ nhập tay")
    return {"bank_id": bin_, "account_no": account_no.strip(), "account_name": account_name.strip(), "payload": "", "label": ""}


@app.post("/api/bills")
def create_bill(
    user: dict = Depends(current_user),
    image: UploadFile = File(...),
    group_id: str = Form(...),
    participants: str = Form(""),
    payee_id: str = Form(""),
    payload: str = Form(""),
    bank_id: str = Form(""),
    account_no: str = Form(""),
    account_name: str = Form(""),
    text: str = Form(""),
    audio: UploadFile | None = File(None),
):
    """Tạo bill trong một nhóm. Người tạo là người đã trả quán và là người nhận tiền.
    `participants`: tên đăng nhập những người tham gia bill này, cách nhau bởi dấu phẩy (trống = cả nhóm)."""
    try:
        group = accounts.get_group(user["username"], group_id)
    except accounts.AccountError as e:
        raise HTTPException(404, str(e)) from e
    in_group = {m["username"]: m for m in group["members"]}
    wanted = list(dict.fromkeys(p.strip().lower() for p in participants.split(",") if p.strip()))
    if not wanted:
        wanted = list(in_group)
    outside = [u for u in wanted if u not in in_group]
    if outside:
        raise HTTPException(400, f"Những người này không thuộc nhóm: {', '.join(outside)}")
    if user["username"] not in wanted:
        raise HTTPException(400, "Bạn là người trả quán nên phải nằm trong danh sách tham gia bill")
    if len(wanted) < 2:
        raise HTTPException(400, "Cần ít nhất 2 người tham gia bill")
    people = [in_group[u] for u in wanted]
    label_of = _labels(people)  # username -> tên AI dùng
    names = [label_of[u] for u in wanted]
    payee = _resolve_payee(user["username"], payee_id.strip(), payload.strip(), bank_id, account_no, account_name)

    bill_id = store.new_id()
    image_path = _save_upload(bill_id, image, IMG_EXT, "image")
    audio_path = _save_upload(bill_id, audio, AUD_EXT, "audio") if audio and audio.filename else None

    try:
        receipt, utterance = pipeline.read_inputs(image_path, names, text=text.strip() or None, audio=audio_path)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Không đọc được hóa đơn hoặc giọng nói: {e}") from e

    bill = {
        "id": bill_id,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": "draft",
        "owner": user["username"],
        "group": {"id": group["id"], "name": group["name"]},
        "members": names,
        "people": {label_of[u]: u for u in wanted},  # tên AI dùng -> tên đăng nhập
        "payer": label_of[user["username"]],
        "payee": payee,
        "receipt": receipt.model_dump(),
        "utterance": utterance,
        "plan": None,
        "result": None,
        "questions": [],
        "requests": [],
    }
    store.save(bill)
    return bill


class SplitBody(BaseModel):
    utterance: str | None = None
    receipt: Receipt | None = None


@app.post("/api/bills/{bill_id}/split")
def split(bill_id: str, body: SplitBody, user: dict = Depends(current_user)):
    """Hiểu câu chia và tính tiền. Có thể gửi lại câu đã sửa hoặc hóa đơn đã sửa tay."""
    bill = _get_bill(bill_id, user)
    if bill["status"] == "requested":
        raise HTTPException(409, "Bill đã gửi yêu cầu, không sửa được nữa")
    if body.receipt:
        bill["receipt"] = body.receipt.model_dump()
    if body.utterance and body.utterance.strip():
        bill["utterance"] = body.utterance.strip()
    try:
        out = pipeline.split_bill(Receipt(**bill["receipt"]), bill["utterance"], bill["members"])
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Không hiểu được câu chia: {e}") from e
    bill["plan"] = out["plan"].model_dump()
    bill["result"] = out["result"].model_dump()
    bill["questions"] = out["questions"]
    bill["status"] = "needs_clarification" if out["questions"] else "ready"
    store.save(bill)
    return bill


def _child_payload(payee: dict, amount: int, code: str) -> str:
    """Nội dung mã QR riêng cho một khoản: cùng tài khoản nhận, có số tiền và nội dung chuyển khoản."""
    if payee.get("payload"):
        return qrparse.with_amount(payee["payload"], amount, code)  # giữ nguyên các trường gốc của QR người nhận
    name = vietqr.strip_accents(payee.get("account_name", "")).upper()[:25]
    return qrparse.build_payload(payee["bank_id"], payee["account_no"], amount, code, name)


@app.post("/api/bills/{bill_id}/request")
def send_requests(bill_id: str, user: dict = Depends(current_user)):
    """Tạo yêu cầu thanh toán cho từng người (trừ người ứng tiền), mỗi người một link và một mã VietQR."""
    bill = _get_bill(bill_id, user)
    if bill["status"] == "requested":
        return bill
    if bill["status"] != "ready":
        raise HTTPException(409, "Cần tính tiền xong và trả lời hết câu hỏi của AI trước khi gửi yêu cầu")
    payee = bill["payee"]
    requests = []
    codes: set[str] = set()
    for member, amount in bill["result"]["per_person"].items():
        if norm(member) == norm(bill["payer"]) or amount <= 0:
            continue
        code = store.new_code(codes)
        codes.add(code)
        token = store.new_token()
        requests.append(
            {
                "member": member,
                "username": bill["people"][member],
                "amount": amount,
                "token": token,
                "code": code,  # nội dung chuyển khoản, dùng để đối soát
                "payload": _child_payload(payee, amount, code),
                "qr_url": f"/api/pay/{token}/qr.png",
                "status": "pending",  # pending -> claimed_paid (người trả bấm, CHƯA xác minh) -> received (đối soát khớp mã và đúng số tiền, hoặc người nhận xác nhận tay)
                **reconcile.new_request_fields(),
            }
        )
    bill["requests"] = requests
    bill["status"] = "requested"
    store.save(bill)
    return bill


@app.get("/api/bills/{bill_id}")
def get_bill(bill_id: str, user: dict = Depends(current_user)):
    return _view(_get_bill(bill_id, user))


@app.get("/api/groups/{group_id}/bills")
def group_bills(group_id: str, user: dict = Depends(current_user)):
    """Lịch sử bill của nhóm mà mình có tham gia (mới nhất trước). Không lộ link thanh toán của người khác."""
    try:
        accounts.get_group(user["username"], group_id)
    except accounts.AccountError as e:
        raise HTTPException(404, str(e)) from e
    out = []
    for b in store.all_bills():
        if b.get("group", {}).get("id") != group_id or user["username"] not in b.get("people", {}).values():
            continue
        if b["status"] != "requested" and b.get("owner") != user["username"]:
            continue  # bill chưa gửi yêu cầu thì chỉ người tạo thấy
        mine = next((r for r in b["requests"] if r["username"] == user["username"]), None)
        out.append(
            {
                "id": b["id"],
                "created": b["created"],
                "status": b["status"],
                "total": (b["result"] or {}).get("total"),
                "payer": b["payer"],
                "mine": {"amount": mine["amount"], "status": mine["status"], "token": mine["token"]} if mine else None,
            }
        )
    return sorted(out, key=lambda x: x["created"], reverse=True)


@app.get("/api/my/requests")
def my_requests(user: dict = Depends(current_user)):
    """Hộp thư: các khoản mình phải chuyển, mới nhất trước."""
    out = []
    for b in store.all_bills():
        for r in b.get("requests", []):
            if r.get("username") == user["username"]:
                out.append(
                    {
                        "bill_id": b["id"],
                        "created": b["created"],
                        "group": b["group"]["name"],
                        "payer": b["payer"],
                        "amount": r["amount"],
                        "status": r["status"],
                        "token": r["token"],
                    }
                )
    return sorted(out, key=lambda x: x["created"], reverse=True)


class ReceivedBody(BaseModel):
    member: str


@app.post("/api/bills/{bill_id}/received")
def mark_received(bill_id: str, body: ReceivedBody, user: dict = Depends(current_user)):
    """Người nhận tự xác nhận đã nhận đủ khoản của một người (cho tài khoản chưa có đối soát tự động)."""
    return _view(_edit_request(bill_id, user, body.member, reconcile.confirm_by_hand))


def _edit_request(bill_id: str, user: dict, member: str, fn) -> dict:
    with reconcile._lock:  # tránh ghi đè lẫn nhau với webhook
        bill = _get_bill(bill_id, user)
        for req in bill["requests"]:
            if norm(req["member"]) == norm(member):
                fn(req)
                store.save(bill)
                return bill
    raise HTTPException(404, "Không có người này trong bill")


@app.get("/api/pay/{token}")
def pay_info(token: str):
    found = store.find_by_token(token)
    if not found:
        raise HTTPException(404, "Link không hợp lệ")
    bill, req = found
    p = bill["payee"]
    return {
        "bill_id": bill["id"],
        "member": req["member"],
        "amount": req["amount"],
        "status": req["status"],
        "received": reconcile.received_total(req),
        "demo": os.getenv("DEMO_MODE") == "1",
        "qr_url": req["qr_url"],
        "code": req["code"],
        "payer": bill["payer"],
        "payee": {
            "bank_name": banks.bank_name(p["bank_id"]),
            "account_no": p["account_no"],
            "account_name": p["account_name"],
            "label": p.get("label", ""),
        },
        "total": bill["result"]["total"],
        "items": bill["receipt"]["items"],
    }


@app.get("/api/pay/{token}/qr.png")
def pay_qr(token: str):
    """Ảnh mã QR riêng của khoản này, tạo ngay trong app (không gọi dịch vụ ngoài)."""
    found = store.find_by_token(token)
    if not found:
        raise HTTPException(404, "Link không hợp lệ")
    buf = io.BytesIO()
    qrcode.make(found[1]["payload"], box_size=8, border=3).save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/pay/{token}/paid")
def pay_claim(token: str):
    found = store.find_by_token(token)
    if not found:
        raise HTTPException(404, "Link không hợp lệ")
    with reconcile._lock:
        bill, req = store.find_by_token(token)  # đọc lại trong khóa để không đè kết quả của webhook
        if req["status"] == "pending":
            req["status"] = "claimed_paid"  # chỉ là lời người trả nói, chưa xác minh
            store.save(bill)
    return {"status": req["status"]}


@app.post("/api/pay/{token}/simulate")
def pay_simulate(token: str):
    """CHẾ ĐỘ DEMO (DEMO_MODE=1): mô phỏng một giao dịch ngân hàng đúng số tiền và đúng mã, đi qua đúng đường đối soát.
    Giám khảo không chuyển tiền thật được nên dùng cái này để xem luồng."""
    if os.getenv("DEMO_MODE") != "1":
        raise HTTPException(404, "Không có chức năng này")
    found = store.find_by_token(token)
    if not found:
        raise HTTPException(404, "Link không hợp lệ")
    req = found[1]
    missing = req["amount"] - reconcile.received_total(req)
    if missing <= 0:
        raise HTTPException(409, "Khoản này đã đủ tiền")
    tx = {"id": "demo-" + store.new_id(), "amount": missing, "incoming": True, "content": req["code"],
          "account_no": "", "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    return reconcile.apply(tx)


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/account")
def account_page():
    return FileResponse(WEB / "account.html")


@app.get("/pay/{token}")
def pay_page(token: str):
    return FileResponse(WEB / "pay.html")
