"""Chain of small classifiers for BANK lines; first match wins.
Never run card-settlement detection on card lines (a merchant can contain an issuer name)."""
import re
from dataclasses import dataclass
from decimal import Decimal

from app.models import CARD_SETTLEMENT, EXPENSE, INCOME, TRANSFER


@dataclass
class Classification:
    kind: str
    by: str
    category: str | None = None
    needs_review: bool = False


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text))


def _squash(text: str) -> str:   # some bank exports lose spaces
    return re.sub(r"[\s'\"״׳\-.]", "", text)


# substring keywords (matched on whitespace-free text) / whole-token keywords
ISSUER_SUBSTR = ["ישראכרט", "פרימיוםאקספרס", "אמריקןאקספרס", "לאומיקארד"]
ISSUER_TOKENS = {"כאל", "מקס", "ויזה"}
FX_SUBSTR = ["מטח"]


class CardSettlement:
    def classify(self, desc, amount):
        if amount < 0 and (any(k in _squash(desc) for k in ISSUER_SUBSTR) or _tokens(desc) & ISSUER_TOKENS):
            return Classification(CARD_SETTLEMENT, "match")


class FxTransfer:
    def classify(self, desc, amount):
        if any(k in _squash(desc) for k in FX_SUBSTR):
            return Classification(TRANSFER, "match", "fx_purchase")


class UserRules:
    def __init__(self, rules: list[tuple[str, str, str | None]] | None = None):
        self.rules = rules or []     # (substring, kind, category)

    def classify(self, desc, amount):
        for sub, kind, cat in self.rules:
            if _squash(sub) in _squash(desc):
                return Classification(kind, "rule", cat)


class SignFallback:
    def classify(self, desc, amount):
        return Classification(EXPENSE if amount < 0 else INCOME, "default", needs_review=True)


def classify_bank_line(desc: str, amount: Decimal, rules: UserRules | None = None) -> Classification:
    for c in (CardSettlement(), FxTransfer(), rules or UserRules(), SignFallback()):
        if (r := c.classify(desc, amount)):
            return r
