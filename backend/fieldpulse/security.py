"""Passwords (bcrypt) and JWT access/refresh tokens."""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import User

ALGO = "HS256"
bearer = HTTPBearer(auto_error=False)


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def make_token(user: User, kind: str) -> str:
    life = (timedelta(minutes=settings.access_token_minutes) if kind == "access"
            else timedelta(days=settings.refresh_token_days))
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user.id), "role": user.role, "typ": kind, "ver": user.token_version,
               "iat": now, "exp": now + life}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGO)


def decode_token(token: str, kind: str, db: Session) -> User:
    try:
        data = jwt.decode(token, settings.jwt_secret, algorithms=[ALGO])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    if data.get("typ") != kind:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong token type")
    user = db.get(User, int(data["sub"]))
    if not user or not user.active or data.get("ver") != user.token_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User disabled or logged out")
    return user


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    if cred is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not logged in")
    return decode_token(cred.credentials, "access", db)


def require_role(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed for your role")
        return user
    return dep
