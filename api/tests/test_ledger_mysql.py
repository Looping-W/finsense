from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import event, text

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
