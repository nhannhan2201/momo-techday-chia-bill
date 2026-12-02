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

from src import llm, pipeline
from src.calc import compute_split, norm
from src.schemas import Assignment, Receipt, SplitPlan

from . import accounts, accounts_api, banks, home, limits, notifications, payees, profiles, qrparse, reconcile, store, vietqr
from .accounts_api import current_user

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    if os.getenv("SEED_DEMO") == "1":  # tạo tài khoản demo khi khởi động
        from .seed import seed, seed_story

        seed()
        seed_story()  # dữ liệu kèo mẫu khớp đặc tả (kèo Lẩu Thái...) cho tài khoản nam
    from .jobs import start_background

    start_background()  # tự nhắc người chưa trả sau 24 giờ
    yield


app = FastAPI(title="Trợ lý chia bill", lifespan=_lifespan)


@app.middleware("http")
async def _always_fresh_app(request, call_next):
    """Trang và file giao diện: trình duyệt hỏi lại máy chủ mỗi lần mở (không đổi thì chỉ nhận 304),
    để deploy xong là điện thoại của giám khảo chạy bản mới ngay, không kẹt bản cũ trong bộ nhớ đệm."""
    resp = await call_next(request)
    p = request.url.path
    if p == "/" or p.startswith("/pay/") or (p.startswith("/static/app/") and p.endswith((".js", ".css", ".html", ".webmanifest"))):
        resp.headers.setdefault("Cache-Control", "no-cache")
    return resp


app.include_router(accounts_api.router)
app.include_router(payees.router)
app.include_router(reconcile.router)
app.include_router(home.router)
app.include_router(notifications.router)
app.include_router(profiles.router)

WEB = Path(__file__).resolve().parent.parent / "web"
UPLOADS = Path(os.getenv("UPLOAD_DIR", "uploads"))  # deploy có ổ đĩa lưu bền thì trỏ vào đó, vd /data/uploads
MAX_BYTES = 10 * 1024 * 1024
MAX_IMAGES = 10
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
AUD_EXT = {".mp3", ".m4a", ".wav", ".webm", ".ogg", ".mp4"}


def _save_upload(bill_id: str, up: UploadFile, allowed: set[str], kind: str, n: int | None = None) -> str:
    ext = Path(up.filename or "").suffix.lower()
    if ext not in allowed:
        raise HTTPException(400, f"{kind}: định dạng '{ext or '?'}' không được hỗ trợ ({', '.join(sorted(allowed))})")
    data = up.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"{kind}: file quá lớn (tối đa 10MB)")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    path = UPLOADS / f"{bill_id}_{kind}{'' if n is None else n}{ext}"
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
    """Bill kèm tổng cần thu và tổng đã nhận (tính lại mỗi lần, không lưu), và tài khoản nhận dạng để hiển thị."""
    p = bill.get("payee")
    shown = {
        "bank_name": banks.bank_name(p["bank_id"]), "account_masked": payees.mask(p["account_no"]),
        "account_name": p.get("account_name", ""), "label": p.get("label", ""),
    } if p else None
    return {**bill, "summary": reconcile.summary(bill), "payee_view": shown}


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


def _payee_dict(p: dict) -> dict:
    return {"bank_id": p["bin"], "account_no": p["account_no"], "account_name": p["account_name"], "payload": p["payload"], "label": p["label"]}


def _default_payee(owner: str) -> dict | None:
    p = payees.default_of(owner)
    return _payee_dict(p) if p else None


def _resolve_payee(owner: str, payee_id: str, payload: str, bank_id: str, account_no: str, account_name: str) -> dict:
    """Nơi nhận tiền của bill: tài khoản đã lưu (payee_id, hoặc 'default'), hoặc một lần cho bill này
    (nội dung ảnh QR đã chụp, hoặc ngân hàng + số tài khoản nhập tay)."""
    if payee_id:
        p = payees.default_of(owner) if payee_id == "default" else payees.get(owner, payee_id)
        if not p:
            raise HTTPException(400, "Chưa có tài khoản nhận tiền mặc định" if payee_id == "default" else "Không tìm thấy tài khoản nhận tiền")
        return _payee_dict(p)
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


