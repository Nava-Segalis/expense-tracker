import logging
import os

from sqlmodel import Session, SQLModel, create_engine, text

engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///tracker.db"))

# Backstop for the app-level checks in app/accounts.py (also covers databases created earlier)
INDEXES = [
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_account_name ON account (lower(name))",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_account_card ON account (kind, last4) WHERE last4 IS NOT NULL",
]


def init_db() -> None:
    from app import models  # noqa: F401  (register tables)
    SQLModel.metadata.create_all(engine)
    for stmt in INDEXES:
        try:
            with engine.begin() as c:
                c.execute(text(stmt))
        except Exception as e:  # existing duplicates block the index; delete them, then restart
            logging.warning("could not create unique index (duplicate accounts?): %s", e)


def get_session():
    with Session(engine) as s:
        yield s
