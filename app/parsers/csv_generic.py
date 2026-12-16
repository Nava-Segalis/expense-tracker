"""Generic CSV. Needs a header row; names are case-insensitive and may be English or Hebrew.
  date | description | amount  (signed)   or   debit + credit columns   [+ optional balance]
Encoding: UTF-8 or Windows-1255. Delimiter: comma, semicolon or tab (auto-detected).
Dates: YYYY-MM-DD, DD/MM/YYYY or DD.MM.YYYY. Rows may be oldest-first or newest-first; they are returned oldest-first.
A separate action column (הפעולה) is joined with the description."""
import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app.parsers.base import ParsedLine, ParsedSection, ParsedStatement, register

ALIASES = {
    "date": ["date", "תאריך", "תאריך פעולה", "תאריך עסקה", "תאריך ערך"],
    "description": ["description", "תיאור", "פעולה", "פרטים", "שם בית העסק", "שם העסק", "תיאור הפעולה"],
    "action": ["הפעולה"],
    "amount": ["amount", "סכום"],
    "debit": ["debit", "חובה", "חיוב"],
    "credit": ["credit", "זכות", "זיכוי"],
    "balance": ["balance", "יתרה", "יתרה בשח"],
}


def _norm(h: str) -> str:
    return re.sub(r"[\"'״׳]", "", h).strip().lower()


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1255"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("cannot decode file: save it as UTF-8 or Windows-1255")


def _date(v: str, row: int) -> date:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(v.strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(f"row {row}: unrecognised date {v!r} (use YYYY-MM-DD, DD/MM/YYYY or DD.MM.YYYY)")


def _num(v: str | None, row: int, col: str) -> Decimal | None:
    v = re.sub(r"[₪\s,]", "", v or "")
    if not v:
        return None
    try:
        return Decimal(v)
    except InvalidOperation:
        raise ValueError(f"row {row}: bad number {v!r} in column '{col}'") from None


def _breaks(lines: list[ParsedLine]) -> int:
    """How many rows do not follow from the previous row's running balance."""
    return sum(1 for a, b in zip(lines, lines[1:])
               if a.balance_after is not None and b.balance_after is not None
               and a.balance_after + b.amount != b.balance_after)


def _newest_first(lines: list[ParsedLine]) -> bool:
    if len(lines) < 2:
        return False
    if lines[0].date != lines[-1].date:
        return lines[0].date > lines[-1].date
    return _breaks(lines[::-1]) < _breaks(lines)  # one day only: the balances decide


class GenericCsv:
    name = "generic_csv"

    def can_parse(self, path: Path) -> bool:
        return path.suffix.lower() == ".csv"

    def parse(self, path: Path) -> ParsedStatement:
        text = _decode(path.read_bytes())
        try:
            delim = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;\t").delimiter
        except (csv.Error, IndexError):
            delim = ","
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        if not rows:
            raise ValueError("empty file")
        headers = [_norm(h) for h in rows[0]]
        col = {}
        for key, names in ALIASES.items():
            for n in names:
                if _norm(n) in headers:
                    col[key] = headers.index(_norm(n))
                    break
        missing = [k for k in ("date", "description")
                   if k not in col and not (k == "description" and "action" in col)]
        if "amount" not in col and not ("debit" in col or "credit" in col):
            missing.append("amount (or debit/credit)")
        if missing:
            raise ValueError(f"missing column(s): {', '.join(missing)}. Found headers: {rows[0]}")

        def cell(r, key):
            i = col.get(key)
            return r[i] if i is not None and i < len(r) else None

        lines = []
        for n, r in enumerate(rows[1:], start=2):
            if not any(c.strip() for c in r):
                continue
            if "amount" in col:
                amount = _num(cell(r, "amount"), n, "amount")
            else:
                amount = (_num(cell(r, "credit"), n, "credit") or Decimal(0)) \
                    - (_num(cell(r, "debit"), n, "debit") or Decimal(0))
            if amount is None:
                raise ValueError(f"row {n}: empty amount")
            lines.append(ParsedLine(date=_date(cell(r, "date") or "", n),
                                    amount=amount,
                                    description=" ".join(filter(None, (
                                        (cell(r, k) or "").strip() for k in ("action", "description")))),
                                    balance_after=_num(cell(r, "balance"), n, "balance")))
        if _newest_first(lines):
            lines.reverse()
        return ParsedStatement(None, None, [ParsedSection("main", "ILS", None, lines)])


register(GenericCsv())
