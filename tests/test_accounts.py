from datetime import date
from decimal import Decimal as D

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.accounts import AccountError, DuplicateAccount, create_account, delete_account
from app.models import Account, Transaction


@pytest.fixture
def s():
    e = create_engine("sqlite://")
    SQLModel.metadata.create_all(e)
    with Session(e) as sess:
        yield sess


def test_duplicate_name_or_card_digits_rejected(s):
    bank = create_account(s, Account(name="Main", kind="bank"))
    create_account(s, Account(name="Amex", kind="card", last4="9433", settles_from_account_id=bank.id))
    with pytest.raises(DuplicateAccount):
        create_account(s, Account(name=" main ", kind="bank"))
    with pytest.raises(DuplicateAccount):
        create_account(s, Account(name="Other", kind="card", last4="9433"))


def test_validation(s):
    bank = create_account(s, Account(name="Main", kind="bank"))
    for bad in (Account(name="x", kind="Bank"), Account(name="", kind="bank"),
                Account(name="y", kind="card", last4="12"),
                Account(name="z", kind="bank", settles_from_account_id=bank.id),
                Account(name="w", kind="card", settles_from_account_id=999)):
        with pytest.raises(AccountError):
            create_account(s, bad)


def test_delete_blocked_when_in_use(s):
    bank = create_account(s, Account(name="Main", kind="bank"))
    card = create_account(s, Account(name="C", kind="card", settles_from_account_id=bank.id))
    with pytest.raises(AccountError):
        delete_account(s, bank.id)                       # a card settles from it
    s.add(Transaction(account_id=card.id, date=date(2026, 10, 1), amount=D("-1"), description="x",
                      dedup_hash="h"))
    s.commit()
    with pytest.raises(AccountError):
        delete_account(s, card.id)                       # has transactions
