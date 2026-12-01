"""API đăng ký, đăng nhập, bạn bè, nhóm.
Phiên đăng nhập: web dùng cookie httponly; app di động dùng header `Authorization: Bearer <token>`
(token trả về trong trường `token` khi đăng ký hoặc đăng nhập; chính là mã phiên)."""
import os

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response
from pydantic import BaseModel

from . import accounts, limits

router = APIRouter(prefix="/api")
COOKIE = "sid"


def _session_id(cookie_sid: str | None, authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return cookie_sid


def current_user(
    sid: str | None = Cookie(None, alias=COOKIE), authorization: str | None = Header(None)
) -> dict:
    user = accounts.user_by_session(_session_id(sid, authorization))
    if not user:
        raise HTTPException(401, "Cần đăng nhập")
    return user


def _run(fn, *args):
    try:
        return fn(*args)
    except accounts.AccountError as e:
        raise HTTPException(400, str(e)) from e


def _set_cookie(resp: Response, sid: str) -> None:
    resp.set_cookie(
        COOKIE, sid, httponly=True, samesite="lax", max_age=30 * 24 * 3600,
        secure=os.getenv("COOKIE_SECURE") == "1",
    )


class RegisterBody(BaseModel):
    username: str
    display: str
    password: str
    phone: str = ""


class LoginBody(BaseModel):
    username: str
    password: str


class UserBody(BaseModel):
    username: str


class GroupBody(BaseModel):
    name: str
    members: list[str] = []
    icon: str = ""  # linh vật của nhóm: lennao, do, tang2, dangnghe
    auto_remind: bool = True


class GroupPatch(BaseModel):
    name: str | None = None
    icon: str | None = None
    auto_remind: bool | None = None


@router.post("/auth/register")
def register(body: RegisterBody, resp: Response):
    username = _run(accounts.register, body.username, body.display, body.password, body.phone)
    sid = _run(accounts.login, username, body.password)
    _set_cookie(resp, sid)
    return {"username": username, "display": body.display.strip(), "token": sid}


@router.post("/auth/login")
def login(body: LoginBody, resp: Response):
    key = (body.username or "").strip().lower()
    if limits.login_blocked(key):
        raise HTTPException(429, "Sai mật khẩu quá nhiều lần. Thử lại sau ít phút nhé")
    try:
        sid = accounts.login(body.username, body.password)
    except accounts.AccountError as e:
        limits.login_failed(key)
        raise HTTPException(400, str(e)) from e
    limits.login_ok(key)
    _set_cookie(resp, sid)
    return {**accounts.user_by_session(sid), "token": sid}


@router.post("/auth/logout")
def logout(
    resp: Response, sid: str | None = Cookie(None, alias=COOKIE), authorization: str | None = Header(None)
):
    sid = _session_id(sid, authorization)
    if sid:
        accounts.logout(sid)
    resp.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return user


@router.get("/users/search")
def search(q: str = "", user: dict = Depends(current_user)):
    return accounts.search_users(user["username"], q)


@router.get("/friends")
def friends(user: dict = Depends(current_user)):
    return accounts.friends_overview(user["username"])


@router.post("/friends/request")
def friend_request(body: UserBody, user: dict = Depends(current_user)):
    return {"status": _run(accounts.request_friend, user["username"], body.username)}


@router.post("/friends/accept")
def friend_accept(body: UserBody, user: dict = Depends(current_user)):
    _run(accounts.accept_friend, user["username"], body.username)
    return {"status": "accepted"}


@router.post("/friends/remove")
def friend_remove(body: UserBody, user: dict = Depends(current_user)):
    _run(accounts.remove_friend, user["username"], body.username)
    return {"ok": True}


@router.get("/groups")
def groups(user: dict = Depends(current_user)):
    return accounts.list_groups(user["username"])


@router.post("/groups")
def group_create(body: GroupBody, user: dict = Depends(current_user)):
    return _run(accounts.create_group, user["username"], body.name, body.members, body.icon, body.auto_remind)


@router.post("/groups/{gid}/members")
def group_add(gid: str, body: UserBody, user: dict = Depends(current_user)):
    return _run(accounts.add_group_member, user["username"], gid, body.username)


@router.patch("/groups/{gid}")
def group_update(gid: str, body: GroupPatch, user: dict = Depends(current_user)):
    return _run(accounts.update_group, user["username"], gid, body.name, body.icon, body.auto_remind)


@router.post("/groups/{gid}/leave")
def group_leave(gid: str, user: dict = Depends(current_user)):
    _run(accounts.leave_group, user["username"], gid)
    return {"ok": True}
