from datetime import date
from decimal import Decimal as D

from app.dedup import hashes_for_rows, new_row_indexes

ROW = (date(2026, 10, 5), D("330.00"), "Tutor A")


def test_identical_rows_in_one_file_all_survive():
    h = hashes_for_rows(1, [ROW] * 3)
    assert len(set(h)) == 3


def test_reupload_adds_nothing_and_extra_row_adds_one():
    existing = set(hashes_for_rows(1, [ROW] * 3))
    assert new_row_indexes(hashes_for_rows(1, [ROW] * 3), existing) == []
    assert new_row_indexes(hashes_for_rows(1, [ROW] * 4), existing) == [3]


def test_same_merchant_on_two_accounts_does_not_collide():
    assert hashes_for_rows(1, [ROW]) != hashes_for_rows(2, [ROW])
