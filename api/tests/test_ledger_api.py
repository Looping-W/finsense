from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

import main
from finsense_api.accounts import issue_token


@pytest.fixture
def ledger_api(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'ledger.db').as_posix()}")
    monkeypatch.setattr(main, "create_database_engine", lambda config: engine)
    monkeypatch.setenv("JWT_SECRET", "finsense-test-secret-at-least-32-bytes")
    app = main.create_app()
    with engine.begin() as db:
        db.exec_driver_sql("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY, username TEXT, password_hash TEXT,
                role TEXT, status TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.exec_driver_sql("""
            CREATE TABLE categories (
                id INTEGER PRIMARY KEY, name TEXT COLLATE NOCASE NOT NULL, type TEXT NOT NULL,
                user_id INTEGER, is_default INTEGER NOT NULL,
                owner_key INTEGER GENERATED ALWAYS AS (IFNULL(user_id, 0)) STORED,
                UNIQUE (owner_key, type, name)
            )
        """)
        db.exec_driver_sql("""
            CREATE TABLE transactions (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, category_id INTEGER NOT NULL,
                type TEXT NOT NULL, amount DECIMAL(12,2) NOT NULL CHECK (amount > 0),
                trade_date DATE NOT NULL, note TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.exec_driver_sql("""
            CREATE TABLE budgets (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, month CHAR(7) NOT NULL,
                amount DECIMAL(12,2) NOT NULL CHECK (amount > 0), category_id INTEGER,
                category_key INTEGER GENERATED ALWAYS AS (IFNULL(category_id, 0)) STORED,
                UNIQUE (user_id, month, category_key)
            )
        """)
        db.execute(text("""INSERT INTO users (id, username, role, status) VALUES
            (1, 'ledger_a', 'user', 'active'), (2, 'ledger_b', 'user', 'active'),
            (3, 'ledger_admin', 'admin', 'active'), (4, 'ledger_disabled', 'user', 'disabled')
        """))
        db.execute(text("""INSERT INTO categories (id, name, type, user_id, is_default) VALUES
            (1, '餐饮', 'expense', NULL, 1), (2, '生活费', 'income', NULL, 1),
            (3, '用户 A 分类', 'expense', 1, 0), (4, '用户 B 分类', 'expense', 2, 0)
        """))
    with TestClient(app) as client:
        def request(method, path, *, user=1, **kwargs):
            headers = {}
            if user is not None:
                # The role claim is deliberately the same for everyone. The API reads the live role.
                token = issue_token(user, "user", app.state.config)
                headers = {"Authorization": f"Bearer {token}"}
            return client.request(method, f"/api{path}", headers=headers, **kwargs)

        yield request


def test_categories_are_shared_or_owned(ledger_api):
    for user, expected in [(1, {1, 2, 3}), (2, {1, 2, 4})]:
        result = ledger_api("GET", "/categories", user=user)
        assert result.status_code == 200
        assert {row["id"] for row in result.json()["items"]} == expected
        assert set(result.json()["items"][0]) == {"id", "name", "type", "is_default"}
        assert result.json()["items"][0]["is_default"] is True


def test_category_create_rename_delete_and_name_conflicts(ledger_api):
    created = ledger_api("POST", "/categories", json={"name": "  论文资料  ", "type": "expense"})
    assert created.status_code == 201
    category = created.json()
    assert category["name"] == "论文资料" and category["is_default"] is False
    path = f"/categories/{category['id']}"
    for name in ["论文资料", "餐饮"]:
        conflict = ledger_api("POST", "/categories", json={"name": name, "type": "expense"})
        assert conflict.status_code == 409
        assert conflict.json() == {"code": "CATEGORY_NAME_CONFLICT", "error": "此收支类型下已有同名分类"}
    assert ledger_api("POST", "/categories", user=2, json={"name": "论文资料", "type": "expense"}).status_code == 201
    assert ledger_api("POST", "/categories", json={"name": "论文资料", "type": "income"}).status_code == 201
    assert ledger_api("PATCH", path, json={"name": "餐饮"}).status_code == 409
    assert ledger_api("PATCH", path, json={"name": "毕设资料"}).json()["name"] == "毕设资料"
    deleted = ledger_api("DELETE", path)
    assert deleted.status_code == 204 and deleted.content == b""
    assert ledger_api("DELETE", path).status_code == 404


@pytest.mark.parametrize("method,body", [("PATCH", {"json": {"name": "新名称"}}), ("DELETE", {})])
def test_category_write_checks_visibility_and_default_protection(ledger_api, method, body):
    default = ledger_api(method, "/categories/1", **body)
    assert default.status_code == 403
    assert default.json()["code"] == "DEFAULT_CATEGORY_READ_ONLY"
    other = ledger_api(method, "/categories/4", **body)
    missing = ledger_api(method, "/categories/999", **body)
    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json() == {"error": "分类不存在", "code": "CATEGORY_NOT_FOUND"}


@pytest.mark.parametrize("method,path,body", [
    ("GET", "/categories", {}), ("POST", "/categories", {"json": {"name": "自定义", "type": "expense"}}),
    ("PATCH", "/categories/3", {"json": {"name": "自定义"}}), ("DELETE", "/categories/3", {}),
])
def test_categories_require_active_ordinary_account(ledger_api, method, path, body):
    administrator = ledger_api(method, path, user=3, **body)
    assert administrator.status_code == 403
    assert administrator.json()["code"] == "ROLE_FORBIDDEN"
    assert ledger_api(method, path, user=None, **body).status_code == 401
    assert ledger_api(method, path, user=4, **body).status_code == 401


@pytest.mark.parametrize("payload", [
    {"name": "  ", "type": "expense"}, {"name": "长" * 33, "type": "expense"},
    {"name": 1, "type": "expense"}, {"name": "分类", "type": "other"},
    {"name": "分类", "type": "expense", "user_id": 2},
])
def test_invalid_category_request_uses_generic_400(ledger_api, payload):
    result = ledger_api("POST", "/categories", json=payload)
    assert result.status_code == 400
    assert result.json() == {"error": "请求格式不正确"}


def expense(**overrides):
    return {"type": "expense", "category_id": 1, "amount": "18.5", "trade_date": "2024-02-29", **overrides}


def test_transaction_create_edit_and_delete(ledger_api):
    created = ledger_api("POST", "/transactions", json=expense(note="食堂晚餐"))
    assert created.status_code == 201
    row = created.json()
    assert row == {"id": row["id"], "type": "expense", "category_id": 1, "category_name": "餐饮",
                   "amount": "18.50", "trade_date": "2024-02-29", "note": "食堂晚餐"}
    path = f"/transactions/{row['id']}"
    assert ledger_api("GET", "/transactions").json() == {"items": [row], "page": 1, "page_size": 20, "total": 1}
    assert ledger_api("PATCH", path, json={"type": "income"}).json()["code"] == "CATEGORY_TYPE_MISMATCH"
    edited = ledger_api("PATCH", path, json={"type": "income", "category_id": 2, "note": None, "amount": "23"})
    assert edited.status_code == 200
    assert edited.json() == {**row, "type": "income", "category_id": 2, "category_name": "生活费",
                             "note": None, "amount": "23.00"}
    deleted = ledger_api("DELETE", path)
    assert deleted.status_code == 204 and deleted.content == b""
    assert ledger_api("GET", "/transactions").json()["total"] == 0


def test_transaction_reference_and_resource_isolation(ledger_api):
    other = ledger_api("POST", "/transactions", user=2, json=expense(category_id=4)).json()
    assert ledger_api("GET", "/transactions").json()["total"] == 0
    for method, kwargs in [("PATCH", {"json": {"amount": "1"}}), ("DELETE", {})]:
        private = ledger_api(method, f"/transactions/{other['id']}", **kwargs)
        unknown = ledger_api(method, "/transactions/999", **kwargs)
        assert private.status_code == unknown.status_code == 404
        assert private.json() == unknown.json() == {"error": "账目不存在", "code": "TRANSACTION_NOT_FOUND"}
    own = ledger_api("POST", "/transactions", json=expense(category_id=3)).json()
    for category_id in (4, 999):
        for method, path, kwargs in [
            ("POST", "/transactions", {"json": expense(category_id=category_id)}),
            ("PATCH", f"/transactions/{own['id']}", {"json": {"category_id": category_id}}),
            ("GET", "/transactions", {"params": {"category_id": category_id}}),
        ]:
            denied = ledger_api(method, path, **kwargs)
            assert denied.status_code == 404
            assert denied.json() == {"error": "分类不存在", "code": "CATEGORY_NOT_FOUND"}
    wrong_type = ledger_api("POST", "/transactions", json=expense(category_id=2))
    assert wrong_type.status_code == 400 and wrong_type.json()["code"] == "CATEGORY_TYPE_MISMATCH"
    assert ledger_api("GET", "/transactions").json()["items"] == [own]
    assert ledger_api("GET", "/transactions", user=2).json()["items"] == [other]


@pytest.mark.parametrize("method,path,body", [
    ("GET", "/transactions", {}), ("POST", "/transactions", {"json": expense()}),
    ("PATCH", "/transactions/1", {"json": {"amount": "1"}}), ("DELETE", "/transactions/1", {}),
])
def test_transactions_require_active_ordinary_account(ledger_api, method, path, body):
    administrator = ledger_api(method, path, user=3, **body)
    assert administrator.status_code == 403 and administrator.json()["code"] == "ROLE_FORBIDDEN"
    assert ledger_api(method, path, user=None, **body).status_code == 401
    assert ledger_api(method, path, user=4, **body).status_code == 401


@pytest.mark.parametrize("amount", [0, 1.2, "0", "-1", "1.001", "10000000000.00", "1e2", "NaN", "Infinity", "1\n"])
def test_invalid_transaction_amount_uses_generic_400(ledger_api, amount):
    response = ledger_api("POST", "/transactions", json=expense(amount=amount))
    assert response.status_code == 400 and response.json() == {"error": "请求格式不正确"}


def test_transaction_boundaries_and_shanghai_date(ledger_api):
    today = datetime.now(timezone(timedelta(hours=8))).date()
    tomorrow = (today + timedelta(days=1)).isoformat()
    for amount in ["0.01", "9999999999.99"]:
        result = ledger_api("POST", "/transactions", json=expense(amount=amount, trade_date=today.isoformat()))
        assert result.status_code == 201 and result.json()["amount"] == amount
    for overrides in [dict(trade_date=tomorrow), dict(trade_date="2023-02-29"), dict(trade_date="20240229"),
                      dict(note="长" * 201), dict(user_id=2), dict(category_id=True)]:
        assert ledger_api("POST", "/transactions", json=expense(**overrides)).status_code == 400
    for patch in [{}, {"amount": None}, {"trade_date": tomorrow}, {"trade_date": None}, {"category_id": None}]:
        assert ledger_api("PATCH", "/transactions/1", json=patch).status_code == 400


def test_transaction_paging_and_inclusive_filters(ledger_api):
    within_dates = []
    for _ in range(20):
        within_dates.append(ledger_api("POST", "/transactions", json=expense(trade_date="2024-02-29")).json()["id"])
    backfill = ledger_api("POST", "/transactions", json=expense(trade_date="2024-02-28", category_id=3)).json()["id"]
    ledger_api("POST", "/transactions", json=expense(trade_date="2024-02-27", type="income", category_id=2))
    page = ledger_api("GET", "/transactions").json()
    assert page["total"] == 22 and page["page"] == 1 and page["page_size"] == 20
    assert [item["id"] for item in page["items"]] == list(reversed(within_dates))
    second = ledger_api("GET", "/transactions", params={"page": 2}).json()
    assert second["items"][0]["id"] == backfill and len(second["items"]) == 2
    params = {"start_date": "2024-02-28", "end_date": "2024-02-29", "type": "expense"}
    assert ledger_api("GET", "/transactions", params=params).json()["total"] == 21
    by_category = ledger_api("GET", "/transactions", params={**params, "category_id": 3}).json()
    assert [item["id"] for item in by_category["items"]] == [backfill]
    assert ledger_api("GET", "/transactions", params={**params, "page": 9}).json()["items"] == []
    for invalid in [{"page_size": 101}, {"page": 0}, {"start_date": "20240228"},
                    {"start_date": "2024-02-29", "end_date": "2024-02-28"}]:
        assert ledger_api("GET", "/transactions", params=invalid).status_code == 400
