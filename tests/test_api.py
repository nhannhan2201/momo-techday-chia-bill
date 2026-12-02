"""Test luồng API với model giả (không gọi mạng). Bill thuộc một nhóm, tạo bởi người đã đăng nhập."""
import io

import pytest
from fastapi.testclient import TestClient

from src import llm
from src.schemas import Assignment, Item, Receipt, SplitPlan

RECEIPT = Receipt(
    items=[Item(name="Lẩu", total=400000), Item(name="Bia", total=200000)], vat=0, total=600000
)
PW = "matkhau1"


@pytest.fixture
def app_(tmp_path, monkeypatch):
    monkeypatch.setenv("BILLS_DB", str(tmp_path / "bills.db"))
    monkeypatch.chdir(tmp_path)  # thư mục uploads nằm trong tmp
    monkeypatch.setattr(llm, "ocr_receipt", lambda path: RECEIPT)
    monkeypatch.setattr(llm, "transcribe", lambda path, members=None, **kw: "chia đều")
    # mặc định model hiểu câu chia trả về "chia đều"; test nào cần cách chia khác thì tự thay
    monkeypatch.setattr(llm, "parse_split", lambda u, r, m, **kw: SplitPlan())
    from app.main import app

    return app


def _user(app, username, display):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"username": username, "display": display, "password": PW})
    assert r.status_code == 200, r.text
    return c


def _befriend(a, a_name, b, b_name):
    a.post("/api/friends/request", json={"username": b_name})
    b.post("/api/friends/accept", json={"username": a_name})


@pytest.fixture
def world(app_):
    """Chi tạo nhóm 'Đi ăn' gồm An, Bình, Chi. Trả về các client đã đăng nhập và id nhóm."""
    chi, an, binh = _user(app_, "chi", "Chi"), _user(app_, "anan", "An"), _user(app_, "binh", "Bình")
    _befriend(chi, "chi", an, "anan")
    _befriend(chi, "chi", binh, "binh")
    gid = chi.post("/api/groups", json={"name": "Đi ăn", "members": ["anan", "binh"]}).json()["id"]
    return {"app": app_, "chi": chi, "an": an, "binh": binh, "gid": gid}


def _create(client, gid, **over):
    data = {"group_id": gid, "participants": "anan,binh,chi", "bank_id": "VCB", "account_no": "0123456789", "text": ""}
    data.update(over)
    files = {"image": ("bill.jpg", io.BytesIO(b"fake"), "image/jpeg")}
    return client.post("/api/bills", data=data, files=files)


def test_full_flow_with_questions_then_request(world, monkeypatch):
    chi, an, gid = world["chi"], world["an"], world["gid"]
    bill = _create(chi, gid).json()
    assert bill["status"] == "draft" and bill["utterance"] == "chia đều"
    assert bill["members"] == ["An", "Bình", "Chi"] and bill["payer"] == "Chi" and bill["owner"] == "chi"
    assert bill["group"] == {"id": gid, "name": "Đi ăn"}

    # Model 2 hỏi lại: vẫn có kết quả (món chưa rõ chia đều), người dùng chọn nói lại cho rõ
    monkeypatch.setattr(llm, "parse_split", lambda u, r, m, **kw: SplitPlan(questions=["Bia ai uống?"]))
    b = chi.post(f"/api/bills/{bill['id']}/split", json={}).json()
    assert b["status"] == "needs_clarification" and b["result"]["total"] == 600000

    # người dùng sửa câu, Model 2 hiểu: bia chỉ An với Bình
    monkeypatch.setattr(
        llm, "parse_split", lambda u, r, m, **kw: SplitPlan(assignments=[Assignment(index=1, participants=["An", "Bình"])])
    )
    b = chi.post(f"/api/bills/{bill['id']}/split", json={"utterance": "bia An với Bình"}).json()
    assert b["status"] == "ready"
    # Chi là người trả quán: An, Bình được làm tròn 100đ, Chi gánh phần lẻ
    assert b["result"]["per_person"] == {"An": 233300, "Bình": 233300, "Chi": 133400}
    assert b["result"]["total"] == 600000

    b = chi.post(f"/api/bills/{bill['id']}/request").json()
    assert b["status"] == "requested"
    assert [(r["member"], r["username"]) for r in b["requests"]] == [("An", "anan"), ("Bình", "binh")]  # Chi đã trả quán
    req = b["requests"][0]
    assert req["qr_url"] == f"/api/pay/{req['token']}/qr.png" and len(req["code"]) == 6
    png = an.get(req["qr_url"])  # mã QR tạo trong app: đúng tài khoản, số tiền, nội dung
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    from app import qrparse

    q = qrparse.read_vietqr_image(png.content)
    assert (q.bin, q.account_no, q.amount, q.info) == ("970436", "0123456789", req["amount"], req["code"])

    # hộp thư của An có đúng khoản của An
    inbox = an.get("/api/my/requests").json()
    assert len(inbox) == 1 and inbox[0]["amount"] == 233300 and inbox[0]["group"] == "Đi ăn" and inbox[0]["payer"] == "Chi"
    assert chi.get("/api/my/requests").json() == []  # Chi không phải chuyển

    info = an.get(f"/api/pay/{inbox[0]['token']}").json()
    assert info["member"] == "An" and info["amount"] == req["amount"]
    assert an.post(f"/api/pay/{inbox[0]['token']}/paid").json()["status"] == "claimed_paid"
    b = chi.post(f"/api/bills/{bill['id']}/received", json={"member": "An"}).json()
    assert next(r for r in b["requests"] if r["member"] == "An")["status"] == "received"
    assert an.get("/api/my/requests").json()[0]["status"] == "received"


