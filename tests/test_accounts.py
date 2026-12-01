import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("BILLS_DB", str(tmp_path / "b.db"))
    monkeypatch.chdir(tmp_path)
    from app.main import app

    return app


def _user(app, username, display=None, pw="matkhau1"):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"username": username, "display": display or username, "password": pw})
    assert r.status_code == 200, r.text
    return c


def test_register_login_logout(app_env):
    c = _user(app_env, "nhan", "Nhân")
    assert c.get("/api/me").json() == {"username": "nhan", "display": "Nhân"}  # đăng ký xong đã đăng nhập
    c.post("/api/auth/logout")
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/auth/login", json={"username": "nhan", "password": "sai"}).status_code == 400
    assert c.post("/api/auth/login", json={"username": "nhan", "password": "matkhau1"}).status_code == 200
    assert c.get("/api/me").status_code == 200


def test_register_validation(app_env):
    c = TestClient(app_env)
    bad = [
        {"username": "Nh", "display": "x", "password": "matkhau1"},        # quá ngắn
        {"username": "nhân", "display": "x", "password": "matkhau1"},      # có dấu
        {"username": "nhan", "display": "x", "password": "123"},           # mật khẩu ngắn
        {"username": "nhan", "display": "", "password": "matkhau1"},       # thiếu tên hiển thị
    ]
    for b in bad:
        assert c.post("/api/auth/register", json=b).status_code == 400, b
    _user(app_env, "nhan")
    again = c.post("/api/auth/register", json={"username": "NHAN", "display": "x", "password": "matkhau1"})
    assert again.status_code == 400  # trùng tên (không phân biệt hoa thường)


def test_password_is_not_stored_in_plain_text(app_env):
    from contextlib import closing

    from app import store

    _user(app_env, "nhan", pw="matkhau-bi-mat")
    with closing(store._conn()) as c:
        stored = c.execute("SELECT pw FROM users").fetchone()[0]
    assert "matkhau-bi-mat" not in stored and "$" in stored


def test_endpoints_require_login(app_env):
    c = TestClient(app_env)
    for path in ["/api/friends", "/api/groups", "/api/users/search?q=ab"]:
        assert c.get(path).status_code == 401
    assert c.post("/api/friends/request", json={"username": "x"}).status_code == 401


def test_friend_flow_and_search(app_env):
    a, b = _user(app_env, "nhan", "Nhân"), _user(app_env, "nam", "Nam")
    assert [u["username"] for u in a.get("/api/users/search?q=na").json()] == ["nam"]  # không thấy chính mình
    assert a.get("/api/users/search?q=n").json() == []  # từ khóa quá ngắn
    assert a.post("/api/friends/request", json={"username": "nhan"}).status_code == 400  # tự kết bạn
    assert a.post("/api/friends/request", json={"username": "khongco"}).status_code == 400

    assert a.post("/api/friends/request", json={"username": "nam"}).json()["status"] == "pending"
    assert a.get("/api/friends").json()["outgoing"][0]["username"] == "nam"
    assert b.get("/api/friends").json()["incoming"][0]["username"] == "nhan"
    assert a.post("/api/friends/accept", json={"username": "nam"}).status_code == 400  # người mời không tự chấp nhận
    assert b.post("/api/friends/accept", json={"username": "nhan"}).status_code == 200
    assert a.get("/api/friends").json()["friends"][0]["display"] == "Nam"
    assert b.get("/api/friends").json()["friends"][0]["display"] == "Nhân"

    a.post("/api/friends/remove", json={"username": "nam"})
    assert a.get("/api/friends").json()["friends"] == []


def test_mutual_request_becomes_friends(app_env):
    a, b = _user(app_env, "nhan"), _user(app_env, "nam")
    a.post("/api/friends/request", json={"username": "nam"})
    assert b.post("/api/friends/request", json={"username": "nhan"}).json()["status"] == "accepted"


def test_group_only_with_friends(app_env):
    a, b, _ = _user(app_env, "nhan", "Nhân"), _user(app_env, "nam", "Nam"), _user(app_env, "khanh", "Khánh")
    a.post("/api/friends/request", json={"username": "nam"})
    b.post("/api/friends/accept", json={"username": "nhan"})

    # khanh chưa là bạn của nhan -> không thêm được
    assert a.post("/api/groups", json={"name": "Đi ăn", "members": ["nam", "khanh"]}).status_code == 400
    g = a.post("/api/groups", json={"name": "Đi ăn", "members": ["nam"]}).json()
    assert {m["username"] for m in g["members"]} == {"nhan", "nam"}
    assert [x["name"] for x in b.get("/api/groups").json()] == ["Đi ăn"]  # nam cũng thấy nhóm

    assert a.post(f"/api/groups/{g['id']}/members", json={"username": "khanh"}).status_code == 400
    a.post("/api/friends/request", json={"username": "khanh"})
    _user_login = TestClient(app_env)
    _user_login.post("/api/auth/login", json={"username": "khanh", "password": "matkhau1"})
    _user_login.post("/api/friends/accept", json={"username": "nhan"})
    r = a.post(f"/api/groups/{g['id']}/members", json={"username": "khanh"})
    assert r.status_code == 200 and len(r.json()["members"]) == 3

    # người ngoài nhóm không xem hay sửa được
    outsider = _user(app_env, "nguoila", "Lạ")
    assert outsider.get("/api/groups").json() == []
    assert outsider.post(f"/api/groups/{g['id']}/members", json={"username": "nhan"}).status_code == 400


def test_seed_demo_is_idempotent(app_env):
    from app import accounts, seed

    seed.seed()
    seed.seed()
    assert len(accounts.list_groups("nhan")) == 1
    assert {f["username"] for f in accounts.friends_overview("nam")["friends"]} == {"nhan", "khanh"}
    c = TestClient(app_env)
    assert c.post("/api/auth/login", json={"username": "khanh", "password": "demo123"}).status_code == 200
