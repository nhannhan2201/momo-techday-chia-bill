"""Test tài khoản nhận tiền đã lưu và QR riêng của từng khoản."""
import io

import pytest
import qrcode
from fastapi.testclient import TestClient

from app import qrparse
from src import llm
from src.schemas import SplitPlan, Item, Receipt

RECEIPT = Receipt(items=[Item(name="Lẩu", total=400000), Item(name="Bia", total=200000)], vat=0, total=600000)
PW = "matkhau1"
MOMO_QR = qrparse.build_payload("971025", "9704000000000012345", name="")  # giống QR MoMo: 19 số, không có tên


def _qr_png(payload: str) -> bytes:
    buf = io.BytesIO()
    qrcode.make(payload, box_size=6, border=4).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("BILLS_DB", str(tmp_path / "b.db"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(llm, "ocr_receipt", lambda path: RECEIPT)
    monkeypatch.setattr(llm, "transcribe", lambda path, members=None, **kw: "chia đều")
    # mặc định model hiểu câu chia trả về "chia đều"; test nào cần cách chia khác thì tự thay
    monkeypatch.setattr(llm, "parse_split", lambda u, r, m, **kw: SplitPlan())
    from app.main import app

    def user(name, display):
        c = TestClient(app)
        assert c.post("/api/auth/register", json={"username": name, "display": display, "password": PW}).status_code == 200
        return c

    nhan, nam, khanh = user("nhan", "Nhân"), user("nam", "Nam"), user("khanh", "Khánh")
    for c, n in ((nam, "nam"), (khanh, "khanh")):
        nhan.post("/api/friends/request", json={"username": n})
        c.post("/api/friends/accept", json={"username": "nhan"})
    gid = nhan.post("/api/groups", json={"name": "G", "members": ["nam", "khanh"]}).json()["id"]
    return {"nhan": nhan, "nam": nam, "gid": gid}


def _bank(c, label="Vietcombank", no="0123456789", bank="VCB", **extra):
    return c.post("/api/payees", data={"label": label, "bank": bank, "account_no": no, **extra})


def _bill(c, gid, **data):
    files = {"image": ("b.jpg", io.BytesIO(b"x"), "image/jpeg")}
    return c.post("/api/bills", data={"group_id": gid, **data}, files=files)


def test_add_manual_first_is_default_and_number_is_masked(world):
    nhan = world["nhan"]
    r = _bank(nhan)
    assert r.status_code == 200
    p = r.json()
    assert p["is_default"] and p["bank_name"] == "Vietcombank" and p["account_masked"] == "••••6789"
    assert "0123456789" not in str(nhan.get("/api/payees").json())  # không lộ số đầy đủ ra danh sách
    second = _bank(nhan, "Techcombank", "9876543210", "TCB").json()
    assert not second["is_default"]
    assert _bank(nhan, "Trùng", "0123456789", "VCB").status_code == 400  # trùng tài khoản đã lưu


def test_manual_validation(world):
    nhan = world["nhan"]
    assert _bank(nhan, no="12ab").status_code == 400
    assert _bank(nhan, bank="KHONGCO").status_code == 400
    assert _bank(nhan, bank="").status_code == 400
    assert _bank(nhan, label="   ").status_code == 400
    momo = _bank(nhan, bank="971025", no="9704000000000012345")
    assert momo.status_code == 400 and "MoMo" in momo.json()["detail"]  # MoMo chỉ nhận qua QR chụp
    assert _bank(nhan, bank="970436").status_code == 200  # nhập thẳng BIN 6 số được


def test_add_by_qr_photo_keeps_original_payload(world):
    nhan = world["nhan"]
    r = nhan.post(
        "/api/payees", data={"label": "MoMo của Nhân"},
        files={"image": ("qr.png", io.BytesIO(_qr_png(MOMO_QR)), "image/png")},
    )
    assert r.status_code == 200
    p = r.json()
    assert p["from_qr"] and p["bank_name"] == "Ví MoMo" and p["account_masked"] == "••••2345"
    bad = nhan.post("/api/payees", data={"label": "x"}, files={"image": ("q.png", io.BytesIO(_qr_png("https://a.b")), "image/png")})
    assert bad.status_code == 400
    bad = nhan.post("/api/payees", data={"label": "x"}, files={"image": ("q.txt", io.BytesIO(b"x"), "text/plain")})
    assert bad.status_code == 400


def test_default_switch_delete_and_isolation(world):
    nhan, nam = world["nhan"], world["nam"]
    a = _bank(nhan, "A", "1111111111", "VCB").json()
    b = _bank(nhan, "B", "2222222222", "MB").json()
    out = nhan.post(f"/api/payees/{b['id']}/default").json()
    assert [x["label"] for x in out if x["is_default"]] == ["B"]
    out = nhan.delete(f"/api/payees/{b['id']}").json()  # xóa mặc định -> cái còn lại thành mặc định
    assert [(x["label"], x["is_default"]) for x in out] == [("A", True)]
    # người khác không thấy, không đổi, không xóa được
    assert nam.get("/api/payees").json() == []
    assert nam.post(f"/api/payees/{a['id']}/default").status_code == 404
    assert nam.delete(f"/api/payees/{a['id']}").status_code == 404
    assert TestClient(nhan.app).get("/api/payees").status_code == 401


def test_bill_uses_saved_payee_and_child_qr_keeps_original_fields(world):
    nhan, nam, gid = world["nhan"], world["nam"], world["gid"]
    nhan.post("/api/payees", data={"label": "MoMo"}, files={"image": ("qr.png", io.BytesIO(_qr_png(MOMO_QR)), "image/png")})
    bill = _bill(nhan, gid, payee_id="default").json()
    assert bill["payee"]["bank_id"] == "971025" and bill["payee"]["label"] == "MoMo"
    nhan.post(f"/api/bills/{bill['id']}/split", json={})
    reqs = nhan.post(f"/api/bills/{bill['id']}/request").json()["requests"]
    assert len(reqs) == 2 and len({r["code"] for r in reqs}) == 2  # mỗi khoản một mã riêng
    for r in reqs:
        q = qrparse.read_vietqr_image(nam.get(r["qr_url"]).content)
        assert (q.bin, q.account_no, q.amount, q.info) == ("971025", "9704000000000012345", r["amount"], r["code"])
        assert qrparse.parse_vietqr(r["payload"])  # CRC hợp lệ
    info = nam.get(f"/api/pay/{reqs[0]['token']}").json()
    assert info["code"] == reqs[0]["code"] and info["payee"]["bank_name"] == "Ví MoMo"


def test_bill_payee_choices(world):
    nhan, gid = world["nhan"], world["gid"]
    assert _bill(nhan, gid).status_code == 400                          # không chọn gì
    assert _bill(nhan, gid, payee_id="default").status_code == 400      # chưa lưu tài khoản nào
    assert _bill(nhan, gid, payee_id="khongco").status_code == 400
    other = _bank(world["nam"], "Của Nam", "5555555555", "ACB").json()
    assert _bill(nhan, gid, payee_id=other["id"]).status_code == 400    # không dùng được tài khoản của người khác
    assert _bill(nhan, gid, bank_id="VCB", account_no="0123456789").status_code == 200  # nhập tay cho riêng bill này
    assert _bill(nhan, gid, bank_id="971025", account_no="9704000000000012345").status_code == 400  # MoMo không nhập tay
    assert _bill(nhan, gid, payload="khong-phai-qr").status_code == 400
    b = _bill(nhan, gid, payload=MOMO_QR).json()                         # QR chụp cho riêng bill này
    assert b["payee"]["bank_id"] == "971025" and b["payee"]["payload"] == MOMO_QR


def test_manual_payee_child_qr_has_name_without_accents(world):
    nhan, nam, gid = world["nhan"], world["nam"], world["gid"]
    _bank(nhan, "VCB", "0123456789", "VCB", account_name="Nguyễn Văn Nhân")
    bill = _bill(nhan, gid, payee_id="default").json()
    nhan.post(f"/api/bills/{bill['id']}/split", json={})
    r = nhan.post(f"/api/bills/{bill['id']}/request").json()["requests"][0]
    assert qrparse.parse_vietqr(r["payload"]).account_name == "NGUYEN VAN NHAN"
