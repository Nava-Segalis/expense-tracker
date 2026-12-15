from datetime import date
from decimal import Decimal as D

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.checks import IntegrityError
from app.ingest import import_statement
from app.models import Account, Section, Transaction
from app.parsers.base import ParsedLine, ParsedSection, ParsedStatement, find_parser


@pytest.fixture
def s():
    e = create_engine("sqlite://")
    SQLModel.metadata.create_all(e)
    with Session(e) as sess:
        yield sess


def acct(s, **kw):
    a = Account(**kw)
    s.add(a)
    s.commit()
    s.refresh(a)
    return a


def L(day, amt, desc, bal=None, month=10):
    return ParsedLine(date(2026, month, day), D(amt), desc, balance_after=bal and D(bal))


def card_stmt(total="1010.00", lines=None):
    lines = lines or [L(5, "-330.00", "Tutor A")] * 3 + [L(7, "-20.00", "Cafe")]
    return ParsedStatement("1111", date(2026, 11, 2), [ParsedSection("domestic", "ILS", D(total), lines)])


def test_identical_rows_survive_and_reimport_is_noop(s):
    card = acct(s, name="card", kind="card")
    r = import_statement(s, card, card_stmt())
    assert r.inserted == 4
    assert import_statement(s, card, card_stmt()).duplicate_statement


def test_sum_mismatch_writes_nothing(s):
    card = acct(s, name="card", kind="card")
    with pytest.raises(IntegrityError):
        import_statement(s, card, card_stmt(total="1000.00"))
    assert s.exec(select(Transaction)).all() == []


@pytest.mark.parametrize("bank_first", [True, False])
def test_settlement_links_in_either_upload_order(s, bank_first):
    bank = acct(s, name="bank", kind="bank")
    card = acct(s, name="card", kind="card", settles_from_account_id=bank.id)
    bank_stmt = ParsedStatement(None, None, [ParsedSection("main", "ILS", None, [
        L(2, "-1010.00", "כאל", bal="90.00", month=11)])])
    steps = [lambda: import_statement(s, bank, bank_stmt), lambda: import_statement(s, card, card_stmt())]
    for step in (steps if bank_first else steps[::-1]):
        step()
    debit = s.exec(select(Transaction).where(Transaction.kind == "card_settlement")).one()
    assert debit.settles_statement_id is not None


def test_non_ils_section_is_stored_but_ignored(s):
    card = acct(s, name="card", kind="card")
    parsed = ParsedStatement("1111", date(2026, 11, 2), [
        ParsedSection("domestic", "ILS", D("100.00"), [L(5, "-100.00", "A")]),
        ParsedSection("usd", "USD", D("77.59"), [L(8, "-77.59", "Car rental")])])
    r = import_statement(s, card, parsed)
    assert (r.inserted, r.ignored_sections) == (1, 1)
    assert {x.status for x in s.exec(select(Section))} == {"active", "ignored"}


def test_bank_balance_chain_is_enforced(s):
    bank = acct(s, name="bank", kind="bank")
    bad = ParsedStatement(None, None, [ParsedSection("main", "ILS", None, [
        L(1, "-10.00", "x", bal="90.00"), L(2, "-20.00", "y", bal="80.00")])])
    with pytest.raises(IntegrityError):
        import_statement(s, bank, bad)


def test_generic_csv_parser(tmp_path):
    f = tmp_path / "bank.csv"
    f.write_text("date,description,amount,balance\n2026-10-01,Salary,\"1,000.00\",1000.00\n"
                 "02/10/2026,Coffee,-5.50,994.50\n", encoding="utf-8")
    parsed = find_parser(f).parse(f)
    assert [ln.amount for ln in parsed.sections[0].lines] == [D("1000.00"), D("-5.50")]


def _parse(tmp_path, content, encoding="utf-8"):
    f = tmp_path / "x.csv"
    f.write_bytes(content.encode(encoding))
    return find_parser(f).parse(f).sections[0].lines


def test_csv_hebrew_headers_semicolons_and_debit_credit(tmp_path):
    lines = _parse(tmp_path, 'תאריך;תיאור;חובה;זכות;יתרה\n02/10/2026;קפה;5.50;;994.50\n'
                             '03/10/2026;משכורת;;"1,000.00";1994.50\n')
    assert [ln.amount for ln in lines] == [D("-5.50"), D("1000.00")]
    assert lines[1].balance_after == D("1994.50")


def test_csv_windows_1255_and_uppercase_headers(tmp_path):
    lines = _parse(tmp_path, "Date,Description,Amount\n2026-10-01,קפה,-5\n", encoding="cp1255")
    assert lines[0].description == "קפה"


def test_csv_missing_column_gives_clear_error(tmp_path):
    with pytest.raises(ValueError, match="missing column"):
        _parse(tmp_path, "date,memo,amount\n2026-10-01,x,5\n")
    with pytest.raises(ValueError, match="row 2: bad number"):
        _parse(tmp_path, "date,description,amount\n2026-10-01,x,abc\n")
