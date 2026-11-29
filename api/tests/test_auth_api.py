from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError
from werkzeug.security import generate_password_hash

import main

SECRET = "finsense-test-secret-at-least-32-bytes"
PASSWORD = "ledger-pass"


@pytest.fixture
def auth_api(monkeypatch, tmp_path):
    database_url = f"sqlite:///{(tmp_path / 'auth.db').as_posix()}"
    engine = create_engine(database_url)
    monkeypatch.setattr(main, "create_database_engine", lambda config: engine)
    monkeypatch.setenv("JWT_SECRET", SECRET)
    app = main.create_app()
    # This fixture only exercises authentication. The MySQL migration owns the full schema.
    with engine.begin() as conn:
        conn.execute(text("""
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY,
                    username VARCHAR(32) NOT NULL UNIQUE,
                    password_hash VARCHAR(255) NOT NULL,
                    role VARCHAR(5) NOT NULL,
                    status VARCHAR(8) NOT NULL,
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """))

    with TestClient(app) as client:
        def request(method, path, **kwargs):
            response = client.request(method, path, **kwargs)
            body = response.json() if "application/json" in response.headers.get("content-type", "") else response.content
            return response.status_code, body

        yield request, engine


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


def legacy_token(user_id, role, *, expired=False):
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(user_id), "role": role, "exp": now + timedelta(minutes=-1 if expired else 10)},
        SECRET,
        algorithm="HS256",
    )


def test_registration_login_restore_and_logout(auth_api):
    request, _ = auth_api
    credentials = {"username": "小明", "password": PASSWORD}
    registration = request("POST", "/api/auth/register", json={
        **credentials, "role": "admin", "status": "disabled",
    })
    assert registration == (201, {"id": 1, "username": "小明", "role": "user", "status": "active"})
    assert request("POST", "/api/auth/register", json=credentials) == (409, {"error": "用户名已存在"})

    status, body = request("POST", "/api/auth/login", json=credentials)
    assert status == 200
    assert set(body) == {"user", "access_token"}
    assert body["user"] == registration[1]
    headers = auth_headers(body["access_token"])
    assert request("GET", "/api/auth/me", headers=headers) == (200, body["user"])
    assert request("POST", "/api/auth/logout", headers=headers) == (204, b"")
    assert request("GET", "/api/auth/me") == (401, {"error": "未登录"})


@pytest.mark.parametrize("path", ["/api/auth/register", "/api/auth/login"])
def test_invalid_credentials_use_existing_error_format(auth_api, path):
    request, _ = auth_api
    for malformed in (b"{", b"\xff"):
        assert request("POST", path, content=malformed, headers={"Content-Type": "application/json"}) == (
            400, {"error": "请求格式不正确"},
        )
    assert request("POST", path, json=[]) == (400, {"error": "请求格式不正确"})
    assert request("POST", path, json={"username": 123, "password": PASSWORD}) == (
        400, {"error": "请填写用户名和密码"},
    )
    assert request("POST", path, json={"username": "valid_name"}) == (400, {"error": "请填写用户名和密码"})


def test_existing_admin_and_disabled_account(auth_api):
    request, engine = auth_api
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO users (username, password_hash, role, status) VALUES (:name, :hash, 'admin', 'active')"),
            {"name": "local_admin", "hash": generate_password_hash(PASSWORD)},
        )

    credentials = {"username": "local_admin", "password": PASSWORD}
    status, body = request("POST", "/api/auth/login", json=credentials)
    assert status == 200
    assert body["user"]["role"] == "admin"
    assert request("POST", "/api/auth/login", json={**credentials, "password": "wrong"}) == (
        401, {"error": "用户名或密码错误"},
    )

    token = legacy_token(1, "admin")
    assert request("GET", "/api/auth/me", headers=auth_headers(token)) == (200, body["user"])
    assert request("GET", "/api/auth/me", headers=auth_headers(legacy_token(1, "admin", expired=True))) == (
        401, {"error": "登录已失效"},
    )
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET status = 'disabled' WHERE id = 1"))
    assert request("POST", "/api/auth/login", json=credentials) == (403, {"error": "账号已禁用"})
    assert request("GET", "/api/auth/me", headers=auth_headers(token)) == (401, {"error": "账号不可用"})


def test_service_starts_and_reports_database_failure(auth_api):
    request, engine = auth_api
    assert request("GET", "/api/health") == (200, {"status": "ok", "database": "ok"})

    @event.listens_for(engine, "before_cursor_execute")
    def database_unavailable(*args):
        raise OperationalError(None, None, RuntimeError("database unavailable"))

    assert request("GET", "/api/health") == (200, {"status": "ok", "database": "unavailable"})
    assert request("POST", "/api/auth/login", json={"username": "local_admin", "password": PASSWORD})[0] == 503
