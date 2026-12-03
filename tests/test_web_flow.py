"""Luồng tạo kèo từng bước của giao diện web mới, cùng các chức năng bổ sung:
số điện thoại, cài đặt chia bill, người chưa dùng app, làm lại kèo, tổng kết tháng, tự nhắc, giới hạn đăng nhập."""
import io
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from src import llm
from src.schemas import Assignment, Item, Receipt, SplitPlan

PW = "matkhau1"
FOOD = Receipt(items=[Item(name="Lẩu", total=400000), Item(name="Bia", total=200000)], vat=0, total=600000, store="Quán Lẩu Ngon")


@pytest.fixture
def app_(tmp_path, monkeypatch):
    monkeypatch.setenv("BILLS_DB", str(tmp_path / "b.db"))
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(llm, "ocr_receipt", lambda path: FOOD)
    monkeypatch.setattr(llm, "transcribe", lambda path, members=None, **kw: "Hùng bao bia")
    monkeypatch.setattr(llm, "parse_split", lambda u, r, m, **kw: SplitPlan(
        assignments=[Assignment(index=1, participants=["Hùng"])] if "bia" in u else []))
    monkeypatch.setattr(llm, "write_reminder", lambda *a, **k: "nhắc nhẹ nè")
    from app.main import app

    return app


def _user(app, username, display, phone=""):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"username": username, "display": display, "password": PW, "phone": phone})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def crew(app_):
    """Nam là bạn của Hùng và Lan. Nam có tài khoản nhận tiền mặc định."""
    nam = _user(app_, "nam", "Nam", "0909123168")
    hung = _user(app_, "hung", "Hùng", "0912000001")
    lan = _user(app_, "lan", "Lan", "+84 912 000 002")
    for c, u in ((hung, "hung"), (lan, "lan")):
        nam.post("/api/friends/request", json={"username": u})
        c.post("/api/friends/accept", json={"username": "nam"})
    r = nam.post("/api/payees", data={"label": "VCB", "bank": "VCB", "account_no": "0123456789", "account_name": "Nguyen Nam"})
    assert r.status_code == 200, r.text
    return {"app": app_, "nam": nam, "hung": hung, "lan": lan}


def _photo_bill(client, n=1):
    files = [("image", (f"b{i}.jpg", io.BytesIO(b"x"), "image/jpeg")) for i in range(n)]
    return client.post("/api/bills", files=files)


def test_step_by_step_flow_with_voice_and_guest(crew):
    nam, hung, lan = crew["nam"], crew["hung"], crew["lan"]
    b = _photo_bill(nam).json()
    assert b["status"] == "draft" and b["members"] == ["Nam"] and b["title"] == "Quán Lẩu Ngon"
    assert b["payee"]["account_no"] == "0123456789"  # lấy tài khoản mặc định

    # sửa món ở màn Kiểm tra món: thêm một món, đổi giá
    edited = {"bills": [{"items": [{"name": "Lẩu", "total": 400000}, {"name": "Bia", "qty": 4, "total": 200000},
                                    {"name": "Rau", "total": 30000}], "total": 630000}], "names": ["Đồ ăn"]}
    b = nam.put(f"/api/bills/{b['id']}/receipt", json=edited).json()
    assert [i["name"] for i in b["receipt"]["items"]] == ["Lẩu", "Bia", "Rau"]
    assert b["bills"][0]["name"] == "Đồ ăn" and b["bills"][0]["receipt"]["total"] == 630000

    # chọn người: hai bạn và một người chưa dùng app
    r = nam.put(f"/api/bills/{b['id']}/people", json={"usernames": ["hung", "lan"], "guests": [{"name": "Tú", "phone": "0901111222"}]})
    b = r.json()
    assert b["members"] == ["Nam", "Hùng", "Lan", "Tú"] and b["people"]["Tú"] is None and b["payer"] == "Nam"

    # nói cách chia bằng giọng nói
    files = {"audio": ("rec.webm", io.BytesIO(b"voice"), "audio/webm")}
    b = nam.post(f"/api/bills/{b['id']}/voice", files=files).json()
    assert b["utterance"] == "Hùng bao bia" and b["status"] == "ready"
    pp = b["result"]["per_person"]
    assert pp["Hùng"] > pp["Lan"] and sum(pp.values()) == 630000
    assert all(v % 100 == 0 for k, v in pp.items() if k != "Nam")  # làm tròn 100đ, Nam gánh phần lẻ

    b = nam.post(f"/api/bills/{b['id']}/request").json()
    assert {r["member"] for r in b["requests"]} == {"Hùng", "Lan", "Tú"}
    guest = next(r for r in b["requests"] if r["member"] == "Tú")
    assert guest["username"] is None and nam.get(f"/api/pay/{guest['token']}").status_code == 200
    assert len(hung.get("/api/notifications").json()) == 1 and len(lan.get("/api/notifications").json()) == 1
    # đã gửi thì không sửa được nữa
    assert nam.put(f"/api/bills/{b['id']}/people", json={"usernames": ["hung"]}).status_code == 409


