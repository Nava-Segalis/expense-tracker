"""Match bank debits to card statements by billing date + total (never by period)."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Debit:
    id: int
    account_id: int
    date: date
    amount: Decimal          # positive = amount debited


@dataclass(frozen=True)
class StatementTotal:
    id: int
    billing_date: date
    total: Decimal           # sum of ACTIVE (ILS) sections only
    settles_from_account_id: int | None = None


def match_settlements(debits: list[Debit], statements: list[StatementTotal], window_days: int = 3):
    """Returns (matched {debit_id: statement_id}, ambiguous {debit_id: [statement_ids]},
    waiting [debit_ids with no statement])."""
    matched: dict[int, int] = {}
    ambiguous: dict[int, list[int]] = {}
    waiting: list[int] = []
    taken: set[int] = set()
    for d in sorted(debits, key=lambda x: x.date):
        cands = [
            s for s in statements
            if s.id not in taken
            and s.total == d.amount
            and abs((d.date - s.billing_date).days) <= window_days
            and s.settles_from_account_id in (None, d.account_id)
        ]
        if len(cands) == 1:
            matched[d.id] = cands[0].id
            taken.add(cands[0].id)
        elif cands:
            ambiguous[d.id] = [c.id for c in cands]
        else:
            waiting.append(d.id)
    return matched, ambiguous, waiting