def test_login_and_ownership_are_required(world):
    chi, an, gid = world["chi"], world["an"], world["gid"]
    anon = TestClient(world["app"])
    assert _create(anon, gid).status_code == 401
    bill = _create(chi, gid).json()
    assert anon.get(f"/api/bills/{bill['id']}").status_code == 401
    assert an.get(f"/api/bills/{bill['id']}").status_code == 403           # là thành viên nhưng không phải người tạo
    assert an.post(f"/api/bills/{bill['id']}/split", json={}).status_code == 403
    assert an.post(f"/api/bills/{bill['id']}/request").status_code == 403
    assert an.post(f"/api/bills/{bill['id']}/received", json={"member": "An"}).status_code == 403
    assert chi.get("/api/bills/khongco").status_code == 404


def test_participants_rules(world):
    chi, gid = world["chi"], world["gid"]
    outsider = _user(world["app"], "nguoila", "Lạ")
    assert _create(chi, gid, participants="chi").status_code == 400             # chỉ 1 người
    assert _create(chi, gid, participants="anan,binh").status_code == 400         # thiếu người trả quán
    assert _create(chi, gid, participants="anan,chi,nguoila").status_code == 400  # người ngoài nhóm
    assert _create(outsider, gid).status_code == 404                           # không thuộc nhóm thì không thấy nhóm
    assert _create(chi, "khongco").status_code == 404
    b = _create(chi, gid, participants="chi,anan").json()                          # chỉ 2 người ăn bữa này
    assert b["members"] == ["Chi", "An"] and "Bình" not in b["people"]
    assert _create(chi, gid, participants="").json()["members"] == ["An", "Bình", "Chi"]  # trống = cả nhóm


def test_rejects_bad_payee_and_file(world):
    chi, gid = world["chi"], world["gid"]
    assert _create(chi, gid, account_no="12ab").status_code == 400
    files = {"image": ("bill.exe", io.BytesIO(b"x"), "application/octet-stream")}
    data = {"group_id": gid, "bank_id": "VCB", "account_no": "0123456789"}
    assert chi.post("/api/bills", data=data, files=files).status_code == 400


def test_same_person_in_two_groups_keeps_bills_apart(world):
    chi, an, binh, gid1 = world["chi"], world["an"], world["binh"], world["gid"]
    gid2 = chi.post("/api/groups", json={"name": "Cà phê", "members": ["anan"]}).json()["id"]
    assert {g["name"] for g in an.get("/api/groups").json()} == {"Đi ăn", "Cà phê"}
    assert [g["name"] for g in binh.get("/api/groups").json()] == ["Đi ăn"]
    # Bình không thuộc nhóm Cà phê nên không tạo/xem được
    assert _create(binh, gid2, participants="binh,anan").status_code == 404

    b1 = _create(chi, gid1).json()
    b2 = _create(chi, gid2, participants="chi,anan").json()
    assert b1["group"]["name"] == "Đi ăn" and b2["group"]["name"] == "Cà phê"
    for b in (b1, b2):
        chi.post(f"/api/bills/{b['id']}/split", json={})
        chi.post(f"/api/bills/{b['id']}/request")
    assert [x["id"] for x in an.get(f"/api/groups/{gid1}/bills").json()] == [b1["id"]]
    assert [x["id"] for x in an.get(f"/api/groups/{gid2}/bills").json()] == [b2["id"]]
    assert len(an.get("/api/my/requests").json()) == 2  # hộp thư gộp cả hai nhóm
    assert len(binh.get("/api/my/requests").json()) == 1  # Bình chỉ ở bill nhóm Đi ăn
    assert binh.get(f"/api/groups/{gid2}/bills").status_code == 404


