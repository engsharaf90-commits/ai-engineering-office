"""Test configuration: runs against a dedicated PostgreSQL database (DATABASE_URL_TEST)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["DATABASE_URL"] = os.environ.get(
    "DATABASE_URL_TEST", "postgresql+psycopg://aioffice:aioffice@localhost:5432/aioffice_test")
os.environ["AI_ENGINE"] = "disabled"
os.environ["STORAGE_DIR"] = str(ROOT / "storage-test")
os.environ["BOOTSTRAP_CEO_PASSWORD"] = "TestPassword!2026"
os.environ["AGENT_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["SECRET_KEY"] = "test-secret-key-0123456789-abcdefghijklmnop"

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal, engine  # noqa: E402
from app.models import Base  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    with engine.begin() as c:
        c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture(autouse=True)
def _clean(_schema):
    tables = ", ".join(f'"{t.name}"' for t in reversed(Base.metadata.sorted_tables))
    with engine.begin() as c:
        c.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    from app.cli import init

    init()
    from app.orchestration.engine import set_engine

    set_engine(None)
    yield
    set_engine(None)


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


@pytest.fixture
def ceo_headers(client):
    r = client.post("/api/auth/login", json={"email": "ceo@office.local", "password": "TestPassword!2026"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
