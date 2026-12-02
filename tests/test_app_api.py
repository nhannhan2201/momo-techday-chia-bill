"""API cho app di động: token, trang chủ, theo dõi, nhắc nợ, thông báo, chi tiết khoản của người được chia."""
import pytest
from fastapi.testclient import TestClient

from src import llm
from src.schemas import Assignment, SplitPlan
from test_api import PW, _create, app_, world  # noqa: F401  (dùng lại fixture)


@pytest.fixture
def sent(world, monkeypatch):
    """Chi tạo kèo 'Lẩu Thái' (bia chỉ An với Bình), chốt và gửi yêu cầu. Trả về mọi thứ cần dùng."""
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setattr(
        llm, "parse_split", lambda u, r, m, **kw: SplitPlan(assignments=[Assignment(index=1, participants=["An", "Bình"])])
    )
    chi, gid = world["chi"], world["gid"]
    bill = _create(chi, gid, title="Lẩu Thái").json()
    assert bill["title"] == "Lẩu Thái"
    assert chi.post(f"/api/bills/{bill['id']}/split", json={}).json()["status"] == "ready"
    b = chi.post(f"/api/bills/{bill['id']}/request").json()
    tokens = {r["member"]: r["token"] for r in b["requests"]}
    return {**world, "bill": b, "id": b["id"], "tokens": tokens}