def test_group_history_hides_drafts_and_other_links(world):
    chi, an, binh, gid = world["chi"], world["an"], world["binh"], world["gid"]
    draft = _create(chi, gid).json()
    assert an.get(f"/api/groups/{gid}/bills").json() == []            # bill nháp chỉ người tạo thấy
    assert [x["id"] for x in chi.get(f"/api/groups/{gid}/bills").json()] == [draft["id"]]
    chi.post(f"/api/bills/{draft['id']}/split", json={})
    chi.post(f"/api/bills/{draft['id']}/request")
    mine_an = an.get(f"/api/groups/{gid}/bills").json()[0]["mine"]
    mine_binh = binh.get(f"/api/groups/{gid}/bills").json()[0]["mine"]
    assert mine_an["token"] != mine_binh["token"]                      # mỗi người chỉ thấy link của mình
    assert chi.get(f"/api/groups/{gid}/bills").json()[0]["mine"] is None


def test_duplicate_display_names_are_disambiguated(app_):
    chi = _user(app_, "chi", "Chi")
    a1, a2 = _user(app_, "anan1", "An"), _user(app_, "anan2", "An")
    _befriend(chi, "chi", a1, "anan1")
    _befriend(chi, "chi", a2, "anan2")
    gid = chi.post("/api/groups", json={"name": "G", "members": ["anan1", "anan2"]}).json()["id"]
    b = _create(chi, gid, participants="chi,anan1,anan2").json()
    assert b["members"] == ["Chi", "An (@anan1)", "An (@anan2)"]
    assert b["people"]["An (@anan2)"] == "anan2"


def test_invalid_token(world):
    assert world["chi"].get("/api/pay/khongco").status_code == 404


def test_pages_are_served(app_):
    c = TestClient(app_)
    assert c.get("/").status_code == 200
    assert c.get("/pay/abc").status_code == 200


def test_multi_image_multi_bill_is_merged(world, monkeypatch):
    """Ba ảnh, bill_of=0,0,1: hai bill, bill đầu gồm hai ảnh. Món được gộp và đánh số liên tục."""
    seen = []

    def fake_ocr(paths):
        seen.append(paths)
        n = 1 if isinstance(paths, list) else 2  # bill 1 có hai ảnh (danh sách), bill 2 một ảnh
        return Receipt(items=[Item(name=f"Món {n}", total=100000 * n)], vat=10000 * n, total=110000 * n)

    monkeypatch.setattr(llm, "ocr_receipt", fake_ocr)
    chi, gid = world["chi"], world["gid"]
    files = [("image", (f"b{i}.jpg", io.BytesIO(b"x"), "image/jpeg")) for i in range(3)]
    r = chi.post("/api/bills", data={"group_id": gid, "bill_of": "0,0,1", "participants": "anan,binh,chi",
                                      "bank_id": "VCB", "account_no": "0123456789"}, files=files)
    assert r.status_code == 200, r.text
    b = r.json()
    assert len(b["bills"]) == 2 and [x["name"] for x in b["bills"]] == ["Bill 1", "Bill 2"]
    assert len(b["bills"][0]["images"]) == 2 and len(b["bills"][1]["images"]) == 1
    # bill 1 gửi cả danh sách hai ảnh cho model, bill 2 gửi một đường dẫn
    assert sorted(len(s) if isinstance(s, list) else 1 for s in seen) == [1, 2]
    assert [i["name"] for i in b["receipt"]["items"]] == ["Món 1", "Món 2"]
    assert b["receipt"]["vat"] == 30000 and b["receipt"]["total"] == 330000


def test_bill_of_must_match_image_count(world):
    chi, gid = world["chi"], world["gid"]
    files = [("image", (f"b{i}.jpg", io.BytesIO(b"x"), "image/jpeg")) for i in range(2)]
    r = chi.post("/api/bills", data={"group_id": gid, "bill_of": "0", "bank_id": "VCB", "account_no": "0123456789"}, files=files)
    assert r.status_code == 400


def test_split_returns_per_person_details(world, monkeypatch):
    chi, gid = world["chi"], world["gid"]
    bill = _create(chi, gid).json()
    monkeypatch.setattr(
        llm, "parse_split", lambda u, r, m, **kw: SplitPlan(assignments=[Assignment(index=1, participants=["An"])])
    )
    b = chi.post(f"/api/bills/{bill['id']}/split", json={}).json()
    d = b["result"]["details"]["An"]
    assert d["subtotal"] + d["extras"] == b["result"]["per_person"]["An"]
    assert any(l["name"] == "Bia" and (l["share_num"], l["share_den"]) == (1, 1) for l in d["lines"])