def read_error_message(e: Exception) -> str:
    """Câu báo lỗi cho người dùng khi đọc bill hỏng. Chi tiết kỹ thuật đã nằm trong logs/tool_calls.jsonl."""
    msg = str(e).lower()
    busy = ("503", "502", "504", "429", "overloaded", "unavailable", "timeout", "timed out", "connection", "rate limit")
    if any(k in msg for k in busy):
        return "Máy AI đọc bill đang bận. Bạn thử lại sau ít phút, hoặc chọn Nhập tay nha."
    if "transcribe" in msg:
        return "Mình chưa nghe rõ câu nói. Bạn nói lại hoặc gõ chữ nha."
    return ("Mình chưa đọc được bill này. Chụp gần, thẳng, đủ sáng và thấy rõ dòng tổng tiền rồi thử lại, "
            "hoặc chọn Nhập tay nha.")


@app.post("/api/bills")
def create_bill(
    user: dict = Depends(current_user),
    image: list[UploadFile] | None = File(None),
    group_id: str = Form(""),
    title: str = Form(""),
    bill_of: str = Form(""),
    participants: str = Form(""),
    payee_id: str = Form(""),
    payload: str = Form(""),
    bank_id: str = Form(""),
    account_no: str = Form(""),
    account_name: str = Form(""),
    text: str = Form(""),
    audio: UploadFile | None = File(None),
):
    """Tạo kèo. Người tạo là người đã trả quán và là người nhận tiền.

    Hai cách dùng:
    - Một bước (app cũ): gửi `group_id` (+ `participants`), ảnh, câu chia, tài khoản nhận.
    - Từng bước (giao diện mới): chỉ gửi ảnh (hoặc không ảnh = nhập tay). Sau đó gọi
      PUT /api/bills/{id}/receipt (sửa món), PUT /api/bills/{id}/people (chọn người),
      POST /api/bills/{id}/voice hoặc /split (cách chia), PUT /api/bills/{id}/payee (đổi tài khoản), rồi /request.
    `participants`: tên đăng nhập những người tham gia, cách nhau bởi dấu phẩy (có nhóm mà trống = cả nhóm).
    `image`: một hoặc nhiều ảnh (gửi lặp lại trường `image`). `bill_of`: số thứ tự bill (từ 0) của từng ảnh theo đúng
    thứ tự gửi, ví dụ "0,0,1" = hai ảnh đầu cùng một bill, ảnh thứ ba là bill thứ hai. Trống = tất cả cùng một bill.
    Tài khoản nhận: không gửi gì thì dùng tài khoản mặc định (nếu có)."""
    me = user["username"]
    if group_id:
        try:
            group = accounts.get_group(me, group_id)
        except accounts.AccountError as e:
            raise HTTPException(404, str(e)) from e
        in_group = {m["username"]: m for m in group["members"]}
        wanted = list(dict.fromkeys(p.strip().lower() for p in participants.split(",") if p.strip()))
        if not wanted:
            wanted = list(in_group)
        outside = [u for u in wanted if u not in in_group]
        if outside:
            raise HTTPException(400, f"Những người này không thuộc nhóm: {', '.join(outside)}")
        if me not in wanted:
            raise HTTPException(400, "Bạn là người trả quán nên phải nằm trong danh sách tham gia bill")
        if len(wanted) < 2:
            raise HTTPException(400, "Cần ít nhất 2 người tham gia bill")
        people = [in_group[u] for u in wanted]
        group_info = {"id": group["id"], "name": group["name"]}
    else:
        wanted = [me] + [u for u in dict.fromkeys(p.strip().lower() for p in participants.split(",") if p.strip()) if u != me]
        for u in wanted[1:]:
            if not accounts.are_friends(me, u):
                raise HTTPException(400, f"'{u}' chưa là bạn bè của bạn")
        shown = accounts.displays(wanted)
        people = [{"username": u, "display": shown.get(u, u)} for u in wanted]
        group_info = {"id": "", "name": ""}
    label_of = _labels(people)  # username -> tên AI dùng
    names = [label_of[u] for u in wanted]
    if payee_id.strip() or payload.strip() or bank_id.strip() or account_no.strip():
        payee = _resolve_payee(me, payee_id.strip(), payload.strip(), bank_id, account_no, account_name)
    else:
        payee = _default_payee(me)
        if group_id and payee is None:  # luồng một bước: phải có nơi nhận tiền ngay
            raise HTTPException(400, "Hãy chọn tài khoản nhận tiền, hoặc nhập đúng ngân hàng (ví dụ VCB, MB) và số tài khoản")

    images = [up for up in (image or []) if up is not None and up.filename]
    if len(images) > MAX_IMAGES:
        raise HTTPException(400, f"Tối đa {MAX_IMAGES} ảnh mỗi kèo")
    if not limits.bill_allowed(me):
        raise HTTPException(429, "Hôm nay bạn tạo nhiều kèo quá rồi, mai thử lại nhé")
    bill_id = store.new_id()
    audio_path = _save_upload(bill_id, audio, AUD_EXT, "audio") if audio and audio.filename else None
    if images:
        try:
            groups = [int(x) for x in bill_of.split(",") if x.strip()] or [0] * len(images)
        except ValueError as e:
            raise HTTPException(400, "bill_of phải là các số thứ tự bill, ví dụ 0,0,1") from e
        if len(groups) != len(images) or min(groups) < 0:
            raise HTTPException(400, "bill_of phải có đúng một số cho mỗi ảnh")
        order = sorted(set(groups))  # số thứ tự bill thưa (0,2) vẫn được: đánh số lại từ 0
        image_paths = [_save_upload(bill_id, up, IMG_EXT, "image", n) for n, up in enumerate(images)]
        bill_images = [[p for p, g in zip(image_paths, groups) if g == b] for b in order]
        try:
            receipts, utterance = pipeline.read_all(bill_images, names, text=text.strip() or None, audio=audio_path)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, read_error_message(e)) from e
    else:  # nhập tay: một bill trống, người dùng tự thêm món
        bill_images, receipts = [[]], [Receipt(items=[])]
        utterance = text.strip() or pipeline.DEFAULT_UTTERANCE
        if audio_path and not text.strip():
            try:
                utterance = llm.transcribe(audio_path, names) or utterance
            except Exception as e:  # noqa: BLE001
                raise HTTPException(502, f"Không nghe được giọng nói: {e}") from e

    store_name = next((r.store for r in receipts if r.store), "")
    bill = {
        "id": bill_id,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": "draft",
        "owner": me,
        "title": (title.strip() or store_name or "")[:60],  # tên kèo, ví dụ "Lẩu Thái"; trống thì app hiện "Kèo dd/mm"
        "group": group_info,
        "members": names,
        "people": {label_of[u]: u for u in wanted},  # tên AI dùng -> tên đăng nhập (None = khách chưa dùng app)
        "guests": {},
        "payer": label_of[me],
        "payee": payee,
        "bills": [  # từng bill trong kèo; "receipt" bên dưới là bản đã gộp, món đánh số liên tục qua các bill
            {"name": f"Bill {i + 1}", "images": imgs, "receipt": r.model_dump()}
            for i, (imgs, r) in enumerate(zip(bill_images, receipts))
        ],
        "receipt": pipeline.merge_receipts(receipts).model_dump(),
        "utterance": utterance,
        "plan": None,
        "result": None,
        "questions": [],
        "requests": [],
    }
    store.save(bill)
    return _view(bill)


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
    return _split_and_save(bill)


