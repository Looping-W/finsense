from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError, OperationalError

import main
from finsense_api.accounts import issue_token


WAIT = 10


@pytest.fixture
def mysql_ledger(mysql_migration, monkeypatch):
    engine, migration = mysql_migration
    command.upgrade(migration, "head")
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO users (id, username, password_hash) VALUES
                (7, 'ledger-a', 'unused'), (8, 'ledger-b', 'unused')
        """))

    monkeypatch.setenv("JWT_SECRET", "finsense-test-secret-at-least-32-bytes")
    monkeypatch.setattr(main, "create_database_engine", lambda config: engine)
    app = main.create_app()

    errors = []

    @event.listens_for(engine, "handle_error")
    def record_database_error(context):
        errors.append(context.original_exception.args[0])

    with TestClient(app) as client:
        def request(method, path, *, user=7, **kwargs):
            token = issue_token(user, "user", app.state.config)
            return client.request(method, f"/api{path}", headers={"Authorization": f"Bearer {token}"}, **kwargs)

        yield engine, request, errors


def add_category(request, name="午饭", kind="expense"):
    response = request("POST", "/categories", json={"type": kind, "name": name})
    assert response.status_code == 201
    return response.json()["id"]


def expense(category_id):
    return {"type": "expense", "category_id": category_id, "amount": "18.50", "trade_date": "2024-02-29"}


BUDGET_MONTH = "/budgets?month=2024-02"


def test_dashboard_groups_history_across_years_in_mysql(mysql_ledger):
    _, request, _ = mysql_ledger
    category = add_category(request)
    other_category = add_category(lambda method, path, **kwargs: request(method, path, user=8, **kwargs), "另一位用户")
    for user, category_id, day, amount in [
        (7, category, "2023-12-31", "40"),
        (7, category, "2024-01-01", "80"),
        (7, category, "2024-02-01", "90"),
        (8, other_category, "2023-12-31", "200"),
        (8, other_category, "2024-02-29", "500"),
    ]:
        entry = {**expense(category_id), "trade_date": day, "amount": amount}
        assert request("POST", "/transactions", user=user, json=entry).status_code == 201

    response = request("GET", "/stats/month?month=2024-02")

    assert response.status_code == 200
    stats = response.json()
    assert [(point["month"], point["expense"]) for point in stats["trend"][-3:]] == [
        ("2023-12", "40.00"), ("2024-01", "80.00"), ("2024-02", "90.00"),
    ]
    assert stats["mom"] == {"expense_change": "10.00", "expense_change_pct": "12.50"}
    assert request("GET", "/stats/month?month=2024-02", user=8).json()["expense"] == "500.00"


def save_budget(request, version, total, categories=(), *, user=7):
    return request("PUT", BUDGET_MONTH, user=user, json={
        "version": version, "total": total,
        "categories": [{"category_id": category, "amount": amount} for category, amount in categories],
    })


def test_budget_first_saves_with_the_same_version_cannot_overwrite_each_other(mysql_ledger):
    engine, request, _ = mysql_ledger
    first_category = add_category(request)
    second_category = add_category(request, "交通分配")
    version = request("GET", BUDGET_MONTH).json()["version"]
    first_has_written, second_is_locking, release_first = Event(), Event(), Event()

    @event.listens_for(engine, "after_cursor_execute")
    def pause_first_budget_write(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO budgets") and not first_has_written.is_set():
            first_has_written.set()
            assert release_first.wait(WAIT)

    @event.listens_for(engine, "before_cursor_execute")
    def observe_second_lock(conn, cursor, statement, parameters, context, executemany):
        if "FOR UPDATE" in statement and "FROM users" in statement and first_has_written.is_set():
            second_is_locking.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(save_budget, request, version, "150", [(first_category, "100")])
        try:
            assert first_has_written.wait(WAIT)
            second = pool.submit(save_budget, request, version, "300", [(second_category, "120")])
            assert second_is_locking.wait(WAIT)
            assert request("GET", BUDGET_MONTH).json()["version"] == version
        finally:
            release_first.set()
        saved = first.result(WAIT)
        rejected = second.result(WAIT)

    assert saved.status_code == 200
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "BUDGET_VERSION_CONFLICT"
    assert request("GET", BUDGET_MONTH).json() == saved.json()
    assert request("GET", BUDGET_MONTH, user=8).json()["version"] == version


def test_budget_rollback_preserves_original_rows_after_flush(mysql_ledger):
    engine, request, _ = mysql_ledger
    old_category = add_category(request)
    new_category = add_category(request, "交通预算")
    version = request("GET", BUDGET_MONTH).json()["version"]
    initial = save_budget(request, version, "150", [(old_category, "40")]).json()
    failure_triggered = Event()

    @event.listens_for(engine, "before_cursor_execute")
    def fail_spending_read(conn, cursor, statement, parameters, context, executemany):
        if not failure_triggered.is_set() and "sum(transactions.amount)" in statement.lower():
            failure_triggered.set()
            data = conn.execute(text("SELECT category_id, amount FROM budgets WHERE user_id = 7")).all()
            assert {(row[0], str(row[1])) for row in data} == {(None, "200.00"), (new_category, "30.00")}
            raise OperationalError(statement, parameters, RuntimeError("forced failure after flush"))

    failed = save_budget(request, initial["version"], "200", [(new_category, "30")])

    assert failure_triggered.is_set()
    assert failed.status_code == 503
    assert request("GET", BUDGET_MONTH).json() == initial


def test_different_users_can_save_their_first_budget_concurrently(mysql_ledger):
    engine, request, _ = mysql_ledger
    shared = next(row["id"] for row in request("GET", "/categories").json()["items"] if row["type"] == "expense")
    version = request("GET", BUDGET_MONTH).json()["version"]
    both_read = Barrier(2)

    @event.listens_for(engine, "after_cursor_execute")
    def synchronize_reads(conn, cursor, statement, parameters, context, executemany):
        if "FROM budgets LEFT OUTER JOIN categories" in statement:
            both_read.wait(WAIT)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(save_budget, request, version, "80", [(shared, "20")])
        second = pool.submit(save_budget, request, version, "100", [(shared, "30")], user=8)
        responses = [first.result(WAIT), second.result(WAIT)]

    assert [response.status_code for response in responses] == [200, 200]
    assert [response.json()["categories"][0]["amount"] for response in responses] == ["20.00", "30.00"]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM budgets WHERE category_id = :id"), {"id": shared}).scalar() == 2


def test_budget_category_deleted_after_version_read_makes_the_whole_save_fail(mysql_ledger):
    engine, request, _ = mysql_ledger
    category = add_category(request)
    version = request("GET", BUDGET_MONTH).json()["version"]
    before_category_read, release_save = Event(), Event()

    @event.listens_for(engine, "after_cursor_execute")
    def pause_after_budget_read(conn, cursor, statement, parameters, context, executemany):
        if "FROM budgets" in statement and not before_category_read.is_set():
            before_category_read.set()
            assert release_save.wait(WAIT)

    with ThreadPoolExecutor(max_workers=1) as pool:
        saving = pool.submit(save_budget, request, version, "80", [(category, "20")])
        try:
            assert before_category_read.wait(WAIT)
            assert request("DELETE", f"/categories/{category}").status_code == 204
        finally:
            release_save.set()
        failed = saving.result(WAIT)

    assert failed.status_code == 404
    assert failed.json()["code"] == "CATEGORY_NOT_FOUND"
    assert request("GET", BUDGET_MONTH).json()["version"] == version


def test_budget_commit_protects_category_from_concurrent_delete(mysql_ledger):
    engine, request, _ = mysql_ledger
    category = add_category(request)
    version = request("GET", BUDGET_MONTH).json()["version"]
    budget_written, delete_locking, release_save = Event(), Event(), Event()

    @event.listens_for(engine, "after_cursor_execute")
    def pause_after_write(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO budgets") and not budget_written.is_set():
            budget_written.set()
            assert release_save.wait(WAIT)

    @event.listens_for(engine, "before_cursor_execute")
    def observe_delete_lock(conn, cursor, statement, parameters, context, executemany):
        if "FROM categories" in statement and "FOR UPDATE" in statement:
            delete_locking.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        saving = pool.submit(save_budget, request, version, "80", [(category, "20")])
        try:
            assert budget_written.wait(WAIT)
            deleting = pool.submit(request, "DELETE", f"/categories/{category}")
            assert delete_locking.wait(WAIT)
        finally:
            release_save.set()
        saved = saving.result(WAIT)
        deleted = deleting.result(WAIT)

    assert saved.status_code == 200
    assert deleted.status_code == 409
    assert deleted.json()["code"] == "CATEGORY_IN_USE"
    assert request("GET", BUDGET_MONTH).json() == saved.json()


@pytest.mark.parametrize("new_role,new_status,expected", [
    ("admin", "active", 403), ("user", "disabled", 401),
])
def test_budget_write_rechecks_account_changed_after_authentication(mysql_ledger, new_role, new_status, expected):
    engine, request, _ = mysql_ledger
    version = request("GET", BUDGET_MONTH).json()["version"]
    authenticated, release_save = Event(), Event()

    @event.listens_for(engine, "after_cursor_execute")
    def pause_after_auth_read(conn, cursor, statement, parameters, context, executemany):
        if "FROM users" in statement and "FOR UPDATE" not in statement and not authenticated.is_set():
            authenticated.set()
            assert release_save.wait(WAIT)

    with ThreadPoolExecutor(max_workers=1) as pool:
        saving = pool.submit(save_budget, request, version, "80")
        try:
            assert authenticated.wait(WAIT)
            with engine.begin() as conn:
                conn.execute(text("UPDATE users SET role = :role, status = :status WHERE id = 7"),
                             {"role": new_role, "status": new_status})
        finally:
            release_save.set()
        response = saving.result(WAIT)

    assert response.status_code == expected
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT COUNT(*) FROM budgets WHERE user_id = 7")) == 0


@pytest.mark.parametrize("category_id", [None, 1])
def test_budget_unique_key_rejects_duplicate_scope_in_mysql(mysql_ledger, category_id):
    engine, request, _ = mysql_ledger
    if category_id is not None:
        category_id = add_category(request)
    insert = text("INSERT INTO budgets (user_id, `month`, amount, category_id) VALUES (:user, :month, 20, :category)")
    original = {"user": 7, "month": "2024-02", "category": category_id}
    with engine.begin() as conn:
        conn.execute(insert, original)
        with pytest.raises(IntegrityError) as invalid:
            conn.execute(insert, original)
        assert invalid.value.orig.args[0] == 1062
        assert "uk_budgets_scope" in str(invalid.value.orig)
        conn.execute(insert, {**original, "user": 8} if category_id is None else {**original, "month": "2024-03"})


@pytest.mark.parametrize("reference", ["transactions", "budgets"])
def test_delete_category_rejects_committed_references(mysql_ledger, reference):
    engine, request, errors = mysql_ledger
    category_id = add_category(request)
    if reference == "transactions":
        assert request("POST", "/transactions", json=expense(category_id)).status_code == 201
    else:
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO budgets (user_id, `month`, amount, category_id) VALUES (7, '2024-02', 120, :id)"),
                {"id": category_id},
            )

    response = request("DELETE", f"/categories/{category_id}")

    assert response.status_code == 409 and response.json()["code"] == "CATEGORY_IN_USE"
    assert errors == [1451]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT id FROM categories WHERE id = :id"), {"id": category_id}).scalar() == category_id
        assert conn.execute(text(f"SELECT category_id FROM {reference}")).scalar_one() == category_id


def test_delete_after_validation_rejects_pending_transaction_insert(mysql_ledger):
    engine, request, errors = mysql_ledger
    category_id = add_category(request)
    before_insert, category_deleted = Event(), Event()

    @event.listens_for(engine, "before_cursor_execute")
    def pause_before_transaction_insert(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO transactions"):
            before_insert.set()
            assert category_deleted.wait(WAIT)

    with ThreadPoolExecutor(max_workers=1) as workers:
        saving = workers.submit(request, "POST", "/transactions", json=expense(category_id))
        try:
            assert before_insert.wait(WAIT)
            assert request("DELETE", f"/categories/{category_id}").status_code == 204
        finally:
            category_deleted.set()
        rejected = saving.result(timeout=WAIT)

    assert rejected.status_code == 404 and rejected.json()["code"] == "CATEGORY_NOT_FOUND"
    assert errors == [1452]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT id FROM categories WHERE id = :id"), {"id": category_id}).scalar() is None
        assert conn.execute(text("SELECT COUNT(*) FROM transactions")).scalar_one() == 0


def test_pending_transaction_insert_protects_category_from_concurrent_delete(mysql_ledger):
    engine, request, errors = mysql_ledger
    category_id = add_category(request)
    inserted, locking_category = Event(), Event()

    @event.listens_for(engine, "after_cursor_execute")
    def pause_before_transaction_commit(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO transactions"):
            inserted.set()
            assert locking_category.wait(WAIT)

    @event.listens_for(engine, "before_cursor_execute")
    def observe_delete_lock(conn, cursor, statement, parameters, context, executemany):
        if "\nFROM categories" in statement and statement.endswith("FOR UPDATE"):
            locking_category.set()

    with ThreadPoolExecutor(max_workers=2) as workers:
        saving = workers.submit(request, "POST", "/transactions", json=expense(category_id))
        try:
            assert inserted.wait(WAIT)
            deleting = workers.submit(request, "DELETE", f"/categories/{category_id}")
            rejected = deleting.result(timeout=WAIT)
        finally:
            locking_category.set()
        created = saving.result(timeout=WAIT)

    assert created.status_code == 201 and created.json()["category_id"] == category_id
    assert rejected.status_code == 409 and rejected.json()["code"] == "CATEGORY_IN_USE"
    assert errors == [1451]
    with engine.connect() as conn:
        assert conn.execute(text("""
            SELECT t.category_id, c.id FROM transactions AS t LEFT JOIN categories AS c ON t.category_id = c.id
        """)).one() == (category_id, category_id)


def test_category_name_conflicts_respect_owner_type_and_mysql_collation(mysql_ledger):
    _, request, errors = mysql_ledger
    add_category(request, "Café")

    for name in ("CAFE", "餐饮"):
        duplicate = request("POST", "/categories", json={"type": "expense", "name": name})
        assert duplicate.status_code == 409 and duplicate.json()["code"] == "CATEGORY_NAME_CONFLICT"
    assert request("POST", "/categories", user=8, json={"type": "expense", "name": "CAFE"}).status_code == 201
    assert request("POST", "/categories", json={"type": "income", "name": "CAFE"}).status_code == 201
    assert errors == []


def test_concurrent_category_creation_uses_mysql_collation_and_unique_key(mysql_ledger):
    engine, request, errors = mysql_ledger
    ready_to_insert = Barrier(2, timeout=WAIT)

    @event.listens_for(engine, "before_cursor_execute")
    def synchronize_category_inserts(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO categories"):
            ready_to_insert.wait()

    with ThreadPoolExecutor(max_workers=2) as workers:
        attempts = [
            workers.submit(request, "POST", "/categories", json={"type": "expense", "name": name})
            for name in ("Café", "cafe")
        ]
        responses = [attempt.result(timeout=WAIT) for attempt in attempts]

    created, rejected = sorted(responses, key=lambda response: response.status_code)
    assert created.status_code == 201 and created.json()["name"] in {"Café", "cafe"}
    assert rejected.status_code == 409 and rejected.json()["code"] == "CATEGORY_NAME_CONFLICT"
    assert errors == [1062]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT name FROM categories WHERE user_id = 7")).scalar_one() == created.json()["name"]


def test_concurrent_patch_validates_the_latest_locked_type_and_category(mysql_ledger):
    engine, request, errors = mysql_ledger
    lunch = add_category(request, "午饭")
    travel = add_category(request, "车票")
    income = add_category(request, "奖金", "income")
    created = request("POST", "/transactions", json=expense(lunch))
    assert created.status_code == 201
    path = f"/transactions/{created.json()['id']}"
    updated, reading = Event(), Event()

    @event.listens_for(engine, "after_cursor_execute")
    def pause_after_type_change(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE transactions"):
            updated.set()
            assert reading.wait(WAIT)
        elif updated.is_set() and "\nFROM transactions" in statement:
            # An unlocked read can complete against the old row while the update is uncommitted.
            reading.set()

    @event.listens_for(engine, "before_cursor_execute")
    def observe_second_patch_read(conn, cursor, statement, parameters, context, executemany):
        if updated.is_set() and "\nFROM transactions" in statement and statement.endswith("FOR UPDATE"):
            reading.set()

    with ThreadPoolExecutor(max_workers=2) as workers:
        changing_type = workers.submit(request, "PATCH", path, json={"type": "income", "category_id": income})
        try:
            assert updated.wait(WAIT)
            changing_category = workers.submit(request, "PATCH", path, json={"category_id": travel})
            rejected = changing_category.result(timeout=WAIT)
        finally:
            reading.set()
        edited = changing_type.result(timeout=WAIT)

    assert edited.status_code == 200
    assert rejected.status_code == 400 and rejected.json()["code"] == "CATEGORY_TYPE_MISMATCH"
    assert errors == []
    with engine.connect() as conn:
        assert conn.execute(text("""
            SELECT t.type, t.category_id, c.type FROM transactions AS t JOIN categories AS c ON t.category_id = c.id
        """)).one() == ("income", income, "income")


def test_patch_reads_a_category_created_after_authentication_snapshot(mysql_ledger):
    engine, request, errors = mysql_ledger
    engine.update_execution_options(isolation_level="REPEATABLE READ")
    lunch = add_category(request)
    created = request("POST", "/transactions", json=expense(lunch))
    assert created.status_code == 201
    transaction_id = created.json()["id"]
    path = f"/transactions/{transaction_id}"
    snapshot_started, category_moved = Event(), Event()

    @event.listens_for(engine, "after_cursor_execute")
    def pause_after_authentication(conn, cursor, statement, parameters, context, executemany):
        if "\nFROM users" in statement and not snapshot_started.is_set():
            snapshot_started.set()
            assert category_moved.wait(WAIT)

    with ThreadPoolExecutor(max_workers=1) as workers:
        editing_note = workers.submit(request, "PATCH", path, json={"note": "带回宿舍"})
        try:
            assert snapshot_started.wait(WAIT)
            takeout = add_category(request, "外带")
            moved = request("PATCH", path, json={"category_id": takeout})
            assert moved.status_code == 200
        finally:
            category_moved.set()
        edited = editing_note.result(timeout=WAIT)

    assert edited.status_code == 200, edited.json()
    assert edited.json()["category_id"] == takeout
    assert edited.json()["note"] == "带回宿舍"
    assert errors == []
    with engine.connect() as conn:
        assert conn.execute(
            text("SELECT category_id, note FROM transactions WHERE id = :id"), {"id": transaction_id},
        ).one() == (takeout, "带回宿舍")
