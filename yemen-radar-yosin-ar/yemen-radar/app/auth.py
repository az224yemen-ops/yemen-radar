"""المصادقة والصلاحيات — جلسات موقّعة مخزّنة في قاعدة البيانات"""
from __future__ import annotations

import datetime as dt
import hashlib
import secrets
from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import SESSION_COOKIE, SESSION_TTL_HOURS
from .db import SessionToken, User, aware, get_db, utcnow, verify_password

ROLE_RANK = {"viewer": 1, "analyst": 2, "editor": 3, "admin": 4}


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(db: Session, user: User, ip: str = "", ua: str = "") -> str:
    token = secrets.token_urlsafe(32)
    db.add(SessionToken(
        token_hash=_hash_token(token), user_id=user.id,
        expires_at=utcnow() + dt.timedelta(hours=SESSION_TTL_HOURS),
        ip=ip[:64], user_agent=ua[:256],
    ))
    user.last_login = utcnow()
    db.commit()
    return token


def get_session_user(db: Session, token: Optional[str]) -> Optional[User]:
    if not token:
        return None
    row = db.scalar(select(SessionToken).where(SessionToken.token_hash == _hash_token(token)))
    if not row:
        return None
    if aware(row.expires_at) < utcnow():
        db.delete(row)
        db.commit()
        return None
    user = db.get(User, row.user_id)
    if not user or not user.active:
        return None
    return user


def current_user_optional(request: Request, db: Session = Depends(get_db)) -> Optional[User]:
    return get_session_user(db, request.cookies.get(SESSION_COOKIE))


def require_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = get_session_user(db, request.cookies.get(SESSION_COOKIE))
    if not user:
        raise HTTPException(status_code=401, detail="يلزم تسجيل الدخول")
    return user


def require_role(min_role: str):
    def _dep(user: User = Depends(require_user)) -> User:
        if ROLE_RANK.get(user.role, 0) < ROLE_RANK.get(min_role, 99):
            raise HTTPException(status_code=403, detail="صلاحيات غير كافية")
        return user
    return _dep


def authenticate(db: Session, username: str, password: str) -> Optional[User]:
    user = db.scalar(select(User).where(User.username == username))
    if not user or not user.active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user
