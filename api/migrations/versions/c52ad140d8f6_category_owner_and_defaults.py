"""按归属和收支类型约束分类名称，并初始化预置分类。

Revision ID: c52ad140d8f6
Revises: b7e4c1a09d32
"""

from alembic import op
from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

revision = "c52ad140d8f6"
down_revision = "b7e4c1a09d32"
branch_labels = None
depends_on = None

EXPENSE_DEFAULTS = ("餐饮", "交通", "学习", "购物", "娱乐", "其他")
INCOME_DEFAULTS = ("生活费", "兼职", "其他")


def _check_existing_names(connection: Connection) -> None:
    duplicate_ids = connection.execute(text("""
        SELECT id
        FROM (
            SELECT id, COUNT(*) OVER (PARTITION BY IFNULL(user_id, 0), type, name) AS scope_count
            FROM categories
        ) AS scopes
        WHERE scope_count > 1
        ORDER BY id
    """)).scalars().all()
    reserved_ids = connection.execute(
        text("""
            SELECT id FROM categories
            WHERE is_default = 0
              AND ((type = 'expense' AND name IN :expenses) OR (type = 'income' AND name IN :incomes))
            ORDER BY id
        """).bindparams(bindparam("expenses", expanding=True), bindparam("incomes", expanding=True)),
        {"expenses": EXPENSE_DEFAULTS, "incomes": INCOME_DEFAULTS},
    ).scalars().all()
    shared_name_ids = connection.execute(text("""
        SELECT custom.id FROM categories AS custom
        WHERE custom.is_default = 0 AND EXISTS (
            SELECT 1 FROM categories AS shared
            WHERE shared.is_default = 1 AND shared.type = custom.type AND shared.name = custom.name
        )
        ORDER BY custom.id
    """)).scalars().all()
    conflicts = []
    if duplicate_ids:
        conflicts.append(f"唯一键重复，分类 ID {duplicate_ids}")
    if reserved_ids:
        conflicts.append(f"与预置默认分类重名，分类 ID {reserved_ids}")
    if shared_name_ids:
        conflicts.append(f"与历史默认分类重名，分类 ID {shared_name_ids}")
    if conflicts:
        raise RuntimeError("分类迁移已中止。" + "；".join(conflicts))


def _has_owner_key(connection: Connection) -> bool:
    column = connection.execute(text("""
        SELECT column_type, generation_expression, extra, is_nullable
        FROM information_schema.columns
        WHERE table_schema = DATABASE() AND table_name = 'categories' AND column_name = 'owner_key'
    """)).one_or_none()
    index = connection.execute(text("""
        SELECT column_name, non_unique, sub_part, collation, index_type, is_visible
        FROM information_schema.statistics
        WHERE table_schema = DATABASE() AND table_name = 'categories'
          AND index_name = 'uk_categories_owner_type_name'
        ORDER BY seq_in_index
    """)).all()
    if column is None and not index:
        return False

    # MySQL returns the normalized expression with quoted identifiers.
    expected_index = [(name, 0, None, "A", "BTREE", "YES") for name in ("owner_key", "type", "name")]
    if column is not None:
        column_type, expression, extra, nullable = column
        expression = "".join(expression.lower().replace("`", "").split())
        if (
            column_type == "bigint unsigned"
            and expression == "ifnull(user_id,0)"
            and extra == "STORED GENERATED"
            and nullable == "YES"
            and index == expected_index
        ):
            return True
    raise RuntimeError("分类迁移已中止。现有 owner_key 或 uk_categories_owner_type_name 定义不一致")


def upgrade() -> None:
    if op.get_context().as_sql:
        raise RuntimeError("分类迁移需要连接 MySQL 检查历史分类和表结构")

    connection = op.get_bind()
    _check_existing_names(connection)
    if not _has_owner_key(connection):
        op.execute("""
            ALTER TABLE categories
                ADD COLUMN owner_key BIGINT UNSIGNED AS (IFNULL(user_id, 0)) STORED,
                ADD UNIQUE KEY uk_categories_owner_type_name (owner_key, type, name)
        """)
    connection.execute(
        text("""
            INSERT INTO categories (name, type, user_id, is_default)
            VALUES (:name, :type, NULL, 1)
            ON DUPLICATE KEY UPDATE id = id
        """),
        [
            {"name": name, "type": kind}
            for kind, names in (("expense", EXPENSE_DEFAULTS), ("income", INCOME_DEFAULTS))
            for name in names
        ],
    )


def downgrade() -> None:
    op.execute("""
        ALTER TABLE categories
            DROP INDEX uk_categories_owner_type_name,
            DROP COLUMN owner_key
    """)