def test_request_allowed_when_ai_still_has_questions(world, monkeypatch):
    """Chốt sổ bấm được trong mọi trường hợp: AI còn câu hỏi thì món chưa rõ chia đều, vẫn gửi link được."""
    chi = world["chi"]
    bill = _create(chi, world["gid"]).json()
    monkeypatch.setattr(llm, "parse_split", lambda u, r, m, **kw: SplitPlan(questions=["Bia ai uống?"]))
    b = chi.post(f"/api/bills/{bill['id']}/split", json={}).json()
    assert b["status"] == "needs_clarification"
    b = chi.post(f"/api/bills/{bill['id']}/request").json()
    assert b["status"] == "requested"
    assert sum(r["amount"] for r in b["requests"]) + b["result"]["per_person"]["Chi"] == b["result"]["total"] == 600000


def test_draft_without_split_cannot_be_requested(world):
    chi = world["chi"]
    bill = _create(chi, world["gid"]).json()
    assert chi.post(f"/api/bills/{bill['id']}/request").status_code == 409


def test_pay_board_shows_whole_bill_without_reminders(world):
    """Người được chia xem cả kèo bằng link trả tiền: ai trả rồi ai chưa, không có phần nhắc nợ. Khách không cần đăng nhập."""
    chi = world["chi"]
    bill = _create(chi, world["gid"]).json()
    chi.post(f"/api/bills/{bill['id']}/split", json={})
    b = chi.post(f"/api/bills/{bill['id']}/request").json()
    req = b["requests"][0]
    guest = TestClient(world["app"])  # khách mở link, chưa đăng nhập
    board = guest.get(f"/api/pay/{req['token']}/board").json()
    assert board["me"] == req["member"] and board["payer"] == "Chi" and board["group"] == "Đi ăn"
    assert [(p["member"], p["paid"]) for p in board["people"]] == [("An", False), ("Bình", False)]
    assert board["collected"] == 0 and board["remaining"] == sum(r["amount"] for r in b["requests"])
    assert all(not ({"can_remind", "reminders", "username"} & set(o)) for o in board["owing"])
    # người tạo kèo vẫn thấy đủ phần nhắc nợ
    t = chi.get(f"/api/bills/{bill['id']}/tracking").json()
    assert all("can_remind" in o for o in t["owing"])
    assert guest.get("/api/pay/khongco/board").status_code == 404


def test_group_history_shows_state_from_my_side(world, monkeypatch):
    """Lịch sử kèo của nhóm nói rõ phía mình: kèo mình trả quán thì chờ thu bao nhiêu hay cần nhắc ai,
    kèo mình được chia thì mình còn nợ bao nhiêu. Nhóm có cả hai thì app hiện cả hai."""
    from datetime import datetime, timedelta

    from app import home

    chi, an, gid = world["chi"], world["an"], world["gid"]
    b1 = _create(chi, gid).json()  # Chi trả quán
    chi.post(f"/api/bills/{b1['id']}/split", json={})
    b1 = chi.post(f"/api/bills/{b1['id']}/request").json()
    b2 = _create(an, gid).json()  # An trả quán, Chi được chia
    an.post(f"/api/bills/{b2['id']}/split", json={})
    b2 = an.post(f"/api/bills/{b2['id']}/request").json()
    chi_part = next(r for r in b2["requests"] if r["member"] == "Chi")

    rows = {r["id"]: r for r in chi.get(f"/api/groups/{gid}/bills").json()}
    s1, s2 = rows[b1["id"]]["me_state"], rows[b2["id"]]["me_state"]
    owed1 = sum(r["amount"] for r in b1["requests"])
    assert (s1["code"], s1["tone"], s1["missing"]) == ("collecting", "y", owed1)
    assert s1["label"] == f"Chờ thu {owed1:,}đ".replace(",", ".")
    assert (s2["code"], s2["tone"], s2["missing"]) == ("owe", "r", chi_part["amount"])
    assert rows[b2["id"]]["mine"]["missing"] == chi_part["amount"]

    # 2 ngày sau vẫn chưa ai mở link: kèo của Chi chuyển sang "Cần nhắc 2 người"
    monkeypatch.setattr(home, "_now", lambda: datetime.now() + timedelta(days=2))
    s1 = {r["id"]: r for r in chi.get(f"/api/groups/{gid}/bills").json()}[b1["id"]]["me_state"]
    assert (s1["code"], s1["label"], s1["tone"]) == ("remind", "Cần nhắc 2 người", "r")

    # An xác nhận đã nhận tiền của Chi: phía Chi thành "Bạn đã trả"; trang chủ cũng dùng cùng trạng thái
    an.post(f"/api/bills/{b2['id']}/received", json={"member": "Chi"})
    s2 = {r["id"]: r for r in chi.get(f"/api/groups/{gid}/bills").json()}[b2["id"]]["me_state"]
    assert (s2["code"], s2["label"], s2["tone"]) == ("paid", "Bạn đã trả", "g")
    recent = {k["bill_id"]: k for k in chi.get("/api/home").json()["recent"]}
    assert recent[b2["id"]]["me_state"]["code"] == "paid" and recent[b1["id"]]["me_state"]["code"] == "remind"


