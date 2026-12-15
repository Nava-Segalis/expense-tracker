from datetime import date
from decimal import Decimal as D

from sqlmodel import Session, SQLModel, create_engine, select

from app.models import Person, Transaction


def test_beneficiary_roundtrip():
    e = create_engine("sqlite://")
    SQLModel.metadata.create_all(e)
    with Session(e) as s:
        p = Person(name="Child A")
        s.add(p)
        s.commit()
        s.refresh(p)
        s.add(Transaction(account_id=1, date=date(2026, 10, 5), amount=D("-330.00"),
                          description="Tutor A", category="Education",
                          beneficiary_id=p.id, dedup_hash="h1"))
        s.commit()
        assert s.exec(select(Transaction)).one().beneficiary_id == p.id
