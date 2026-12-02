"""Test đối soát bằng giao dịch giả (không cần ngân hàng hay dịch vụ webhook thật)."""
import io

import pytest
from fastapi.testclient import TestClient

from src import llm
from src.schemas import SplitPlan, Item, Receipt

RECEIPT = Receipt(items=[Item(name="Lẩu", total=400000), Item(name="Bia", total=200000)], vat=0, total=600000)
PW = "matkhau1"
SECRET = "khoa-bi-mat-test"
ACCOUNT = "0123456789"


@pytest.fixture
def w(tmp_path, monkeypatch):
    """Nhân (người trả quán) chia bill 600.000 cho Nhân, Nam, Khánh: Nam và Khánh chuyển khoảng 200.000 mỗi người (lệch vài đồng do làm tròn nên test dùng số thật)."""
    monkeypatch.setenv("BILLS_DB", str(tmp_path / "b.db"))
    monkeypatch.setenv("WEBHOOK_SECRET", SECRET)
    monkeypatch.delenv("DEMO_MODE", raising=False)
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
    files = {"image": ("b.jpg", io.BytesIO(b"x"), "image/jpeg")}
    bill = nhan.post("/api/bills", data={"group_id": gid, "bank_id": "VCB", "account_no": ACCOUNT}, files=files).json()
    nhan.post(f"/api/bills/{bill['id']}/split", json={})
    reqs = nhan.post(f"/api/bills/{bill['id']}/request").json()["requests"]
    code = {r["member"]: r["code"] for r in reqs}
    return {"app": app, "nhan": nhan, "nam": nam, "khanh": khanh, "bill": bill["id"], "code": code, "reqs": reqs, "amt": {r["member"]: r["amount"] for r in reqs}, "tok": {r["member"]: r["token"] for r in reqs}, "user": user}


def hook(w, tx_id, amount, content, direction="in", secret=SECRET):
    body = {"id": tx_id, "transferType": direction, "transferAmount": amount, "content": content,
            "accountNumber": ACCOUNT, "transactionDate": "2026-11-29 20:00:00"}
    return TestClient(w["app"]).post("/api/webhook/bank", json=body, headers={"Authorization": f"Apikey {secret}"})


def bill(w):
    return w["nhan"].get(f"/api/bills/{w['bill']}").json()


def status(w, member):
    return next(r["status"] for r in bill(w)["requests"] if r["member"] == member)


def test_exact_payment_then_bill_settles_only_when_totals_match(w):
    a = w["amt"]
    assert hook(w, "t1", a["Nam"], f"NAM chuyen {w['code']['Nam']}").json()["results"][0]["state"] == "matched"
    s = bill(w)["summary"]
    assert status(w, "Nam") == "received" and status(w, "Khánh") == "pending"
    assert (s["expected"], s["received"], s["settled"]) == (a["Nam"] + a["Khánh"], a["Nam"], False)
    assert s["outstanding"] == [{"member": "Khánh", "missing": a["Khánh"]}]
    hook(w, "t2", a["Khánh"], w["code"]["Khánh"])
    s = bill(w)["summary"]
    assert (s["received"], s["settled"], s["consistent"]) == (s["expected"], True, True)
    assert s["by_bank"] == s["expected"] and s["by_hand"] == 0


def test_wrong_amount_is_not_counted_and_goes_to_queue(w):
    a = w["amt"]["Nam"]
    for i, amount in enumerate((a - 50000, a + 50000)):  # thiếu hoặc dư đều không tự tính
        assert hook(w, f"x{i}", amount, w["code"]["Nam"]).json()["results"][0]["state"] == "unmatched"
    assert status(w, "Nam") == "pending" and bill(w)["summary"]["received"] == 0
    q = w["nhan"].get("/api/transactions/unmatched").json()["transactions"]
    assert len(q) == 2 and all("số tiền khác" in t["hint"] for t in q)
    body = {"bill_id": w["bill"], "member": "Nam"}
    assert w["nhan"].post("/api/transactions/x0/assign", json=body).status_code == 400  # sai số tiền thì không gán được
    w["nhan"].post("/api/transactions/x0/dismiss")
    assert [t["id"] for t in w["nhan"].get("/api/transactions/unmatched").json()["transactions"]] == ["x1"]
    assert w["nam"].post("/api/transactions/x1/dismiss").status_code == 404  # người khác không bỏ qua được
    assert hook(w, "x2", a, w["code"]["Nam"]).json()["results"][0]["state"] == "matched"  # chuyển đúng thì khớp
    assert status(w, "Nam") == "received"


def test_second_payment_for_a_paid_request_goes_to_queue(w):
    a = w["amt"]["Nam"]
    hook(w, "p1", a, w["code"]["Nam"])
    assert hook(w, "p2", a, w["code"]["Nam"]).json()["results"][0]["state"] == "unmatched"  # chuyển thừa lần hai
    s = bill(w)["summary"]
    assert s["received"] == a  # không cộng thêm, không thành "trả dư"
    hint = w["nhan"].get("/api/transactions/unmatched").json()["transactions"][0]["hint"]
    assert "đã nhận rồi" in hint
    body = {"bill_id": w["bill"], "member": "Nam"}
    assert w["nhan"].post("/api/transactions/p2/assign", json=body).status_code == 409


