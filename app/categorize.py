"""Categories. Precedence: manual > user rule > built-in default rule > issuer sector hint.
Built-in defaults are only suggestions; a user rule always overrides them."""
from sqlmodel import Session, select

from app.classify import _squash
from app.models import CARD_SETTLEMENT, EXPENSE, INCOME, TRANSFER, Rule, Transaction

DEFAULT_RULES = [
    ("שופרסל", "Groceries"), ("רמי לוי", "Groceries"), ("יוחננוף", "Groceries"), ("ויקטורי", "Groceries"),
    ("סופר פארם", "Health"), ("סונול", "Fuel"), ("yellow", "Fuel"), ("דלק", "Fuel"),
    ("netflix", "Subscriptions"), ("disney", "Subscriptions"), ("spotify", "Subscriptions"),
    ("google one", "Subscriptions"), ("hot mobile", "Telecom"), ("סלקום", "Telecom"), ("פרטנר", "Telecom"),
    ("ארנונה", "Municipal"), ("כביש 6", "Tolls"), ("דרך ארץ", "Tolls"), ("חניון", "Parking"),
]
SECTOR_MAP = [
    ("מכולת", "Groceries"), ("מזון", "Groceries"), ("מסעדות", "Restaurants"), ("תקשורת", "Telecom"),
    ("רשויות", "Government & municipal"), ("פארמה", "Health"), ("רפואי", "Health"), ("רפואה", "Health"),
    ("הלבשה", "Clothing"), ("אופנה", "Clothing"), ("ריהוט", "Home"), ("כלי בית", "Home"),
    ("תיירות", "Travel"), ("מחשבים", "Electronics"), ("בתי ספר", "Education"), ("צעצועים", "Kids"),
    ("שירותי רכב", "Car"), ("פנאי", "Leisure"), ("דלק", "Fuel"),
]
KINDS = {EXPENSE, INCOME, TRANSFER, CARD_SETTLEMENT}


def _n(t: str) -> str:
    return _squash(t).lower()


def category_for(desc: str, user_rules, sector: str | None = None):
    """-> (kind or None, category or None, classified_by or None)"""
    n = _n(desc)
    for pat, kind, cat in user_rules:
        if _n(pat) in n:
            return kind, cat, "rule"
    for pat, cat in DEFAULT_RULES:
        if _n(pat) in n:
            return None, cat, "default_rule"
    if sector:
        for frag, cat in SECTOR_MAP:
            if frag in sector:
                return None, cat, "sector"
    return None, None, None


def load_rules(s: Session) -> list[tuple[str, str | None, str | None]]:
    return [(r.pattern, r.kind, r.category) for r in s.exec(select(Rule).order_by(Rule.id))]


def apply_rules(s: Session) -> int:
    """Categorise existing uncategorised rows. Never touches manually labelled ones."""
    rules, n = load_rules(s), 0
    for t in s.exec(select(Transaction)):
        if t.category or t.classified_by == "manual" or t.kind not in (EXPENSE, INCOME):
            continue
        kind, cat, by = category_for(t.description, rules)
        if cat or kind:
            t.category, t.kind, t.classified_by = cat, kind or t.kind, by
            t.needs_review = False
            n += 1
    s.commit()
    return n


def label_transaction(s: Session, tx_id: int, category=None, kind=None, beneficiary_id=None,
                      remember=False):
    t = s.get(Transaction, tx_id)
    if not t:
        return None
    if kind is not None and kind not in KINDS:
        raise ValueError(f"kind must be one of {sorted(KINDS)}")
    if category is not None:
        t.category = category
    if kind is not None:
        t.kind = kind
    if beneficiary_id is not None:
        t.beneficiary_id = beneficiary_id
    t.classified_by, t.needs_review = "manual", False
    if remember and (category or kind):
        s.add(Rule(pattern=t.description, kind=kind, category=category))
    s.commit()
    if kind == CARD_SETTLEMENT:
        from app.reconcile import reconcile
        reconcile(s)
    applied = apply_rules(s) if remember else 0
    s.refresh(t)
    return t, applied
