"""Database connection settings read from environment variables."""

import os
from urllib.parse import quote_plus


def database_url() -> str:
    user = os.environ.get("DB_USER", "app")
    password = quote_plus(os.environ.get("POSTGRES_PASSWORD", ""))
    host = os.environ.get("DB_HOST", "localhost")
    name = os.environ.get("DB_NAME", "appeals")
    return f"postgresql+psycopg://{user}:{password}@{host}:5432/{name}"
