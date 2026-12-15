from datetime import date
from decimal import Decimal as D

from app.matching import Debit, StatementTotal, match_settlements

BANK = 1


def test_matches_by_total_and_billing_date():
    debits = [Debit(1, BANK, date(2026, 11, 2), D("35189.44")),
              Debit(2, BANK, date(2026, 11, 2), D("988.81")),
              Debit(3, BANK, date(2026, 11, 2), D("8798.49"))]
    stmts = [StatementTotal(10, date(2026, 11, 2), D("23781.59") + D("11407.85")),
             StatementTotal(11, date(2026, 11, 2), D("988.81"))]
    matched, amb, waiting = match_settlements(debits, stmts)
    assert matched == {1: 10, 2: 11}
    assert waiting == [3] and not amb          # statement for 8,798.49 not uploaded yet


def test_same_amount_outside_window_does_not_match():
    d = [Debit(1, BANK, date(2026, 12, 20), D("100.00"))]
    s = [StatementTotal(1, date(2026, 11, 2), D("100.00"))]
    assert match_settlements(d, s)[2] == [1]


def test_two_candidates_is_ambiguous_and_account_link_disambiguates():
    d = [Debit(1, BANK, date(2026, 11, 2), D("50.00"))]
    s = [StatementTotal(1, date(2026, 11, 2), D("50.00")),
         StatementTotal(2, date(2026, 11, 2), D("50.00"))]
    assert match_settlements(d, s)[1] == {1: [1, 2]}
    s[0] = StatementTotal(1, date(2026, 11, 2), D("50.00"), settles_from_account_id=99)
    assert match_settlements(d, s)[0] == {1: 2}