def test_owner_can_edit_who_pays_one_item(world, monkeypatch):
    """Màn nói cách chia: bấm vào một món để tự chọn lại người trả (bỏ bớt, thêm, ai ăn gấp đôi).
    Các món khác giữ như AI đã hiểu, tiền tính lại ngay, không gọi AI."""
    chi, an, gid = world["chi"], world["an"], world["gid"]
    draft = chi.post("/api/bills", files={"image": ("bill.jpg", io.BytesIO(b"fake"), "image/jpeg")}).json()
    assert chi.put(f"/api/bills/{draft['id']}/items/0/share", json={"participants": ["Chi"]}).status_code == 409

    bid = _create(chi, gid).json()["id"]
    monkeypatch.setattr(
        llm, "parse_split", lambda u, r, m, **kw: SplitPlan(assignments=[Assignment(index=1, participants=["An"])])
    )
    chi.post(f"/api/bills/{bid}/split", json={"utterance": "An bao bia"})
    calls = []
    monkeypatch.setattr(llm, "parse_split", lambda *a, **kw: calls.append(1) or SplitPlan())

    # Lẩu (món 0): Bình không ăn, Chi ăn gấp đôi An; tên lạ bị bỏ qua
    b = chi.put(f"/api/bills/{bid}/items/0/share", json={"participants": ["Chi", "An", "Lạ"], "weights": {"Chi": 2}}).json()
    lau = {m: [l for l in d["lines"] if l["index"] == 0] for m, d in b["result"]["details"].items()}
    assert lau["Bình"] == [] and lau["Chi"][0]["amount"] == 266667 and lau["An"][0]["amount"] == 133333
    assert (lau["Chi"][0]["share_num"], lau["Chi"][0]["share_den"]) == (2, 3)
    bia = [l for l in b["result"]["details"]["An"]["lines"] if l["index"] == 1]
    assert bia[0]["amount"] == 200000  # Bia vẫn như AI hiểu: An trả cả
    assert b["result"]["total"] == 600000 and b["edited"] == [0] and not calls
    assert sum(b["result"]["per_person"].values()) == 600000

    # chọn lại cả nhóm, mỗi người một phần: lưu như chia đều (không có số phần)
    b = chi.put(f"/api/bills/{bid}/items/0/share", json={"participants": ["An", "Bình", "Chi"], "weights": {"An": 1}}).json()
    a0 = next(a for a in b["plan"]["assignments"] if a["index"] == 0)
    assert set(a0["participants"]) == {"An", "Bình", "Chi"} and a0["weights"] == {}
    assert sum(1 for a in b["plan"]["assignments"] if a["index"] == 0) == 1

    # sai: không chọn ai, món không có, số phần quá lớn, người không phải chủ kèo
    assert chi.put(f"/api/bills/{bid}/items/0/share", json={"participants": []}).status_code == 400
    assert chi.put(f"/api/bills/{bid}/items/0/share", json={"participants": ["Lạ"]}).status_code == 400
    assert chi.put(f"/api/bills/{bid}/items/9/share", json={"participants": ["An"]}).status_code == 404
    assert chi.put(f"/api/bills/{bid}/items/0/share", json={"participants": ["An"], "weights": {"An": 50}}).status_code == 400
    assert an.put(f"/api/bills/{bid}/items/0/share", json={"participants": ["An"]}).status_code == 403

    # nói lại cách chia: AI hiểu lại từ đầu, bỏ phần đã tự sửa
    assert chi.post(f"/api/bills/{bid}/split", json={"utterance": "chia đều"}).json()["edited"] == []
    # đã gửi link thì không sửa được nữa
    chi.put(f"/api/bills/{bid}/items/0/share", json={"participants": ["Chi"]})
    chi.post(f"/api/bills/{bid}/request")
    assert chi.put(f"/api/bills/{bid}/items/0/share", json={"participants": ["An"]}).status_code == 409