def test_bearer_token_works_without_cookie(app_):
    c = TestClient(app_)
    r = c.post("/api/auth/register", json={"username": "mobile", "display": "Mobile", "password": PW})
    token = r.json()["token"]
    fresh = TestClient(app_)  # không có cookie
    assert fresh.get("/api/me").status_code == 401
    assert fresh.get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()["username"] == "mobile"
    login = fresh.post("/api/auth/login", json={"username": "mobile", "password": PW}).json()
    assert login["token"] and login["username"] == "mobile"
    fresh2 = TestClient(app_)
    fresh2.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert fresh2.get("/api/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_requests_notify_members_in_app(sent):
    an, binh, chi = sent["an"], sent["binh"], sent["chi"]
    notes = an.get("/api/notifications").json()
    assert len(notes) == 1 and notes[0]["kind"] == "request" and not notes[0]["read"]
    assert notes[0]["data"]["token"] == sent["tokens"]["An"] and "233.300đ" in notes[0]["title"]
    assert an.get("/api/notifications/count").json() == {"unread": 1}
    assert chi.get("/api/notifications").json() == []  # người tạo kèo không tự nhận thông báo của mình
    assert an.post("/api/notifications/read", json={"ids": [notes[0]["id"]]}).json() == {"marked": 1}
    assert an.get("/api/notifications/count").json() == {"unread": 0}
    assert binh.get("/api/notifications?unread_only=true").json()[0]["kind"] == "request"
    assert binh.post("/api/notifications/read", json={}).json() == {"marked": 1}  # đọc hết


def test_home_for_creator_and_for_payer(sent):
    chi, an = sent["chi"], sent["an"]
    h = chi.get("/api/home").json()
    assert h["receivable"] == {"amount": 233300 + 233300, "bills": 1, "people": 2}
    assert h["payable"]["amount"] == 0
    assert h["recent"][0]["title"] == "Lẩu Thái"
    assert h["recent"][0]["status"] == {"code": "collecting", "label": "Chờ 2 người", "waiting": 2}
    ha = an.get("/api/home").json()
    assert ha["payable"] == {"amount": 233300, "bills": 1, "payers": ["Chi"]} and ha["receivable"]["amount"] == 0
    assert ha["unread_notifications"] == 1

    rc = chi.get("/api/home/receivable").json()
    assert len(rc) == 1 and rc[0]["title"] == "Lẩu Thái" and rc[0]["paid_count"] == 0 and rc[0]["total_count"] == 2
    assert {p["member"]: p["state"]["code"] for p in rc[0]["people"]} == {"An": "not_opened", "Bình": "not_opened"}
    assert all(p["can_remind"] for p in rc[0]["people"])
    pb = an.get("/api/home/payable").json()
    assert pb[0]["payer"] == "Chi" and pb[0]["amount"] == 233300 and pb[0]["token"] == sent["tokens"]["An"]


def test_pay_info_marks_opened_has_breakdown_and_agree(sent):
    an, chi = sent["an"], sent["chi"]
    tok = sent["tokens"]["An"]
    info = an.get(f"/api/pay/{tok}").json()
    assert info["title"] == "Lẩu Thái" and info["amount"] == 233300 and info["agreed"] is False
    d = info["detail"]
    # Lẩu 400.000 chia 3 (133.334) + Bia 200.000 chia 2 (100.000) = 233.334; làm tròn 100đ nằm trong extras (-34)
    assert d["subtotal"] == 233334 and d["extras"] == -34 and d["subtotal"] + d["extras"] == info["amount"]
    assert {line["name"] for line in d["lines"]} == {"Lẩu", "Bia"}
    states = {p["member"]: p["state"]["code"] for p in chi.get("/api/home/receivable").json()[0]["people"]}
    assert states == {"An": "opened", "Bình": "not_opened"}

    assert an.post(f"/api/pay/{tok}/agree").json()["state"]["code"] == "agreed"
    assert an.post(f"/api/pay/{tok}/agree").json()["agreed"] is True  # bấm lại không báo trùng
    kinds = [n["kind"] for n in chi.get("/api/notifications").json()]
    assert kinds.count("agreed") == 1

    assert an.post(f"/api/pay/{tok}/paid").json()["status"] == "claimed_paid"
    assert [n["kind"] for n in chi.get("/api/notifications").json()][0] == "claimed_paid"
    assert an.get(f"/api/pay/{tok}").json()["state"]["code"] == "claimed_paid"


def test_tracking_progress_ranking_and_owing(sent):
    chi = sent["chi"]
    t = chi.get(f"/api/bills/{sent['id']}/tracking").json()
    assert t["title"] == "Lẩu Thái" and t["to_collect"] == 466600 and t["collected"] == 0 and t["progress"] == 0
    assert [s["member"] for s in t["segments"]] == ["An", "Bình"] and round(sum(s["pct"] for s in t["segments"])) == 100
    assert t["ranking"] == [] and len(t["owing"]) == 2

    # Bình trả (mô phỏng giao dịch ngân hàng khớp mã) -> vào bục xếp hạng, hết nợ
    assert sent["binh"].post(f"/api/pay/{sent['tokens']['Bình']}/simulate").json()["state"] == "matched"
    t = chi.get(f"/api/bills/{sent['id']}/tracking").json()
    assert t["collected"] == 233300 and t["remaining"] == 233300 and t["progress"] == 50
    assert [(r["rank"], r["member"]) for r in t["ranking"]] == [(1, "Bình")]
    assert t["ranking"][0]["seconds_after_sent"] >= 0
    assert [o["member"] for o in t["owing"]] == ["An"] and not t["settled"]
    assert any(n["kind"] == "received" for n in chi.get("/api/notifications").json())

    sent["an"].post(f"/api/pay/{sent['tokens']['An']}/simulate")
    t = chi.get(f"/api/bills/{sent['id']}/tracking").json()
    assert t["settled"] and t["owing"] == [] and len(t["ranking"]) == 2 and t["progress"] == 100
    assert chi.get("/api/home").json()["recent"][0]["status"]["code"] == "settled"
    assert chi.get("/api/home/receivable").json() == []


def test_tracking_only_for_owner_and_after_request(world, sent):
    assert sent["an"].get(f"/api/bills/{sent['id']}/tracking").status_code == 403
    draft = _create(world["chi"], world["gid"]).json()
    assert world["chi"].get(f"/api/bills/{draft['id']}/tracking").status_code == 409


def test_remind_ai_text_cooldown_and_notification(sent, monkeypatch):
    calls = []

    def fake(payer, member, amount, title, tone, days):
        calls.append((payer, member, amount, title, tone))
        return f"{member} ơi trả {amount} nha ({tone})"

    monkeypatch.setattr(llm, "write_reminder", fake)
    chi, an = sent["chi"], sent["an"]
    r = chi.post(f"/api/bills/{sent['id']}/remind", json={"member": "An", "tone": "lầy"}).json()
    assert r["results"] == [{"member": "An", "sent": True, "text": "An ơi trả 233300 nha (lầy)", "tone": "lầy"}]
    assert calls == [("Chi", "An", 233300, "Lẩu Thái", "lầy")]
    assert [n["kind"] for n in an.get("/api/notifications").json()][0] == "reminder"

    again = chi.post(f"/api/bills/{sent['id']}/remind", json={"member": "An"}).json()
    assert again["results"] == [{"member": "An", "sent": False, "reason": "cooldown"}]
    assert len(calls) == 1  # trong thời gian chờ không gọi model nữa

    both = chi.post(f"/api/bills/{sent['id']}/remind", json={}).json()["results"]  # An đang chờ, Bình được nhắc
    assert {x["member"]: x["sent"] for x in both} == {"An": False, "Bình": True}
    t = chi.get(f"/api/bills/{sent['id']}/tracking").json()
    assert {o["member"]: (o["reminders"], o["can_remind"]) for o in t["owing"]} == {"An": (1, False), "Bình": (1, False)}


def test_remind_falls_back_when_model_fails_and_validates(sent, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("model hỏng")

    monkeypatch.setattr(llm, "write_reminder", boom)
    chi = sent["chi"]
    r = chi.post(f"/api/bills/{sent['id']}/remind", json={"member": "Bình", "tone": "khéo"}).json()["results"][0]
    assert r["sent"] and "233.300đ" in r["text"] and "Lẩu Thái" in r["text"]
    assert chi.post(f"/api/bills/{sent['id']}/remind", json={"tone": "dữ"}).status_code == 400
    assert chi.post(f"/api/bills/{sent['id']}/remind", json={"member": "Long"}).status_code == 404
    assert sent["an"].post(f"/api/bills/{sent['id']}/remind", json={}).status_code == 403
