"""Synthetic words laid out like an Amex monthly statement (no real data)."""
from datetime import date
from decimal import Decimal as D

import pytest

from app.parsers.amex_glyphs import AMEX
from app.parsers.isracard_statement import UNKNOWN, _merge, decode, parse_pages
from tests.test_isracard_statement import words


def latin(top, x0, *texts):
    out = []
    for t in texts:
        out.append({"text": t, "x0": x0, "x1": x0 + 3 * len(t), "top": top})
        x0 += 3 * len(t) + 2
    return out


def abroad(top, billed, original, sign, *name):
    return [*latin(top, 150, billed), *latin(top, 225, "3.5000"), *latin(top, 332, original),
            *latin(top, 360, sign), *latin(top, 378, *name), *latin(top, 490, "05/08/26"),
            *latin(top + 8, 378, "CITY")]


HEADER = [*words(100, 300, "כרטיס שמסתיים בספרות: 1234"), *words(120, 420, "רכישות בחו\"ל"),
          *words(130, 340, "ב-$")]


def total(top, amount):
    return [*words(top, 420, "סה\"כ חיוב לתאריך 02/11/26"), *latin(top, 150, amount)]


def test_amex_table():
    assert decode("\u0002\u00d4\u010d\u014a\u0193", AMEX, UNKNOWN) == "Aא0.€"


def test_merge_rejoins_split_first_letter():
    split = [{"text": "H", "x0": 377, "x1": 382, "top": 5},
             {"text": "OTEL", "x0": 382, "x1": 398, "top": 5}, *latin(5, 400, "ON")]
    assert [w["text"] for w in _merge(split)] == ["HOTEL", "ON"]


def test_shekel_billed_purchases_abroad_across_pages():
    first = [*HEADER, *abroad(200, "35.00", "10.00", "€", "SOME", "HOTEL/")]
    second = [*words(120, 420, "רכישות בחו\"ל"), *abroad(100, "-7.00", "-2.00", "CHF", "REFUND"),
              *total(140, "28.00")]
    domestic = [*words(300, 360, "עסקות שחויבו / זוכו - בארץ"),
                *words(320, 240, "30.00"), *words(320, 280, "30.00"), *words(320, 380, "חנות"),
                *latin(320, 500, "09/10/26"), *total(340, "30.00")]
    st = parse_pages([first, second + domestic])
    assert (st.account_hint, st.billing_date) == ("1234", date(2026, 11, 2))
    sec = st.sections[0]
    assert (sec.name, sec.currency, sec.printed_total) == ("abroad", "ILS", D("28.00"))
    a, b = sec.lines
    assert (a.description, a.amount, a.purchase_date) == ("SOME HOTEL/", D("-35.00"),
                                                          date(2026, 8, 5))
    assert a.extra == {"original_amount": D("-10.00"), "original_currency": "EUR"}
    assert (b.amount, b.extra["original_amount"]) == (D("7.00"), D("2.00"))


def test_undecodable_merchant_stops_the_import():
    page = [*HEADER, *abroad(200, "35.00", "10.00", "€", "SH" + UNKNOWN), *total(240, "35.00")]
    with pytest.raises(ValueError, match="cannot be decoded"):
        parse_pages([page])