def test_manual_bill_without_photo_and_people_rules(crew):
    nam = crew["nam"]
    b = nam.post("/api/bills", data={"title": "Ăn vặt"}).json()
    assert b["bills"][0]["receipt"]["items"] == [] and b["title"] == "Ăn vặt"
    assert nam.post(f"/api/bills/{b['id']}/split", json={}).status_code == 409  # chưa chọn người
    assert nam.put(f"/api/bills/{b['id']}/people", json={"usernames": []}).status_code == 400  # một mình
    assert nam.put(f"/api/bills/{b['id']}/people", json={"usernames": ["khongco"]}).status_code == 400
    b = nam.put(f"/api/bills/{b['id']}/people", json={"usernames": ["hung"]}).json()
    b = nam.post(f"/api/bills/{b['id']}/split", json={"utterance": "chia đều"}).json()
    assert b["status"] == "ready" and b["result"]["total"] == 0
    assert nam.post(f"/api/bills/{b['id']}/request").status_code == 409  # chưa có món
    b = nam.put(f"/api/bills/{b['id']}/receipt", json={"bills": [{"items": [{"name": "Bánh tráng", "total": 50000}]}]}).json()
    assert b["status"] == "draft"  # sửa món thì phải chia lại
    nam.post(f"/api/bills/{b['id']}/split", json={"utterance": "chia đều"})
    assert nam.post(f"/api/bills/{b['id']}/request").json()["requests"][0]["amount"] == 25000
    # bỏ kèo nháp
    d = nam.post("/api/bills", data={}).json()
    assert nam.delete(f"/api/bills/{d['id']}").json() == {"ok": True}
    assert nam.get(f"/api/bills/{d['id']}").status_code == 404


def test_settings_change_rounding_and_fee_split(crew):
    nam = crew["nam"]
    s = nam.put("/api/me/settings", json={"round": False, "tone": "lầy"}).json()
    assert s["round"] is False and s["tone"] == "lầy" and s["fee_by_share"] is True
    assert nam.put("/api/me/settings", json={"tone": "gắt"}).status_code == 400
    b = _photo_bill(nam).json()
    nam.put(f"/api/bills/{b['id']}/receipt", json={"bills": [{"items": [{"name": "Lẩu", "total": 100000}], "vat": 1000}]})
    nam.put(f"/api/bills/{b['id']}/people", json={"usernames": ["hung", "lan"]})
    pp = nam.post(f"/api/bills/{b['id']}/split", json={"utterance": "chia đều"}).json()["result"]["per_person"]
    assert sum(pp.values()) == 101000 and max(pp.values()) - min(pp.values()) <= 2  # không làm tròn: chính xác từng đồng
    assert any(v % 100 for v in pp.values())


def test_payee_change_and_phone_search(crew):
    nam = crew["nam"]
    found = nam.get("/api/users/search?q=0912 000 001").json()
    assert [u["username"] for u in found] == ["hung"] and found[0]["phone"] == "0912 *** 001"
    assert nam.get("/api/users/search?q=+84912000002").json()[0]["username"] == "lan"
    assert crew["lan"].get("/api/me/profile").json()["phone"] == "0912000002"  # +84 được đổi về 0
    b = _photo_bill(nam).json()
    b = nam.put(f"/api/bills/{b['id']}/payee", json={"bank_id": "MB", "account_no": "0987654321"}).json()
    assert b["payee"]["bank_id"] == "970422"
    assert nam.put("/api/me/profile", json={"phone": "0912000001"}).status_code == 400  # trùng số của Hùng


