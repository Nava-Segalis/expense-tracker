import os

from sqlmodel import Session, SQLModel, create_engine

engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///tracker.db"))


def init_db() -> None:
    from app import models  # noqa: F401  (register tables)
    SQLModel.metadata.create_all(engine)


def get_session():
    with Session(engine) as s:
        yield s
