"""Tài khoản nhận tiền đã lưu của từng người: thêm bằng ảnh mã QR (giữ nguyên nội dung QR gốc) hoặc nhập tay."""
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from . import banks, qrparse, store, vietqr
from .accounts_api import current_user

router = APIRouter(prefix="/api")
MAX_BYTES = 10 * 1024 * 1024
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
COLS = "id, owner, label, bin, account_no, account_name, payload, is_default"


def mask(account_no: str) -> str:
    return "••••" + account_no[-4:] if len(account_no) > 4 else account_no


def _row(r) -> dict:
    return dict(zip(COLS.replace(" ", "").split(","), r, strict=True))


def public(p: dict) -> dict:
    """Dạng gửi ra giao diện: che số tài khoản."""
    return {
        "id": p["id"],
        "label": p["label"],
        "bank_name": banks.bank_name(p["bin"]),
        "account_masked": mask(p["account_no"]),
        "account_name": p["account_name"],
        "from_qr": bool(p["payload"]),
        "is_default": bool(p["is_default"]),
        "verify": "manual",  # chưa có đối soát tự động
    }


def list_for(owner: str) -> list[dict]:
    with closing(store._conn()) as c:
        rows = c.execute(f"SELECT {COLS} FROM payees WHERE owner=? ORDER BY is_default DESC, label", (owner,)).fetchall()
    return [_row(r) for r in rows]


def get(owner: str, payee_id: str) -> dict | None:
    with closing(store._conn()) as c:
        r = c.execute(f"SELECT {COLS} FROM payees WHERE id=? AND owner=?", (payee_id, owner)).fetchone()
    return _row(r) if r else None


def default_of(owner: str) -> dict | None:
    with closing(store._conn()) as c:
        r = c.execute(f"SELECT {COLS} FROM payees WHERE owner=? AND is_default=1", (owner,)).fetchone()
    return _row(r) if r else None


def request_payload(payee: dict, amount: int, code: str) -> str:
    """Nội dung mã QR riêng cho một khoản: cùng tài khoản nhận, có số tiền và nội dung chuyển khoản."""
    if payee.get("payload"):
        return qrparse.with_amount(payee["payload"], amount, code)  # giữ nguyên các trường gốc của QR người nhận
    name = vietqr.strip_accents(payee.get("account_name", "")).upper()[:25]
    return qrparse.build_payload(payee["bank_id"], payee["account_no"], amount, code, name)


def from_qr_bytes(data: bytes) -> dict:
    """Đọc ảnh QR thành thông tin tài khoản + nội dung QR gốc. Lỗi thì ném ValueError."""
    payload = qrparse.decode_qr_bytes(data)
    q = qrparse.parse_vietqr(payload)
    return {"bin": q.bin, "account_no": q.account_no, "account_name": q.account_name, "payload": payload.strip()}


def _read_image(up: UploadFile) -> bytes:
    if Path(up.filename or "").suffix.lower() not in IMG_EXT:
        raise HTTPException(400, f"Ảnh QR phải là một trong: {', '.join(sorted(IMG_EXT))}")
    data = up.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File quá lớn (tối đa 10MB)")
    return data


@router.get("/banks")
def bank_list():
    return [{"code": c, "name": n, "bin": b} for c, n, b in banks.BANKS]


@router.get("/payees")
def my_payees(user: dict = Depends(current_user)):
    return [public(p) for p in list_for(user["username"])]


@router.post("/payees")
def add_payee(
    user: dict = Depends(current_user),
    label: str = Form(...),
    image: UploadFile | None = File(None),
    bank: str = Form(""),
    account_no: str = Form(""),
    account_name: str = Form(""),
):
    label = label.strip()
    if not 1 <= len(label) <= 30:
        raise HTTPException(400, "Nhãn dài 1-30 ký tự, ví dụ 'MoMo của Nhân'")
    if image and image.filename:
        try:
            info = from_qr_bytes(_read_image(image))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
    else:
        bin_ = banks.to_bin(bank)
        no = account_no.strip()
        if not bin_:
            raise HTTPException(400, "Chưa chọn ngân hàng hoặc mã ngân hàng không nhận ra")
        if bin_ == banks.MOMO_BIN:
            raise HTTPException(400, "Ví MoMo cần thêm bằng cách chụp mã QR nhận tiền, chưa hỗ trợ nhập tay")
        if not vietqr.valid_account(no):
            raise HTTPException(400, "Số tài khoản chỉ gồm 6-19 chữ số")
        info = {"bin": bin_, "account_no": no, "account_name": account_name.strip(), "payload": ""}
    owner = user["username"]
    pid = store.new_id()
    with store._lock, closing(store._conn()) as c:
        if c.execute(
            "SELECT 1 FROM payees WHERE owner=? AND bin=? AND account_no=?", (owner, info["bin"], info["account_no"])
        ).fetchone():
            raise HTTPException(400, "Tài khoản này đã được lưu")
        first = c.execute("SELECT 1 FROM payees WHERE owner=?", (owner,)).fetchone() is None
        c.execute(
            "INSERT INTO payees VALUES (?,?,?,?,?,?,?,?)",
            (pid, owner, label, info["bin"], info["account_no"], info["account_name"], info["payload"], int(first)),
        )
        c.commit()
    return public(get(owner, pid))


@router.post("/payees/{payee_id}/default")
def make_default(payee_id: str, user: dict = Depends(current_user)):
    if not get(user["username"], payee_id):
        raise HTTPException(404, "Không tìm thấy tài khoản")
    with store._lock, closing(store._conn()) as c:
        c.execute("UPDATE payees SET is_default = (id=?) WHERE owner=?", (payee_id, user["username"]))
        c.commit()
    return [public(p) for p in list_for(user["username"])]


@router.delete("/payees/{payee_id}")
def delete_payee(payee_id: str, user: dict = Depends(current_user)):
    owner = user["username"]
    p = get(owner, payee_id)
    if not p:
        raise HTTPException(404, "Không tìm thấy tài khoản")
    with store._lock, closing(store._conn()) as c:
        c.execute("DELETE FROM payees WHERE id=? AND owner=?", (payee_id, owner))
        if p["is_default"]:  # chuyển mặc định sang tài khoản còn lại
            c.execute("UPDATE payees SET is_default=1 WHERE id=(SELECT id FROM payees WHERE owner=? ORDER BY label LIMIT 1)", (owner,))
        c.commit()
    return [public(x) for x in list_for(owner)]