def test_repeat_bill_by_any_participant(crew):
    nam, hung = crew["nam"], crew["hung"]
    b = _photo_bill(nam).json()
    nam.put(f"/api/bills/{b['id']}/people", json={"usernames": ["hung", "lan"]})
    nam.post(f"/api/bills/{b['id']}/split", json={"utterance": "Hùng bao bia"})
    nam.post(f"/api/bills/{b['id']}/request")
    again = nam.post(f"/api/bills/{b['id']}/repeat").json()
    assert again["status"] == "ready" and again["id"] != b["id"] and again["repeated_from"] == b["id"]
    assert again["result"]["per_person"]["Hùng"] > again["result"]["per_person"]["Lan"]
    # Hùng làm lại kèo đó: lần này Hùng là người trả quán
    hung.post("/api/payees", data={"label": "MB", "bank": "MB", "account_no": "0912000001"})
    mine = hung.post(f"/api/bills/{b['id']}/repeat").json()
    assert mine["owner"] == "hung" and mine["payer"] == "Hùng" and mine["payee"]["account_no"] == "0912000001"
    assert hung.post(f"/api/bills/{mine['id']}/request").status_code == 200


def test_group_icon_and_enriched_group_bills(crew):
    nam = crew["nam"]
    g = nam.post("/api/groups", json={"name": "Hội lẩu", "members": ["hung", "lan"], "icon": "chaytui"}).json()
    assert g["icon"] == "chaytui" and g["auto_remind"] is True
    g = nam.patch(f"/api/groups/{g['id']}", json={"auto_remind": False, "name": "Hội lẩu BK"}).json()
    assert g["auto_remind"] is False and g["name"] == "Hội lẩu BK"
    b = _photo_bill(nam).json()
    nam.put(f"/api/bills/{b['id']}/people", json={"group_id": g["id"], "usernames": ["hung", "lan"]})
    nam.post(f"/api/bills/{b['id']}/split", json={"utterance": "chia đều"})
    nam.post(f"/api/bills/{b['id']}/request")
    rows = nam.get(f"/api/groups/{g['id']}/bills").json()
    assert rows[0]["title"] == "Quán Lẩu Ngon" and rows[0]["people_count"] == 3 and rows[0]["total_count"] == 2
    assert rows[0]["state"]["code"] == "collecting" and rows[0]["is_owner"] is True


def test_recap_profile_and_auto_remind(crew, monkeypatch):
    nam, hung, lan = crew["nam"], crew["hung"], crew["lan"]
    g = nam.post("/api/groups", json={"name": "Hội lẩu", "members": ["hung", "lan"]}).json()
    b = _photo_bill(nam).json()
    nam.put(f"/api/bills/{b['id']}/people", json={"group_id": g["id"], "usernames": ["hung", "lan"]})
    nam.post(f"/api/bills/{b['id']}/split", json={"utterance": "chia đều"})
    b = nam.post(f"/api/bills/{b['id']}/request").json()
    tok = {r["member"]: r["token"] for r in b["requests"]}
    assert TestClient(crew["app"]).post(f"/api/pay/{tok['Lan']}/simulate").status_code == 200

    rc = nam.get("/api/recap").json()
    assert rc["bills"] == 1 and rc["total"] == 600000 and rc["teas"] == 17 and rc["group"]["name"] == "Hội lẩu"
    assert rc["awards"][0] == {"key": "phu_ba", "title": "PHÚ BÀ", "who": "Nam", "username": "nam", "why": "Ứng tiền trước 1/1 kèo"}
    assert {a["key"] for a in rc["awards"]} == {"phu_ba", "tra_muon", "mon_ruot"}
    p = lan.get("/api/me/profile").json()
    assert p["stats"]["on_time_pct"] == 100 and p["stats"]["reputation"]["label"] == "Siêu tốc"

    from app import jobs

    assert jobs.auto_remind_once() == []  # chưa đủ 24 giờ
    later = datetime.now() + timedelta(hours=25)
    done = jobs.auto_remind_once(later)
    assert [d["member"] for d in done] == ["Hùng"]  # Lan đã trả rồi
    assert hung.get("/api/notifications").json()[0]["kind"] == "reminder"
    assert jobs.auto_remind_once(later) == []  # vừa nhắc xong thì không nhắc lại
    nam.put("/api/me/settings", json={"auto_remind": False})
    assert jobs.auto_remind_once(later + timedelta(hours=30)) == []


