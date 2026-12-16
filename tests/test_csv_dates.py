from datetime import date

import pytest

from app.parsers.csv_generic import GenericCsv


@pytest.mark.parametrize("text", ["2025-03-04", "04/03/2025", "04.03.2025", "4.3.2025"])
def test_date_formats(tmp_path, text):
    path = tmp_path / "t.csv"
    path.write_text(f"date,description,amount\n{text},test,-1\n", encoding="utf-8")
    assert GenericCsv().parse(path).sections[0].lines[0].date == date(2025, 3, 4)