def test_duplicate_transaction_is_not_counted_twice(w):
    a = w["amt"]["Nam"]
    assert hook(w, "same", a, w["code"]["Nam"]).json()["results"][0]["state"] == "matched"
    again = hook(w, "same", a, w["code"]["Nam"]).json()["results"][0]
    assert again["state"] == "duplicate"
    assert bill(w)["summary"]["received"] == a and status(w, "Nam") == "received"  # không thành "trả dư"


def test_code_is_found_despite_noise_case_and_spaces(w):
    c = w["code"]["Nam"]
    noisy = f"MBVCB.123456.chuyen tien {c[:3].lower()} {c[3:].lower()}.CT tu NGUYEN VAN NAM"
    assert hook(w, "t1", w["amt"]["Nam"], noisy).json()["results"][0]["state"] == "matched"


def test_outgoing_and_zero_and_foreign_transactions_do_not_count(w):
    a = w["amt"]["Nam"]
    assert hook(w, "o1", a, w["code"]["Nam"], direction="out").json()["results"][0]["state"] == "ignored"
    assert hook(w, "z1", 0, w["code"]["Nam"]).json()["results"][0]["state"] == "ignored"
    assert hook(w, "f1", a, "tien an trua khong lien quan").json()["results"][0]["state"] == "unmatched"
    assert bill(w)["summary"]["received"] == 0  # giao dịch không có đúng mã bill thì không vào tổng


def test_unmatched_queue_and_manual_assign(w):
    a = w["amt"]
    hook(w, "lost", a["Nam"], "sai noi dung")
    q = w["nhan"].get("/api/transactions/unmatched").json()
    assert [t["id"] for t in q["transactions"]] == ["lost"]
    assert {(t["member"], t["missing"]) for t in q["targets"]} == {("Nam", a["Nam"]), ("Khánh", a["Khánh"])}
    # người khác không thấy và không gán được
    assert w["nam"].get("/api/transactions/unmatched").json()["transactions"] == []
    body = {"bill_id": w["bill"], "member": "Nam"}
    assert w["nam"].post("/api/transactions/lost/assign", json=body).status_code == 404
    assert w["nhan"].post("/api/transactions/lost/assign", json=body).json()["status"] == "received"
    assert w["nhan"].get("/api/transactions/unmatched").json()["transactions"] == []
    assert w["nhan"].post("/api/transactions/lost/assign", json=body).status_code == 404  # không gán lần hai
    assert bill(w)["summary"]["received"] == a["Nam"]


def test_manual_confirm_is_reported_separately(w):
    a = w["amt"]["Nam"]
    b = w["nhan"].post(f"/api/bills/{w['bill']}/received", json={"member": "Nam"}).json()
    s = b["summary"]
    assert status(w, "Nam") == "received" and (s["received"], s["by_bank"], s["by_hand"]) == (a, 0, a)
    assert w["nam"].post(f"/api/bills/{w['bill']}/received", json={"member": "Nam"}).status_code == 403


def test_claimed_paid_is_not_a_payment(w):
    assert w["nam"].post(f"/api/pay/{w['tok']['Nam']}/paid").json()["status"] == "claimed_paid"
    assert status(w, "Nam") == "claimed_paid"
    assert bill(w)["summary"]["received"] == 0 and not bill(w)["summary"]["settled"]  # bấm "đã chuyển" chưa tính là tiền
    hook(w, "t1", w["amt"]["Nam"], w["code"]["Nam"])
    assert status(w, "Nam") == "received"


def test_webhook_auth_and_formats(w, monkeypatch):
    c = TestClient(w["app"])
    a = w["amt"]
    body = {"id": "a1", "transferType": "in", "transferAmount": a["Nam"], "content": w["code"]["Nam"]}
    assert c.post("/api/webhook/bank", json=body).status_code == 401
    assert hook(w, "a1", 1, "x", secret="sai").status_code == 401
    assert c.post("/api/webhook/bank", json=body, headers={"secure-token": SECRET}).json()["results"][0]["state"] == "matched"
    casso = {"error": 0, "data": [{"id": 77, "amount": a["Khánh"], "description": f"CK {w['code']['Khánh']}", "when": "2026-11-29"}]}
    r = c.post("/api/webhook/bank", json=casso, headers={"Authorization": f"Bearer {SECRET}"})
    assert r.json()["results"][0]["state"] == "matched" and status(w, "Khánh") == "received"
    assert c.post("/api/webhook/bank", content="khong phai json", headers={"secure-token": SECRET}).status_code == 400
    thieu_ma = c.post("/api/webhook/bank", json={"transferAmount": 5, "content": "x"}, headers={"secure-token": SECRET})
    assert thieu_ma.json()["results"][0]["state"] == "rejected"
    monkeypatch.delenv("WEBHOOK_SECRET")
    assert c.post("/api/webhook/bank", json=body, headers={"secure-token": "x"}).status_code == 503  # chưa cấu hình thì tắt


def test_demo_simulation_goes_through_reconciliation(w, monkeypatch):
    token = w["tok"]["Nam"]
    assert w["nam"].post(f"/api/pay/{token}/simulate").status_code == 404  # mặc định tắt
    monkeypatch.setenv("DEMO_MODE", "1")
    assert w["nam"].get(f"/api/pay/{token}").json()["demo"] is True
    r = w["nam"].post(f"/api/pay/{token}/simulate").json()
    assert r["state"] == "matched" and status(w, "Nam") == "received"
    assert w["nam"].post(f"/api/pay/{token}/simulate").status_code == 409  # đã đủ thì không mô phỏng thêm
