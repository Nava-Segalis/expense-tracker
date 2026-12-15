"""Hard integrity gates: nothing is saved if these fail."""
from decimal import Decimal


class IntegrityError(ValueError):
    pass


def check_section_sum(amounts: list[Decimal], printed_total: Decimal, label: str = "section") -> None:
    got = sum(amounts, Decimal("0"))
    if got != printed_total:
        raise IntegrityError(f"{label}: lines sum to {got}, printed total is {printed_total}")


def check_balance_chain(opening: Decimal, rows: list[tuple[Decimal, Decimal | None]]) -> None:
    """rows = (signed amount, balance after row or None), in chronological order."""
    bal = opening
    for i, (amount, balance_after) in enumerate(rows):
        bal += amount
        if balance_after is not None and bal != balance_after:
            raise IntegrityError(f"row {i}: running balance {bal} != statement balance {balance_after}")
