"""Turn a ParsedStatement into saved transactions. Validate first, write after:
a failed integrity check leaves the database untouched."""
from dataclasses import dataclass

from sqlmodel import Session, select

from app.checks import check_balance_chain, check_section_sum
from app.categorize import category_for, load_rules
from app.classify import UserRules, classify_bank_line
from app.dedup import hashes_for_rows
from app.models import EXPENSE, INCOME, Account, Section, Statement, Transaction
from app.parsers.base import ParsedStatement
from app.reconcile import reconcile


@dataclass
class ImportResult:
    inserted: int = 0
    skipped: int = 0
    ignored_sections: int = 0
    linked_settlements: int = 0
    duplicate_statement: bool = False


def _validate(account: Account, parsed: ParsedStatement) -> None:
    for sec in parsed.sections:
        if sec.printed_total is not None:
            # card lines are negative cash flow; printed totals are positive
            check_section_sum([-ln.amount for ln in sec.lines], sec.printed_total, sec.name)
        if account.kind == "bank" and sec.lines and sec.lines[0].balance_after is not None:
            first = sec.lines[0]
            check_balance_chain(first.balance_after - first.amount,
                                [(ln.amount, ln.balance_after) for ln in sec.lines])


def import_statement(s: Session, account: Account, parsed: ParsedStatement,
                     source_file: str | None = None) -> ImportResult:
    if account.last4 and parsed.account_hint and account.last4 != parsed.account_hint:
        raise ValueError(f"this statement is for card {parsed.account_hint}, "
                         f"not the chosen account ({account.last4})")
    _validate(account, parsed)
    res = ImportResult()
    if account.kind == "card" and parsed.billing_date:
        same = s.exec(select(Statement).where(Statement.account_id == account.id,
                                              Statement.billing_date == parsed.billing_date)).first()
        if same:
            res.duplicate_statement = True
            return res

    stmt = Statement(account_id=account.id, billing_date=parsed.billing_date, source_file=source_file)
    s.add(stmt)
    s.flush()

    pairs = []
    for sec in parsed.sections:
        ignored = sec.currency != "ILS"
        row = Section(statement_id=stmt.id, name=sec.name, currency=sec.currency,
                      total=sec.printed_total if sec.printed_total is not None
                      else -sum((ln.amount for ln in sec.lines), start=0),
                      status="ignored" if ignored else "active",
                      ignore_reason="non_ils_section" if ignored else None)
        s.add(row)
        s.flush()
        if ignored:
            res.ignored_sections += 1
            continue
        pairs += [(row, ln) for ln in sec.lines]

    user_rules = load_rules(s)
    hashes = hashes_for_rows(account.id, [(ln.date, ln.amount, ln.description) for _, ln in pairs])
    existing = set(s.exec(select(Transaction.dedup_hash).where(Transaction.account_id == account.id)))
    for (sec, ln), h in zip(pairs, hashes):
        if h in existing:
            res.skipped += 1
            continue
        sector = ln.extra.get("sector")
        if account.kind == "bank":
            c = classify_bank_line(ln.description, ln.amount, UserRules(user_rules))
            kind, cat, by, review = c.kind, c.category, c.by, c.needs_review
            if cat is None and kind in (EXPENSE, INCOME):
                _, cat2, by2 = category_for(ln.description, [], sector)
                if cat2:
                    cat, by, review = cat2, by2, False
        else:
            k, cat, by = category_for(ln.description, user_rules, sector)
            kind, by, review = k or EXPENSE, by or "default", False
        no, of = ln.extra.get("installment", (None, None))
        s.add(Transaction(account_id=account.id, statement_id=stmt.id, section_id=sec.id,
                          date=ln.date, purchase_date=ln.purchase_date or ln.date,
                          amount=ln.amount, description=ln.description, kind=kind, category=cat,
                          classified_by=by, needs_review=review,
                          installment_no=no, installment_total=of,
                          original_amount=ln.extra.get("original_amount"),
                          original_currency=ln.extra.get("original_currency"), dedup_hash=h))
        res.inserted += 1
    s.commit()
    res.linked_settlements = reconcile(s)
    return res
