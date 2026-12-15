from decimal import Decimal as D

import pytest

from app.checks import IntegrityError, check_balance_chain, check_section_sum


def test_section_sum_ok_and_mismatch():
    lines = [D("10.00"), D("144.62"), D("330.00"), D("330.00"), D("330.00"),
             D("60.00"), D("120.00"), D("79.00"), D("241.60"), D("5.00")]
    check_section_sum(lines, D("1650.22"))
    with pytest.raises(IntegrityError):
        check_section_sum(lines[:-1], D("1650.22"))      # a dropped row is caught


def test_balance_chain_newest_first_file_after_sorting():
    rows = [(D("500"), D("1500")), (D("-200"), D("1300"))]
    check_balance_chain(D("1000"), rows)
    with pytest.raises(IntegrityError):
        check_balance_chain(D("1000"), [(D("500"), D("1400"))])
