from decimal import Decimal

import pytest

from app.parsers.csv_generic import GenericCsv

HEADER = "תאריך,הפעולה,חובה,זכות,יתרה בש''ח,תיאור\n"


@pytest.mark.parametrize("second_day", ["02.01.2025", "01.01.2025"])
def test_newest_first_is_reversed(tmp_path, second_day):
    path = tmp_path / "t.csv"
    path.write_text(HEADER + f"{second_day},test fee,10,,90,\n01.01.2025,test pay,,100,100,note\n",
                    encoding="utf-8")
    lines = GenericCsv().parse(path).sections[0].lines
    assert [ln.amount for ln in lines] == [Decimal(100), Decimal(-10)]
    assert [ln.description for ln in lines] == ["test pay note", "test fee"]
