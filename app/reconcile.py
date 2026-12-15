"""Link bank card-settlement debits to card statements (billing date + total)."""
from decimal import Decimal

from sqlmodel import Session, select

from app.matching import Debit, StatementTotal, match_settlements
from app.models import CARD_SETTLEMENT, Account, Section, Statement, Transaction


def reconcile(s: Session) -> int:
    linked_ids = {t.settles_statement_id for t in s.exec(select(Transaction)) if t.settles_statement_id}
    totals = []
    for st in s.exec(select(Statement)):
        if st.billing_date is None or st.id in linked_ids:
            continue
        secs = [x for x in s.exec(select(Section).where(Section.statement_id == st.id))
                if x.status == "active"]
        if not secs:
            continue
        card = s.get(Account, st.account_id)
        totals.append(StatementTotal(st.id, st.billing_date, sum((x.total for x in secs), Decimal("0")),
                                     card.settles_from_account_id))
    open_debits = [t for t in s.exec(select(Transaction))
                   if t.kind == CARD_SETTLEMENT and t.settles_statement_id is None and t.amount < 0]
    matched, _, _ = match_settlements(
        [Debit(t.id, t.account_id, t.date, -t.amount) for t in open_debits], totals)
    by_id = {t.id: t for t in open_debits}
    for debit_id, stmt_id in matched.items():
        by_id[debit_id].settles_statement_id = stmt_id
    s.commit()
    return len(matched)
