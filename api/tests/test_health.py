from sqlite3 import OperationalError

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import main


def test_health_runs_before_database_exists(monkeypatch):
    def connect():
        raise OperationalError("database unavailable")

    engine = create_engine("sqlite://", creator=connect)
    monkeypatch.setattr(main, "create_database_engine", lambda config: engine)
    app = main.create_app()
    assert isinstance(app, FastAPI)
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "unavailable"}
