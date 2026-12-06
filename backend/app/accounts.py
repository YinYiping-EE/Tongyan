import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from argon2.low_level import Type
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .ai_usage import account_usage
from .db import db_session, row

router = APIRouter(prefix="/auth")
PREFIX = "/tongyan/api/v1"
ORIGIN = os.environ["APP_ORIGIN"].rstrip("/")
KEY = os.environ["JWT_SECRET"]
if len(KEY) < 32:
    raise RuntimeError("JWT_SECRET requires at least 32 characters")
REUSABLE_INVITE_SHA256 = os.environ.get("TONGYAN_REUSABLE_INVITE_SHA256", "")
if REUSABLE_INVITE_SHA256 and not re.fullmatch(r"[0-9a-f]{64}", REUSABLE_INVITE_SHA256):
    raise RuntimeError("TONGYAN_REUSABLE_INVITE_SHA256 must be a lowercase SHA-256 digest")
hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)
dummy_hash = hasher.hash(secrets.token_hex(20))
Username = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_]{6,24}$")]
Password = Annotated[str, Field(min_length=8, max_length=64, repr=False)]

class Credentials(BaseModel):
    username: Username
    password: Password

class Registration(Credentials):
    invite_code: str = Field(min_length=8, max_length=128)


class PasswordChange(BaseModel):
    current_password: Password
    new_password: Password


def check_password_policy(password):
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise HTTPException(422, "密码须包含字母和数字")


def record_failed_password(db, user, now):
    count = 1 if user.locked_until else user.failures + 1
    db.execute(text("UPDATE users SET failures=:c,locked_until=:t WHERE id=:id"),
               dict(c=count, t=now + timedelta(minutes=10) if count >= 5 else None, id=user.id))
    db.commit()


def code_digest(code):
    return hashlib.sha256(code.encode()).hexdigest()

@router.post("/register", status_code=201)
def register(data: Registration, db: Session = Depends(db_session)):
    check_password_policy(data.password)
    digest = code_digest(data.invite_code)
    reusable = REUSABLE_INVITE_SHA256 and hmac.compare_digest(REUSABLE_INVITE_SHA256, digest)
    if not reusable and not row(db, """UPDATE signup_codes SET used_at=now()
        WHERE digest=:d AND used_at IS NULL RETURNING digest""", d=digest):
        raise HTTPException(400, "邀请码无效或已使用")
    try:
        user = row(db, "INSERT INTO users(username,password_hash) VALUES (:n,:p) RETURNING id,username",
                   n=data.username.lower(), p=hasher.hash(data.password))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "账号名已使用")
    return dict(user)

@router.post("/login")
def login(data: Credentials, response: Response, db: Session = Depends(db_session)):
    now = datetime.now(timezone.utc)
    user = row(db, "SELECT * FROM users WHERE username=:n FOR UPDATE", n=data.username.lower())
    try:
        valid = hasher.verify(user["password_hash"] if user else dummy_hash, data.password)
    except VerifyMismatchError:
        valid = False
    if user and (user.suspended_at or (user.locked_until and user.locked_until > now)):
        raise HTTPException(401, "登录失败，请稍后重试")
    if not user or not valid:
        if user:
            record_failed_password(db, user, now)
        raise HTTPException(401, "登录失败，请稍后重试")
    sid, csrf, expiry = str(uuid4()), secrets.token_urlsafe(24), now + timedelta(hours=1)
    db.execute(text("UPDATE users SET failures=0,locked_until=NULL WHERE id=:id"), {"id":user.id})
    db.execute(text("INSERT INTO sessions VALUES (:s,:u,:e)"), dict(s=sid,u=user.id,e=expiry))
    db.commit()
    token = jwt.encode(dict(sid=sid, csrf=csrf, exp=expiry), KEY, algorithm="HS256")
    response.set_cookie("tongyan_session", token, httponly=True, secure=ORIGIN.startswith("https://"),
                        samesite="strict", max_age=3600, path=PREFIX)
    return dict(username=user.username, csrf=csrf, is_admin=user.is_admin)

def identity(request: Request, db: Session = Depends(db_session)):
    try:
        claims = jwt.decode(request.cookies.get("tongyan_session",""), KEY, algorithms=["HS256"],
                            options={"require":["exp","sid","csrf"]})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "请先登录")
    user = row(db, """SELECT u.id,u.username,u.is_admin FROM sessions s JOIN users u ON u.id=s.user_id
        WHERE s.id=:s AND s.expires_at>now() AND u.suspended_at IS NULL""", s=claims["sid"])
    if not user:
        raise HTTPException(401, "会话已结束")
    if request.method not in {"GET","HEAD"} and not hmac.compare_digest(
            request.headers.get("x-csrf-token","").encode(), claims["csrf"].encode()):
        raise HTTPException(403, "操作校验失败，请刷新")
    return dict(user, sid=claims["sid"], csrf=claims["csrf"])

@router.get("/me")
def me(user=Depends(identity)):
    return {k:user[k] for k in ("username","csrf","is_admin")}


@router.get("/ai-quota")
def ai_quota(user=Depends(identity), db: Session=Depends(db_session)):
    return account_usage(db, user["id"])

@router.post("/password", status_code=204)
def change_password(data: PasswordChange, response: Response, user=Depends(identity), db: Session=Depends(db_session)):
    check_password_policy(data.new_password)
    account = row(db, """SELECT id,password_hash,failures,locked_until FROM users
        WHERE id=:id AND suspended_at IS NULL FOR UPDATE""", id=user["id"])
    # Login and password changes share the account lock. Recheck the session after acquiring it.
    if not account or not row(db, """SELECT id FROM sessions
        WHERE id=:sid AND user_id=:id AND expires_at>statement_timestamp()""", sid=user["sid"], id=account.id):
        raise HTTPException(401, "会话已结束")
    now = datetime.now(timezone.utc)
    if account.locked_until and account.locked_until > now:
        raise HTTPException(429, "尝试次数过多，请稍后再试")
    try:
        hasher.verify(account.password_hash, data.current_password)
    except VerifyMismatchError:
        record_failed_password(db, account, now)
        raise HTTPException(400, "当前密码不正确")
    db.execute(text("UPDATE users SET password_hash=:hash,failures=0,locked_until=NULL WHERE id=:id"),
               {"hash": hasher.hash(data.new_password), "id": account.id})
    db.execute(text("DELETE FROM sessions WHERE user_id=:id"), {"id": account.id})
    db.commit()
    response.delete_cookie("tongyan_session", path=PREFIX)


@router.post("/logout", status_code=204)
def logout(response: Response, user=Depends(identity), db: Session=Depends(db_session)):
    db.execute(text("DELETE FROM sessions WHERE id=:s"), {"s":user["sid"]})
    db.commit()
    response.delete_cookie("tongyan_session", path=PREFIX)