def _calc_opts(owner: str) -> dict:
    """Cài đặt chia bill của người tạo kèo (tab Tôi)."""
    st = accounts.get_settings(owner)
    return {"round_to": 100 if st.get("round", True) else 1, "extras_by_share": st.get("fee_by_share", True)}


def _receipt_of(bill: dict) -> Receipt:
    """Hóa đơn gộp của kèo. Kèo nhiều bill tạo trước khi có `Item.bill` thì gộp lại từ từng bill
    (nếu món vẫn khớp) để AI biết món nào thuộc bill nào và phí của bill nào chia riêng."""
    r = Receipt(**bill["receipt"])
    parts = bill.get("bills") or []
    if len(parts) > 1 and any(it.bill is None for it in r.items):
        m = pipeline.merge_receipts([Receipt(**b["receipt"]) for b in parts], [b.get("name", "") for b in parts])
        if [(i.name, i.total) for i in m.items] == [(i.name, i.total) for i in r.items]:
            bill["receipt"] = m.model_dump()
            return m
    return r


def _split_and_save(bill: dict) -> dict:
    if len(bill["members"]) < 2:
        raise HTTPException(409, "Hãy chọn người đi kèo trước khi chia")
    try:
        out = pipeline.split_bill(
            _receipt_of(bill), bill["utterance"], bill["members"], payer=bill["payer"], **_calc_opts(bill["owner"])
        )
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Không hiểu được câu chia: {e}") from e
    bill["plan"] = out["plan"].model_dump()
    bill["result"] = out["result"].model_dump()
    bill["questions"] = out["questions"]
    bill["status"] = "needs_clarification" if out["questions"] else "ready"
    bill["edited"] = []  # AI hiểu lại từ đầu: bỏ các món người dùng đã tự sửa
    store.save(bill)
    return _view(bill)


