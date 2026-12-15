"""Data model. Sign convention: Transaction.amount is cash-flow signed
(negative = money out, positive = money in) for every account type."""
from datetime import date
from decimal import Decimal

from sqlmodel import Field, SQLModel

# Transaction.kind values
EXPENSE, INCOME, TRANSFER, CARD_SETTLEMENT = "expense", "income", "transfer", "card_settlement"


class Person(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str


class Account(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    kind: str                                   # bank | card
    currency: str = "ILS"
    last4: str | None = None
    settles_from_account_id: int | None = Field(default=None, foreign_key="account.id")


class Statement(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="account.id")
    billing_date: date | None = None
    source_file: str | None = None


class Section(SQLModel, table=True):
    """A statement part with its own printed subtotal (e.g. domestic / foreign)."""
    id: int | None = Field(default=None, primary_key=True)
    statement_id: int = Field(foreign_key="statement.id")
    name: str
    currency: str = "ILS"
    total: Decimal
    status: str = "active"                      # active | ignored
    ignore_reason: str | None = None            # e.g. non_ils_section


class Document(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    doc_type: str = "receipt"
    number: str
    vendor: str
    issue_date: date
    total: Decimal
    payment_last4: str | None = None


class DocumentLine(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    document_id: int = Field(foreign_key="document.id")
    description: str
    amount: Decimal
    category: str | None = None
    beneficiary_id: int | None = Field(default=None, foreign_key="person.id")


class Transaction(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="account.id")
    statement_id: int | None = Field(default=None, foreign_key="statement.id")
    section_id: int | None = Field(default=None, foreign_key="section.id")
    date: date                                   # booking / charge date
    purchase_date: date | None = None
    amount: Decimal
    currency: str = "ILS"
    description: str
    kind: str = EXPENSE
    category: str | None = None
    beneficiary_id: int | None = Field(default=None, foreign_key="person.id")  # null = household
    document_id: int | None = Field(default=None, foreign_key="document.id")
    settles_statement_id: int | None = Field(default=None, foreign_key="statement.id")
    original_amount: Decimal | None = None
    original_currency: str | None = None
    installment_no: int | None = None
    installment_total: int | None = None
    classified_by: str = "default"               # rule | match | manual | default
    needs_review: bool = False
    dedup_hash: str = Field(index=True, unique=True)


class Rule(SQLModel, table=True):
    """User rule: if the (normalised) description contains `pattern`, set kind/category."""
    id: int | None = Field(default=None, primary_key=True)
    pattern: str
    kind: str | None = None
    category: str | None = None
