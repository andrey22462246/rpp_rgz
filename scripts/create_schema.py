"""Creates the database schema. Run by the `migrate` service: python -m scripts.create_schema

Idempotent: safe to run on every start. Besides the tables it installs a trigger that
forbids UPDATE and DELETE on appeal_history, so the history stays append-only.
"""

from sqlalchemy import text

from app.db import get_engine
from app.models import Base

APPEND_ONLY_SQL = [
    """
    CREATE OR REPLACE FUNCTION appeal_history_append_only() RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'appeal_history is append-only';
    END;
    $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS appeal_history_no_change ON appeal_history",
    """
    CREATE TRIGGER appeal_history_no_change
    BEFORE UPDATE OR DELETE ON appeal_history
    FOR EACH ROW EXECUTE FUNCTION appeal_history_append_only()
    """,
]


def main() -> None:
    engine = get_engine()
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for statement in APPEND_ONLY_SQL:
            conn.execute(text(statement))
    print("schema ready")


if __name__ == "__main__":
    main()
