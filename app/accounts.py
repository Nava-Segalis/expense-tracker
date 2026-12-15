from sqlmodel import Session, select

from app.models import Account, Statement, Transaction

KINDS = {"bank", "card"}


class AccountError(ValueError):
    """Invalid request (422)."""


class DuplicateAccount(AccountError):
    """Would create a duplicate (409)."""


def _validate(s: Session, a: Account, others: list[Account]) -> None:
    a.name = (a.name or "").strip()
    if not a.name:
        raise AccountError("name is required")
    if a.kind not in KINDS:
        raise AccountError(f"kind must be one of {sorted(KINDS)}")
    if a.last4 is not None and not (a.last4.isdigit() and len(a.last4) == 4):
        raise AccountError("last4 must be exactly four digits")
    if a.settles_from_account_id is not None:
        target = s.get(Account, a.settles_from_account_id)
        if a.kind != "card" or not target or target.kind != "bank" or target.id == a.id:
            raise AccountError("only a card can settle from an existing bank account")
    for o in others:
        if o.name.lower() == a.name.lower():
            raise DuplicateAccount(f"an account named {o.name!r} already exists (id {o.id})")
        if a.last4 and o.last4 == a.last4 and o.kind == a.kind:
            raise DuplicateAccount(f"{a.kind} ending {a.last4} already exists (id {o.id})")


def create_account(s: Session, a: Account) -> Account:
    a.id = None
    _validate(s, a, list(s.exec(select(Account))))
    s.add(a)
    s.commit()
    s.refresh(a)
    return a


def update_account(s: Session, account_id: int, **fields) -> Account | None:
    a = s.get(Account, account_id)
    if not a:
        return None
    for k, v in fields.items():
        if v is not None:
            setattr(a, k, v)
    _validate(s, a, [o for o in s.exec(select(Account)) if o.id != a.id])
    s.commit()
    s.refresh(a)
    return a


def delete_account(s: Session, account_id: int) -> bool:
    a = s.get(Account, account_id)
    if not a:
        return False
    in_use = (s.exec(select(Transaction).where(Transaction.account_id == a.id)).first()
              or s.exec(select(Statement).where(Statement.account_id == a.id)).first()
              or s.exec(select(Account).where(Account.settles_from_account_id == a.id)).first())
    if in_use:
        raise AccountError("account has statements, transactions or cards linked to it; cannot delete")
    s.delete(a)
    s.commit()
    return True
