from datetime import date
from decimal import Decimal as D

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.categorize import apply_rules, label_transaction
from app.ingest import import_statement
from app.models import Account, Rule, Transaction
from app.parsers.base import ParsedLine, ParsedSection, ParsedStatement


@pytest.fixture
def s():
    e = create_engine("sqlite://")
    SQLModel.metadata.create_all(e)
    with Session(e) as sess:
        yield sess


def account(s, kind="bank"):
    a = Account(name=kind, kind=kind)
    s.add(a)
    s.commit()
    s.refresh(a)
    return a


def bank_import(s, *descs):
    a = account(s)
    lines = [ParsedLine(date(2026, 10, 1 + i), D("-10.00"), d) for i, d in enumerate(descs)]
    import_statement(s, a, ParsedStatement(None, None, [ParsedSection("main", "ILS", None, lines)]))
    return {t.description: t for t in s.exec(select(Transaction))}


def test_default_rule_categorises_bank_expense(s):
    t = bank_import(s, "שופרסל שלי")["שופרסל שלי"]
    assert (t.kind, t.category, t.classified_by, t.needs_review) == ("expense", "Groceries", "default_rule", False)


def test_user_rule_beats_default(s):
    s.add(Rule(pattern="שופרסל", category="Household"))
    s.commit()
    assert bank_import(s, "שופרסל שלי")["שופרסל שלי"].category == "Household"


def test_card_line_uses_issuer_sector_as_last_resort(s):
    card = account(s, "card")
    ln = ParsedLine(date(2026, 10, 5), D("-29.00"), "Some cafe", extra={"sector": "מסעדות/קפה"})
    import_statement(s, card, ParsedStatement("1", date(2026, 11, 2),
                     [ParsedSection("d", "ILS", D("29.00"), [ln])]))
    assert s.exec(select(Transaction)).one().category == "Restaurants"


def test_label_once_with_remember_categorises_the_rest_but_not_manual(s):
    rows = bank_import(s, "Tutor A", "Tutor A ", "Other")   # second has a trailing space
    first = rows["Tutor A"]
    _, applied = label_transaction(s, first.id, category="Education", remember=True)
    assert applied == 1
    other = [t for t in s.exec(select(Transaction)) if t.description.strip() == "Tutor A" and t.id != first.id][0]
    assert other.category == "Education" and other.classified_by == "rule"
    manual = label_transaction(s, rows["Other"].id, category="Misc")[0]
    s.add(Rule(pattern="Other", category="Different"))
    s.commit()
    apply_rules(s)
    s.refresh(manual)
    assert manual.category == "Misc"                          # manual is never overwritten


def test_invalid_kind_rejected(s):
    t = next(iter(bank_import(s, "x").values()))
    with pytest.raises(ValueError):
        label_transaction(s, t.id, kind="bogus")
