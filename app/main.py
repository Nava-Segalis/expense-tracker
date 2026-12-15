from fastapi import Depends, FastAPI
from sqlmodel import Session, select

from app.db import get_session, init_db
from app.models import Transaction

app = FastAPI(title="Expense Tracker")


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/transactions")
def transactions(needs_review: bool | None = None, s: Session = Depends(get_session)):
    q = select(Transaction).order_by(Transaction.date.desc())
    if needs_review is not None:
        q = q.where(Transaction.needs_review == needs_review)
    return s.exec(q.limit(500)).all()
