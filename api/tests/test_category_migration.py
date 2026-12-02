import pytest
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError


BASELINE = "b7e4c1a09d32"
OWNER_INDEX_SQL = "ADD UNIQUE KEY uk_categories_owner_type_name (owner_key, type, name)"
OWNER_COLUMN_SQL = "ADD COLUMN owner_key BIGINT UNSIGNED AS (IFNULL(user_id, 0)) STORED"
EXPECTED_DEFAULTS = {
    ("expense", "餐饮"), ("expense", "交通"), ("expense", "学习"),
    ("expense", "购物"), ("expense", "娱乐"), ("expense", "其他"),
    ("income", "生活费"), ("income", "兼职"), ("income", "其他"),
}


def get_categories(engine):
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT id, type, name, user_id, is_default FROM categories ORDER BY id")
        ).all()


def assert_defaults(engine):
    categories = get_categories(engine)
    defaults = [(kind, name) for _, kind, name, owner, default in categories if owner is None and default == 1]
    assert len(defaults) == 9
    assert set(defaults) == EXPECTED_DEFAULTS
    return categories


def add_user(conn):
    conn.execute(text("INSERT INTO users (id, username, password_hash) VALUES (7, 'test-user', 'unused')"))


def add_transaction(conn, category_id):
    conn.execute(
        text("INSERT INTO transactions (user_id, category_id, amount, type, trade_date) "
             "VALUES (7, :id, 18.50, 'expense', '2026-11-29')"),
        {"id": category_id},
    )


def test_blank_database_upgrade_creates_nine_unique_defaults(mysql_migration):
    engine, config = mysql_migration

    command.upgrade(config, "head")

    rows = assert_defaults(engine)
    with engine.connect() as conn:
        assert set(conn.execute(text("SELECT DISTINCT owner_key FROM categories")).scalars()) == {0}
    with pytest.raises(IntegrityError) as error, engine.begin() as conn:
        conn.execute(text("INSERT INTO categories (type, name, is_default) VALUES ('expense', '餐饮 ', 1)"))
    assert error.value.orig.args[0] == 1062
    command.upgrade(config, "head")
    assert get_categories(engine) == rows


@pytest.mark.parametrize("interrupted", [False, True], ids=["baseline", "ddl-already-applied"])
def test_upgrade_and_retry_keep_existing_default_and_references(mysql_migration, interrupted):
    engine, config = mysql_migration
    command.upgrade(config, BASELINE)
    with engine.begin() as conn:
        add_user(conn)
        conn.execute(text("INSERT INTO categories (id, type, name, is_default) VALUES (42, 'expense', '餐饮', 1)"))
        conn.execute(text("INSERT INTO categories (id, type, name, user_id) VALUES (43, 'income', '餐饮', 7)"))
        add_transaction(conn, 42)
        conn.execute(text("INSERT INTO budgets (user_id, `month`, amount, category_id) VALUES (7, '2026-11', 400, 42)"))
        if interrupted:
            conn.execute(text(f"ALTER TABLE categories {OWNER_COLUMN_SQL}, {OWNER_INDEX_SQL}"))

    command.upgrade(config, "head")
    categories = assert_defaults(engine)
    assert (42, "expense", "餐饮", None, 1) in categories
    assert (43, "income", "餐饮", 7, 0) in categories
    with engine.connect() as conn:
        assert conn.execute(text("SELECT owner_key FROM categories WHERE id = 43")).scalar_one() == 7

    command.stamp(config, BASELINE)
    command.upgrade(config, "head")
    assert get_categories(engine) == categories

    command.downgrade(config, BASELINE)
    assert "owner_key" not in {column["name"] for column in inspect(engine).get_columns("categories")}
    assert get_categories(engine) == categories
    with engine.connect() as conn:
        assert conn.execute(text("SELECT category_id FROM transactions")).scalar_one() == 42
        assert conn.execute(text("SELECT category_id FROM budgets")).scalar_one() == 42


@pytest.mark.parametrize(("rows", "message", "ids"), [
    ("(41, 'expense', 'Café', 7, 0), (42, 'expense', 'cafe ', 7, 0)", "唯一键重复", (41, 42)),
    ("(41, 'expense', 'Cafe', NULL, 1), (42, 'expense', 'cafe', NULL, 1)", "唯一键重复", (41, 42)),
    ("(42, 'expense', '餐饮 ', 7, 0)", "预置默认分类重名", (42,)),
    ("(41, 'expense', '运动', NULL, 1), (42, 'expense', '运动 ', 7, 0)", "历史默认分类重名", (42,)),
])
def test_historical_conflicts_abort_without_changes(mysql_migration, rows, message, ids):
    engine, config = mysql_migration
    command.upgrade(config, BASELINE)
    with engine.begin() as conn:
        add_user(conn)
        conn.execute(text(f"INSERT INTO categories (id, type, name, user_id, is_default) VALUES {rows}"))
        add_transaction(conn, 42)
    categories = get_categories(engine)

    with pytest.raises(RuntimeError, match=message) as error:
        command.upgrade(config, "head")

    assert all(str(category_id) in str(error.value) for category_id in ids)
    assert "owner_key" not in {column["name"] for column in inspect(engine).get_columns("categories")}
    assert get_categories(engine) == categories
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == BASELINE
        assert conn.execute(text("SELECT category_id FROM transactions")).scalar_one() == 42


@pytest.mark.parametrize("alter", [
    OWNER_COLUMN_SQL,
    f"ADD COLUMN owner_key BIGINT UNSIGNED AS (IFNULL(user_id, 1)) STORED, {OWNER_INDEX_SQL}",
    f"{OWNER_COLUMN_SQL}, ADD UNIQUE KEY uk_categories_owner_type_name (owner_key, name, type)",
    f"{OWNER_COLUMN_SQL}, ADD UNIQUE KEY uk_categories_owner_type_name (owner_key, type, name(5))",
])
def test_incompatible_interrupted_ddl_is_rejected(mysql_migration, alter):
    engine, config = mysql_migration
    command.upgrade(config, BASELINE)
    with engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE categories {alter}"))

    with pytest.raises(RuntimeError, match="定义不一致"):
        command.upgrade(config, "head")

    assert get_categories(engine) == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == BASELINE
