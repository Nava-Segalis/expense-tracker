"""Pluggable parser interface: one class per institution/layout."""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Protocol


@dataclass
class ParsedLine:
    date: date
    amount: Decimal                  # signed cash flow
    description: str
    purchase_date: date | None = None
    balance_after: Decimal | None = None
    extra: dict = field(default_factory=dict)   # installments, channel, sector hint...


@dataclass
class ParsedSection:
    name: str
    currency: str
    printed_total: Decimal | None
    lines: list[ParsedLine]


@dataclass
class ParsedStatement:
    account_hint: str | None         # e.g. last4
    billing_date: date | None
    sections: list[ParsedSection]


class Parser(Protocol):
    name: str
    def can_parse(self, path: Path) -> bool: ...
    def parse(self, path: Path) -> ParsedStatement: ...


REGISTRY: list[Parser] = []


def register(p: Parser) -> Parser:
    REGISTRY.append(p)
    return p


def find_parser(path: Path) -> Parser | None:
    return next((p for p in REGISTRY if p.can_parse(path)), None)
