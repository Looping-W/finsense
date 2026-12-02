import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Annotated, Literal

import jwt
from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from finsense_api.config import Config
from finsense_api.db import SessionDep
from finsense_api.errors import ApiError
from finsense_api.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)
USERNAME_RE = re.compile(r"[A-Za-z0-9_\u4e00-\u9fff]{2,32}")
REGISTERED_ROLE = "user"


def validate_username(username: object) -> str:
    if not isinstance(username, str):
        raise ApiError(400, "请填写用户名和密码")
    username = username.strip()
    if not USERNAME_RE.fullmatch(username):
        raise ApiError(400, "用户名需要 2–32 位，只能包含字母、数字、下划线或中文")
    return username


def validate_password(password: object) -> str:
    if not isinstance(password, str) or not password:
        raise ApiError(400, "请填写用户名和密码")
    if len(password) > 64:
        raise ApiError(400, "密码最长 64 位")
    return password


def parse_credentials(payload: object) -> tuple[str, str]:
    if not isinstance(payload, dict):
        raise ApiError(400, "请求格式不正确")
    return validate_username(payload.get("username")), validate_password(payload.get("password"))


class Credentials(BaseModel):
    username: str
    password: str

    @model_validator(mode="before")
    @classmethod
    def validate_credentials(cls, payload: object) -> dict[str, str]:
        username, password = parse_credentials(payload)
        return {"username": username, "password": password}


class PublicUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: Literal["user", "admin"]
    status: Literal["active", "disabled"]


class LoginResponse(BaseModel):
    access_token: str
    user: PublicUser


@lru_cache(maxsize=1)
def dummy_hash() -> str:
    return generate_password_hash("finsense-invalid-user")


def signing_key(config: Config) -> str:
    if not config.jwt_secret:
        raise ApiError(500, "服务缺少 JWT_SECRET")
    return config.jwt_secret


def issue_token(user_id: int, role: str, config: Config) -> str:
    expires = datetime.now(timezone.utc) + timedelta(days=config.jwt_expires_days)
    return jwt.encode(
        {"sub": str(user_id), "role": role, "exp": expires},
        signing_key(config),
        algorithm="HS256",
    )


def decode_token(token: str, config: Config) -> dict:
    return jwt.decode(token, signing_key(config), algorithms=["HS256"], options={"require": ["sub", "exp"]})


def current_user(
    request: Request,
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None or not credentials.credentials.strip():
        raise ApiError(401, "未登录")
    try:
        claims = decode_token(credentials.credentials.strip(), request.app.state.config)
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise ApiError(401, "登录已失效") from exc

    user = session.get(User, user_id)
    if user is None or user.status != "active":
        raise ApiError(401, "账号不可用")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def ordinary_user(user: CurrentUser) -> User:
    if user.role != "user":
        raise ApiError(403, "仅普通用户可操作个人账目和分类", "ROLE_FORBIDDEN")
    return user


OrdinaryUser = Annotated[User, Depends(ordinary_user)]


@router.post("/register", status_code=201)
def register(credentials: Credentials, session: SessionDep) -> PublicUser:
    user = User(
        username=credentials.username,
        password_hash=generate_password_hash(credentials.password),
        role=REGISTERED_ROLE,
        status="active",
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        raise ApiError(409, "用户名已存在") from exc
    return PublicUser.model_validate(user)


@router.post("/login")
def login(credentials: Credentials, request: Request, session: SessionDep) -> LoginResponse:
    user = session.scalar(select(User).where(User.username == credentials.username))
    password_hash = user.password_hash if user is not None else dummy_hash()
    password_ok = check_password_hash(password_hash, credentials.password)
    if user is None or not password_ok:
        raise ApiError(401, "用户名或密码错误")
    if user.status != "active":
        raise ApiError(403, "账号已禁用")
    return LoginResponse(
        access_token=issue_token(user.id, user.role, request.app.state.config),
        user=PublicUser.model_validate(user),
    )


@router.post("/logout", status_code=204, dependencies=[Depends(current_user)])
def logout() -> Response:
    return Response(status_code=204)


@router.get("/me")
def me(user: CurrentUser) -> PublicUser:
    return PublicUser.model_validate(user)
