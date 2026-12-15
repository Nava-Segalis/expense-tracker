"""Dedup that keeps legitimately identical rows (three 330.00 lessons on one day)
but ignores re-uploaded overlapping statements: the Nth identical row in a file
gets index N, so re-importing only adds rows whose (key, N) is new."""
import hashlib
from collections import Counter
from datetime import date
from decimal import Decimal


def row_hash(account_id: int, d: date, amount: Decimal, description: str, n: int) -> str:
    key = f"{account_id}|{d.isoformat()}|{Decimal(amount):.2f}|{description.strip()}|{n}"
    return hashlib.sha256(key.encode()).hexdigest()


def hashes_for_rows(account_id: int, rows: list[tuple[date, Decimal, str]]) -> list[str]:
    seen: Counter = Counter()
    out = []
    for d, amount, desc in rows:
        k = (d, Decimal(amount), desc.strip())
        out.append(row_hash(account_id, d, amount, desc, seen[k]))
        seen[k] += 1
    return out


def new_row_indexes(hashes: list[str], existing: set[str]) -> list[int]:
    return [i for i, h in enumerate(hashes) if h not in existing]
