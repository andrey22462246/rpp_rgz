"""Shared fixtures. Tests run against the PostgreSQL instance from the environment variables."""

import os

os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("POSTGRES_PASSWORD", "testpass")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import get_engine
from app.main import app
from scripts.create_schema import main as create_schema


@pytest.fixture(scope="session", autouse=True)
def schema() -> None:
    create_schema()


@pytest.fixture(autouse=True)
def clean_tables() -> None:
    with get_engine().begin() as conn:
        conn.execute(text("TRUNCATE appeal_history, appeals CASCADE"))


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