def test_login_is_rate_limited(crew):
    c = TestClient(crew["app"])
    for _ in range(5):
        assert c.post("/api/auth/login", json={"username": "nam", "password": "sai"}).status_code == 400
    assert c.post("/api/auth/login", json={"username": "nam", "password": PW}).status_code == 429
    # người khác (máy khác) dùng chung tài khoản vẫn đăng nhập được
    other = {"X-Forwarded-For": "203.0.113.9"}
    assert c.post("/api/auth/login", json={"username": "nam", "password": PW}, headers=other).status_code == 200
    # nhưng dò mật khẩu từ rất nhiều máy thì khóa cả tài khoản
    for i in range(30):
        c.post("/api/auth/login", json={"username": "nam", "password": "sai"}, headers={"X-Forwarded-For": f"198.51.100.{i}"})
    assert c.post("/api/auth/login", json={"username": "nam", "password": PW}, headers=other).status_code == 429


def test_story_seed_matches_spec(app_):
    from app import seed, store

    seed.seed()
    seed.seed_story()
    seed.seed_story()  # chạy lại không tạo trùng
    c = TestClient(app_)
    assert c.post("/api/auth/login", json={"username": "nam", "password": "demo123"}).status_code == 200
    h = c.get("/api/home").json()
    assert h["receivable"] == {"amount": 833500, "bills": 2, "people": 3}
    assert h["payable"]["amount"] == 86000 and set(h["payable"]["payers"]) == {"Lan", "Minh"}
    lau = store.load(seed.STORY_MARKER)
    assert lau["result"]["per_person"] == {"Nam": 124200, "Minh": 270600, "Lan": 270600, "Huy": 412900, "Thảo": 169100}
    rc = c.get("/api/recap").json()
    assert (rc["bills"], rc["total"], rc["teas"], rc["title"]) == (7, 4862000, 139, "Đại gia Lý Thường Kiệt")
    assert [(a["key"], a["who"]) for a in rc["awards"]] == [("phu_ba", "Lan"), ("tra_muon", "Huy"), ("mon_ruot", "Lẩu Thái")]
    assert rc["awards"][1]["why"] == "Trung bình 3,5 ngày" and rc["awards"][2]["why"] == "Gọi 4 lần trong tháng"
    t = c.get(f"/api/bills/{seed.STORY_MARKER}/tracking").json()
    assert (t["collected"], t["remaining"]) == (439700, 683500) and [x["member"] for x in t["ranking"]] == ["Minh", "Thảo"]
    # hộp thông báo có sẵn tin (3 tin chưa đọc), nhóm có kèo gần nhất đứng đầu, trang trả tiền mới mở được
    assert h["unread_notifications"] == 3 and len(c.get("/api/notifications").json()) == 6
    assert c.get("/api/groups").json()[0]["name"] == "Hội Lẩu Bách Khoa"
    page = c.get(f"/pay/{lau['requests'][0]['token']}")
    assert page.status_code == 200 and "/static/app/pay.js" in page.text
    assert "/static/app/core.js" in c.get("/").text and c.get("/api/me/qr.png").headers["content-type"] == "image/png"
    # file giao diện luôn được hỏi lại máy chủ, deploy xong điện thoại chạy bản mới ngay
    assert c.get("/").headers["cache-control"] == "no-cache" and page.headers["cache-control"] == "no-cache"
    assert c.get("/static/app/create.js").headers["cache-control"] == "no-cache"
    assert "cache-control" not in c.get("/static/app/img/st-100.png").headers  # ảnh sticker vẫn cache bình thường
    # tháng mới mới có 1 kèo (chưa đủ 3): tổng kết mặc định vẫn kể tháng 11, chọn tháng mới thì xem được
    store.save({**lau, "id": "keo-thang-sau", "created": "2027-01-05 12:00:00", "requests": []})
    rc = c.get("/api/recap").json()
    assert rc["month"] == "2026-11" and rc["months"][:2] == ["2027-01", "2026-11"]
    assert c.get("/api/recap?month=2027-01").json()["bills"] == 1


