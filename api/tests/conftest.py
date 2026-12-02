import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text

from finsense_api.config import load_config, sqlalchemy_database_url


@pytest.fixture
def mysql_migration(monkeypatch):
    if os.getenv("FINSENSE_TEST_MYSQL") != "1":
        pytest.skip("set FINSENSE_TEST_MYSQL=1 to run integration tests against local MySQL")
    settings = load_config()
    if settings.mysql_host not in {"127.0.0.1", "localhost", "::1"}:
        pytest.fail("integration tests require loopback MySQL")

    name = f"finsense_migration_test_{uuid4().hex}"
    server_url = sqlalchemy_database_url(settings).set(database="information_schema")
    server = create_engine(server_url, isolation_level="AUTOCOMMIT")
    with server.connect() as conn:
        conn.execute(text(f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
    engine = create_engine(server_url.set(database=name))
    monkeypatch.setenv("MYSQL_DATABASE", name)
    config = Config(str(Path(__file__).resolve().parents[1] / "migrations" / "alembic.ini"))
    try:
        yield engine, config
    finally:
        engine.dispose()
        with server.connect() as conn:
            conn.execute(text(f"DROP DATABASE `{name}`"))
        server.dispose()