class ShareBody(BaseModel):
    participants: list[str]  # tên (như trong `members`) của những người trả món này
    weights: dict[str, int] = {}  # số phần của từng người; không gửi = mỗi người một phần


@app.put("/api/bills/{bill_id}/items/{index}/share")
def set_item_share(bill_id: str, index: int, body: ShareBody, user: dict = Depends(current_user)):
    """Màn "Nói cách chia": người dùng tự sửa một món chia cho ai (bỏ bớt người, thêm người, ai ăn gấp đôi).
    Không gọi AI: các món khác giữ nguyên như AI đã hiểu, món này đổi theo người dùng rồi tính lại tiền."""
    bill = _get_draft(bill_id, user)
    if not bill.get("plan") or not bill.get("result"):
        raise HTTPException(409, "Hãy nói hoặc gõ cách chia trước")
    receipt = _receipt_of(bill)
    if not 0 <= index < len(receipt.items):
        raise HTTPException(404, "Kèo không có món này")
    members = bill["members"]
    who = [m for m in members if m in set(body.participants)]  # giữ thứ tự trong nhóm, bỏ tên lạ và tên trùng
    if not who:
        raise HTTPException(400, "Chọn ít nhất một người trả món này")
    weights = {m: body.weights.get(m, 1) for m in who}
    if any(not isinstance(w, int) or not 1 <= w <= 20 for w in weights.values()):
        raise HTTPException(400, "Mỗi người chịu từ 1 đến 20 phần")
    plan = SplitPlan(**bill["plan"])
    plan.assignments = [a for a in plan.assignments if a.index != index] + [
        Assignment(index=index, participants=who, weights=weights if len(set(weights.values())) > 1 else {})
    ]
    result = compute_split(receipt, plan, members, payer=bill["payer"], **_calc_opts(bill["owner"]))
    bill["plan"] = plan.model_dump()
    bill["result"] = result.model_dump()
    bill["edited"] = sorted({*(bill.get("edited") or []), index})
    store.save(bill)
    return _view(bill)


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
    # AI còn câu hỏi vẫn gửi được: món chưa rõ đã chia đều cho cả nhóm, người tạo kèo thấy cảnh báo ở bước chốt
    if bill["status"] not in ("ready", "needs_clarification") or not bill.get("result"):
        raise HTTPException(409, "Cần chia tiền xong trước khi gửi yêu cầu")
    if not (bill.get("result") or {}).get("total"):
        raise HTTPException(409, "Kèo chưa có món nào để chia")
    payee = bill.get("payee") or _default_payee(bill["owner"])
    if not payee:
        raise HTTPException(409, "Chưa có tài khoản nhận tiền. Vào tab Tôi để thêm, hoặc chọn tài khoản cho kèo này")
    bill["payee"] = payee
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
                "username": bill["people"].get(member),  # None = khách chưa dùng app, chỉ nhận link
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
    group_name = (bill.get("group") or {}).get("name")
    for r in requests:  # báo cho từng người trong app (khách chưa dùng app thì chỉ có link)
        if not r["username"]:
            continue
        notifications.notify(
            r["username"], "request", f"{bill['payer']} rủ bạn trả {notifications.money(r['amount'])}",
            f"Kèo {home.title_of(bill)}" + (f" · nhóm {group_name}" if group_name else ""),
            {"bill_id": bill["id"], "token": r["token"]},
        )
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
        reqs = b.get("requests", [])
        to_collect = sum(r["amount"] for r in reqs)
        got = sum(min(reconcile.received_total(r), r["amount"]) for r in reqs)
        out.append(
            {
                "id": b["id"],
                "title": home.title_of(b),
                "created": b["created"],
                "status": b["status"],
                "state": home._bill_status(b),
                "total": (b["result"] or {}).get("total"),
                "payer": b["payer"],
                "is_owner": b.get("owner") == user["username"],
                "people_count": len(b.get("members", [])),
                "paid_count": sum(1 for r in reqs if reconcile.received_total(r) >= r["amount"]),
                "total_count": len(reqs),
                "remaining": to_collect - got,
                "progress": round(got * 100 / to_collect) if to_collect else 0,
                "mine": {"amount": mine["amount"], "status": mine["status"], "token": mine["token"],
                         "missing": max(0, mine["amount"] - reconcile.received_total(mine))} if mine else None,
                "me_state": home.viewer_state(b, user["username"]),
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
                        "title": home.title_of(b),
                        "created": b["created"],
                        "group": b["group"]["name"],
                        "payer": b["payer"],
                        "amount": r["amount"],
                        "status": r["status"],
                        "state": home.request_state(r),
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
    """Chi tiết một khoản cho người được chia (app và trang web dùng chung). Mở lần đầu thì ghi nhận 'đã mở link'."""
    if not store.find_by_token(token):
        raise HTTPException(404, "Link không hợp lệ")
    with reconcile._lock:
        bill, req = store.find_by_token(token)  # đọc lại trong khóa
        if not req.get("opened_at"):
            req["opened_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            store.save(bill)
    p = bill["payee"]
    detail = ((bill.get("result") or {}).get("details") or {}).get(req["member"])
    return {
        "bill_id": bill["id"],
        "title": home.title_of(bill),
        "created": bill["created"],
        "group": bill["group"]["name"],
        "member": req["member"],
        "people_count": len(bill.get("members", [])),
        "amount": req["amount"],
        "status": req["status"],
        "state": home.request_state(req),
        "agreed": bool(req.get("agreed_at")),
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
        # phần của riêng người này: tiền món, phí/VAT/làm tròn, và từng dòng (món, số phần, tiền)
        "detail": detail,
        "reminders": [{"at": x["at"], "tone": x["tone"], "text": x["text"]} for x in req.get("reminders", [])],
    }


@app.get("/api/pay/{token}/board")
def pay_board(token: str):
    """Cả kèo nhìn từ phía người được chia: ai trả rồi, ai chưa, bục "Ai trả nhanh nhất?". Không có nhắc nợ.
    Ai cầm link trả tiền của kèo thì xem được, kể cả khách chưa có tài khoản."""
    found = store.find_by_token(token)
    if not found:
        raise HTTPException(404, "Link không hợp lệ")
    bill, req = found
    t = home.tracking_data(bill)
    for o in t["owing"]:  # phần nhắc nợ chỉ người tạo kèo thấy
        for k in ("username", "reminders", "can_remind"):
            o.pop(k, None)
    return {**t, "me": req["member"], "group": bill["group"]["name"]}


@app.get("/api/pay/{token}/qr.png")
def pay_qr(token: str):
    """Ảnh mã QR riêng của khoản này, tạo ngay trong app (không gọi dịch vụ ngoài)."""
    found = store.find_by_token(token)
    if not found:
        raise HTTPException(404, "Link không hợp lệ")
    buf = io.BytesIO()
    qrcode.make(found[1]["payload"], box_size=8, border=3).save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/pay/{token}/agree")
def pay_agree(token: str):
    """"Đồng ý phần này": người được chia xác nhận số tiền. Người tạo kèo thấy chip "Đã đồng ý"."""
    if not store.find_by_token(token):
        raise HTTPException(404, "Link không hợp lệ")
    with reconcile._lock:
        bill, req = store.find_by_token(token)
        first = not req.get("agreed_at")
        if first:
            req["agreed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            store.save(bill)
    if first and bill.get("owner"):
        notifications.notify(
            bill["owner"], "agreed", f"{req['member']} đã đồng ý phần {notifications.money(req['amount'])}",
            f"Kèo {home.title_of(bill)}", {"bill_id": bill["id"], "member": req["member"]},
        )
    return {"agreed": True, "state": home.request_state(req)}


@app.post("/api/pay/{token}/paid")
def pay_claim(token: str):
    if not store.find_by_token(token):
        raise HTTPException(404, "Link không hợp lệ")
    claimed = False
    with reconcile._lock:
        bill, req = store.find_by_token(token)  # đọc lại trong khóa để không đè kết quả của webhook
        if req["status"] == "pending":
            req["status"] = "claimed_paid"  # chỉ là lời người trả nói, chưa xác minh
            req.setdefault("agreed_at", time.strftime("%Y-%m-%d %H:%M:%S"))  # bấm chuyển cũng tính là đã đồng ý
            store.save(bill)
            claimed = True
    if claimed and bill.get("owner"):
        notifications.notify(
            bill["owner"], "claimed_paid", f"{req['member']} báo đã chuyển {notifications.money(req['amount'])}",
            f"Kèo {home.title_of(bill)} · chờ tiền về hoặc bạn xác nhận", {"bill_id": bill["id"], "member": req["member"]},
        )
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


# ---------- tạo kèo từng bước (giao diện mới) ----------

def _get_draft(bill_id: str, user: dict) -> dict:
    bill = _get_bill(bill_id, user)
    if bill["status"] == "requested":
        raise HTTPException(409, "Kèo đã gửi link cho mọi người, không sửa được nữa")
    return bill


def _reset_split(bill: dict) -> None:
    bill.update(plan=None, result=None, questions=[], status="draft", edited=[])


class ReceiptBody(BaseModel):
    """Toàn bộ các bill của kèo sau khi người dùng sửa (thứ tự giữ nguyên như lúc chụp)."""
    bills: list[Receipt]
    names: list[str] | None = None


@app.put("/api/bills/{bill_id}/receipt")
def update_receipt(bill_id: str, body: ReceiptBody, user: dict = Depends(current_user)):
    """Màn "Kiểm tra món": lưu món đã sửa, xóa, thêm. Cập nhật cả từng bill lẫn hóa đơn gộp."""
    bill = _get_draft(bill_id, user)
    if not body.bills:
        raise HTTPException(400, "Cần ít nhất một bill")
    old = bill.get("bills") or []
    new_bills = []
    for i, r in enumerate(body.bills):
        name = (body.names[i] if body.names and i < len(body.names) else "") or (old[i]["name"] if i < len(old) else f"Bill {i + 1}")
        new_bills.append({"name": name.strip()[:40], "images": old[i]["images"] if i < len(old) else [], "receipt": r.model_dump()})
    bill["bills"] = new_bills
    bill["receipt"] = pipeline.merge_receipts(list(body.bills), [b["name"] for b in new_bills]).model_dump()
    _reset_split(bill)
    store.save(bill)
    return _view(bill)


class Guest(BaseModel):
    name: str
    phone: str = ""


class PeopleBody(BaseModel):
    group_id: str | None = None
    usernames: list[str] = []  # bạn bè hoặc thành viên nhóm (không cần ghi mình, luôn có mặt)
    guests: list[Guest] = []  # người chưa dùng app: chỉ nhận link trả tiền


@app.put("/api/bills/{bill_id}/people")
def set_people(bill_id: str, body: PeopleBody, user: dict = Depends(current_user)):
    """Màn "Ai đi kèo này?": chọn cả nhóm hoặc từng bạn, thêm người chưa dùng app."""
    bill = _get_draft(bill_id, user)
    me = user["username"]
    group = None
    if body.group_id:
        try:
            group = accounts.get_group(me, body.group_id)
        except accounts.AccountError as e:
            raise HTTPException(404, str(e)) from e
    in_group = {m["username"] for m in group["members"]} if group else set()
    wanted = [me] + [u for u in dict.fromkeys(x.strip().lower() for x in body.usernames if x.strip()) if u != me]
    for u in wanted[1:]:
        if u not in in_group and not accounts.are_friends(me, u):
            raise HTTPException(400, f"'{u}' chưa là bạn bè của bạn")
    shown = accounts.displays(wanted)
    missing = [u for u in wanted if u not in shown]
    if missing:
        raise HTTPException(400, f"Không tìm thấy người dùng: {', '.join(missing)}")
    label_of = _labels([{"username": u, "display": shown[u]} for u in wanted])
    names = [label_of[u] for u in wanted]
    taken = {norm(n) for n in names}
    guests: dict[str, dict] = {}
    for g in body.guests:
        name = g.name.strip()
        if not 1 <= len(name) <= 30:
            raise HTTPException(400, "Tên người chưa dùng app dài 1-30 ký tự")
        try:
            phone = accounts.normalize_phone(g.phone)
        except accounts.AccountError as e:
            raise HTTPException(400, str(e)) from e
        label = name if norm(name) not in taken else f"{name} (khách)"
        n = 2
        while norm(label) in taken:
            label, n = f"{name} (khách {n})", n + 1
        taken.add(norm(label))
        guests[label] = {"phone": phone}
    if len(names) + len(guests) < 2:
        raise HTTPException(400, "Cần ít nhất 2 người đi kèo")
    bill["members"] = names + list(guests)
    bill["people"] = {**{label_of[u]: u for u in wanted}, **{g: None for g in guests}}
    bill["guests"] = guests
    bill["payer"] = label_of[me]
    bill["group"] = {"id": group["id"], "name": group["name"]} if group else {"id": "", "name": ""}
    _reset_split(bill)
    store.save(bill)
    return _view(bill)


class PayeeBody(BaseModel):
    payee_id: str = ""  # id tài khoản đã lưu, hoặc "default"
    payload: str = ""  # nội dung mã QR nhận tiền vừa chụp
    bank_id: str = ""
    account_no: str = ""
    account_name: str = ""


@app.put("/api/bills/{bill_id}/payee")
def set_payee(bill_id: str, body: PayeeBody, user: dict = Depends(current_user)):
    """Nút "Đổi" ở màn "Chốt số tiền": đổi tài khoản nhận tiền của kèo này."""
    bill = _get_draft(bill_id, user)
    bill["payee"] = _resolve_payee(
        user["username"], body.payee_id.strip(), body.payload.strip(), body.bank_id, body.account_no, body.account_name
    )
    store.save(bill)
    return _view(bill)


@app.post("/api/bills/{bill_id}/voice")
def split_by_voice(bill_id: str, audio: UploadFile = File(...), user: dict = Depends(current_user)):
    """Nút "Giữ để nói": nghe đoạn ghi âm, chép thành câu chia rồi tính tiền ngay."""
    bill = _get_draft(bill_id, user)
    path = _save_upload(bill_id, audio, AUD_EXT, "audio", int(time.time() * 1000))
    try:
        items = [it["name"] for it in (bill.get("receipt") or {}).get("items", [])]
        text = (llm.transcribe(path, bill["members"], terms=items) or "").strip()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Không nghe được giọng nói: {e}") from e
    if not text:
        raise HTTPException(422, "Mình chưa nghe rõ, bạn nói lại giúp mình nhé")
    bill["utterance"] = text
    return _split_and_save(bill)


class TitleBody(BaseModel):
    title: str


@app.patch("/api/bills/{bill_id}")
def rename_bill(bill_id: str, body: TitleBody, user: dict = Depends(current_user)):
    bill = _get_bill(bill_id, user)
    bill["title"] = body.title.strip()[:60]
    store.save(bill)
    return _view(bill)


@app.delete("/api/bills/{bill_id}")
def delete_draft(bill_id: str, user: dict = Depends(current_user)):
    """Bỏ kèo đang tạo dở (chưa gửi link)."""
    _get_draft(bill_id, user)
    store.delete(bill_id)
    return {"ok": True}


@app.post("/api/bills/{bill_id}/repeat")
def repeat_bill(bill_id: str, user: dict = Depends(current_user)):
    """"Làm lại kèo này": tạo kèo mới giống kèo cũ (cùng người, cùng món, cùng cách chia), không gọi AI.
    Ai có tên trong kèo cũ cũng làm lại được; người bấm là người trả quán lần này.
    Kèo mới ở trạng thái sẵn sàng, mở thẳng màn "Chốt số tiền"."""
    me = user["username"]
    old = store.load(bill_id)
    if not old or me not in (old.get("people") or {}).values():
        raise HTTPException(404, "Không tìm thấy kèo")
    if old.get("owner") != me and old.get("status") != "requested":
        raise HTTPException(404, "Không tìm thấy kèo")
    if not old.get("plan") or not old.get("result"):
        raise HTTPException(409, "Kèo này chưa chia xong nên chưa làm lại được")
    if not limits.bill_allowed(me):
        raise HTTPException(429, "Hôm nay bạn tạo nhiều kèo quá rồi, mai thử lại nhé")
    payer = next(label for label, u in old["people"].items() if u == me)  # lần này mình là người trả quán
    receipt = Receipt(**old["receipt"])
    plan = SplitPlan(**old["plan"])
    result = compute_split(receipt, plan, old["members"], payer=payer, **_calc_opts(me))
    bill = {
        "id": store.new_id(),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": "ready",
        "owner": me,
        "title": old.get("title", ""),
        "group": old.get("group") or {"id": "", "name": ""},
        "members": list(old["members"]),
        "people": dict(old["people"]),
        "guests": dict(old.get("guests") or {}),
        "payer": payer,
        "payee": _default_payee(me) or (old.get("payee") if old.get("owner") == me else None),
        "bills": [{**b, "images": list(b.get("images", []))} for b in old.get("bills", [])],
        "receipt": receipt.model_dump(),
        "utterance": old.get("utterance", ""),
        "plan": plan.model_dump(),
        "result": result.model_dump(),
        "questions": [],
        "requests": [],
        "repeated_from": old["id"],
    }
    store.save(bill)
    return _view(bill)


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
def index():
    """Giao diện web mới (hoạt hình, chạy trên điện thoại). Bản form cũ vẫn ở /cu."""
    return FileResponse(WEB / "app" / "index.html")


@app.get("/cu")
def classic_index():
    return FileResponse(WEB / "index.html")


@app.get("/account")
def account_page():
    return FileResponse(WEB / "account.html")


@app.get("/pay/{token}")
def pay_page(token: str):
    """Trang người được chia: mở bằng link, không cần đăng nhập. Bản cũ vẫn ở /pay-cu/{token}."""
    return FileResponse(WEB / "app" / "pay.html")


@app.get("/pay-cu/{token}")
def classic_pay_page(token: str):
    return FileResponse(WEB / "pay.html")