def test_demo_nam_receives_into_real_account_even_on_old_data(app_):
    import json
    from contextlib import closing

    from app import payees, qrparse, seed, store

    seed.seed()
    seed.seed_story()
    real = seed.NAM_BANK[:2]

    def check():
        assert [(p["bin"], p["account_no"], p["is_default"]) for p in payees.list_for("nam")] == [(*real, 1)]
        nam_bills = [b for b in store.all_bills() if b["owner"] == "nam" and b["requests"]]
        assert len(nam_bills) == 3
        for b in nam_bills:
            assert (b["payee"]["bank_id"], b["payee"]["account_no"]) == real
            for r in b["requests"]:  # mã QR từng khoản: đúng tài khoản thật, đúng số tiền và mã nội dung
                q = qrparse.parse_vietqr(r["payload"])
                assert (q.bin, q.account_no, q.amount, q.info) == (*real, r["amount"], r["code"])
        assert "0123456789" not in json.dumps(store.all_bills()) and "0987657702" not in json.dumps(store.all_bills())
        assert store.load("demo-trasua-2811")["payee"]["account_no"] == "0912000002"  # kèo Lan trả quán: tài khoản của Lan

    check()
    assert seed.use_real_nam_account() == 0  # dữ liệu mới: không có gì để sửa
    # ổ đĩa tạo từ bản cũ: tài khoản đã lưu và kèo đã gửi còn số bịa -> khởi động lại thì tự đổi
    with closing(store._conn()) as c:
        c.execute("UPDATE payees SET account_no='0123456789', payload='' WHERE owner='nam'")
        c.execute("INSERT INTO payees VALUES ('mb','nam','MB của Nam','970422','0987657702','NGUYEN TRUNG NAM','',0)")
        c.commit()
    old = {"bank_id": "970436", "account_no": "0123456789", "account_name": "NGUYEN TRUNG NAM", "payload": "", "label": "Vietcombank của Nam"}
    for bid, p in [(seed.STORY_MARKER, old), ("demo-karaoke-2711", {**old, "bank_id": "970422", "account_no": "0987657702"})]:
        b = store.load(bid)
        b["payee"] = p
        before = [(r["token"], r["amount"], r["code"]) for r in b["requests"]]
        for r in b["requests"]:
            r["payload"] = payees.request_payload(p, r["amount"], r["code"])
        store.save(b)
    assert seed.use_real_nam_account() == 2
    check()
    assert [(r["token"], r["amount"], r["code"]) for r in store.load("demo-karaoke-2711")["requests"]] == before  # link cũ vẫn dùng được
    assert seed.use_real_nam_account() == 0  # chạy lại không đổi gì
    c = TestClient(app_)
    lau = store.load(seed.STORY_MARKER)
    page = c.get(f"/api/pay/{lau['requests'][0]['token']}").json()
    assert page["payee"]["account_no"] == real[1] and page["payee"]["bank_name"] == "Vietcombank"


def test_change_password_and_shared_demo_guard(crew, monkeypatch):
    lan = crew["lan"]
    assert lan.post("/api/auth/password", json={"old": "sai", "new": "matkhaumoi"}).status_code == 400
    assert lan.post("/api/auth/password", json={"old": PW, "new": "123"}).status_code == 400
    assert lan.post("/api/auth/password", json={"old": PW, "new": "matkhaumoi"}).status_code == 200
    c = TestClient(crew["app"])
    assert c.post("/api/auth/login", json={"username": "lan", "password": PW}).status_code == 400
    assert c.post("/api/auth/login", json={"username": "lan", "password": "matkhaumoi"}).status_code == 200
    # tài khoản dùng thử dùng chung: không đổi mật khẩu, không rời nhóm mẫu
    monkeypatch.setenv("SEED_DEMO", "1")
    nam = crew["nam"]
    g = nam.post("/api/groups", json={"name": "Nhóm thử", "members": ["lan"]}).json()
    assert nam.post("/api/auth/password", json={"old": PW, "new": "matkhaumoi"}).status_code == 403
    assert nam.post(f"/api/groups/{g['id']}/leave").status_code == 403
