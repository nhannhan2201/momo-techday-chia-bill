import io

import pytest
import qrcode
from fastapi.testclient import TestClient

from app import qrparse


def _png(payload: str, box: int = 6) -> bytes:
    img = qrcode.make(payload, box_size=box, border=4)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_roundtrip_payload():
    p = qrparse.build_payload("970436", "0123456789", info="ban 5", name="QUAN LAU BA TU")
    q = qrparse.parse_vietqr(p)
    assert (q.bin, q.account_no, q.account_name, q.amount, q.info) == ("970436", "0123456789", "QUAN LAU BA TU", None, "ban 5")


def test_amount_is_read():
    q = qrparse.parse_vietqr(qrparse.build_payload("970422", "9876543210", amount=220590))
    assert q.amount == 220590


def test_with_amount_keeps_account_and_sets_amount():
    base = qrparse.build_payload("970436", "0123456789", name="QUAN A")
    new = qrparse.with_amount(base, 5000, "Chia bill demo")
    q = qrparse.parse_vietqr(new)  # CRC hợp lệ
    assert (q.bin, q.account_no, q.account_name, q.amount, q.info) == ("970436", "0123456789", "QUAN A", 5000, "Chia bill demo")


def test_matches_real_vietcombank_qr():
    # nội dung mã QR nhận tiền thật do app Vietcombank tạo (tài khoản nhận tiền mặc định của tài khoản dùng thử nam)
    real = "00020101021138540010A00000072701240006970436011010259714190208QRIBFTTA53037045802VN6304509A"
    q = qrparse.parse_vietqr(real)
    assert (q.bin, q.account_no, q.amount) == ("970436", "1025971419", None)
    assert qrparse.build_payload("970436", "1025971419") == real  # mã tự dựng trùng từng ký tự, kể cả CRC
    # mã riêng cho từng khoản: thêm số tiền và mã nội dung, giống hệt mã dựng từ đầu
    one = qrparse.with_amount(real, 124200, "ABC123")
    assert one == qrparse.build_payload("970436", "1025971419", 124200, "ABC123")
    q = qrparse.parse_vietqr(one)
    assert (q.bin, q.account_no, q.amount, q.info) == ("970436", "1025971419", 124200, "ABC123")


def test_tampered_payload_is_rejected():
    p = qrparse.build_payload("970436", "0123456789", name="QUAN A")
    with pytest.raises(ValueError, match="CRC"):
        qrparse.parse_vietqr(p.replace("0123456789", "0123456780"))


def test_non_vietqr_is_rejected():
    with pytest.raises(ValueError):
        qrparse.parse_vietqr("https://example.com/hoa-don/123")


def test_decode_image_end_to_end():
    png = _png(qrparse.build_payload("970436", "0123456789", name="QUAN LAU BA TU"))
    q = qrparse.read_vietqr_image(png)
    assert q.bin == "970436" and q.account_no == "0123456789" and q.account_name == "QUAN LAU BA TU"


def test_image_without_qr_gives_clear_error():
    with pytest.raises(ValueError, match="Không"):
        qrparse.read_vietqr_image(b"not an image")


def test_api_decode_and_errors(tmp_path, monkeypatch):
    monkeypatch.setenv("BILLS_DB", str(tmp_path / "b.db"))
    from app.main import app

    c = TestClient(app)
    png = _png(qrparse.build_payload("970436", "0123456789", name="QUAN LAU BA TU"))
    r = c.post("/api/qr/decode", files={"image": ("qr.png", io.BytesIO(png), "image/png")})
    assert r.status_code == 200
    payload = qrparse.build_payload("970436", "0123456789", name="QUAN LAU BA TU")
    assert r.json() == {"payload": payload, "bank_id": "970436", "account_no": "0123456789", "account_name": "QUAN LAU BA TU", "has_amount": False, "amount": None}

    bad = _png("https://example.com")
    r = c.post("/api/qr/decode", files={"image": ("qr.png", io.BytesIO(bad), "image/png")})
    assert r.status_code == 400
    r = c.post("/api/qr/decode", files={"image": ("qr.txt", io.BytesIO(b"x"), "text/plain")})
    assert r.status_code == 400
