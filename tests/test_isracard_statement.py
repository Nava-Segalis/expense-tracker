"""Synthetic words laid out like Isracard's monthly statement (no real data)."""
from datetime import date
from decimal import Decimal

from bidi.algorithm import get_display

from app.parsers.isracard_statement import decode, parse_pages


def words(top, x0, text):
    """Logical text -> positioned words in visual order, as pdfplumber returns them."""
    out = []
    for w in get_display(text, base_dir="R").split():
        out.append({"text": w, "x0": x0, "x1": x0 + 3 * len(w), "top": top})
        x0 += 3 * len(w) + 2
    return out


def test_decode_glyph_numbers():
    assert decode("\u0222\u021a\u0225\u0227\u029c") == "תר02/"


def test_foreign_and_domestic_sections():
    page = [
        *words(100, 300, "כרטיס שמסתיים בספרות: 1234"),
        *words(200, 420, "רכישות בחו\"ל"),
        *words(210, 170, "ב-$"),
        *words(220, 160, "-5.00"), *words(220, 500, "07/10/26"),
        *words(230, 420, "סה\"כ חיוב לתאריך 09/10/26"), *words(230, 160, "-5.00"),
        *words(300, 360, "עסקות שחויבו / זוכו - בארץ"),
        *words(320, 240, "30.00"), *words(320, 280, "30.00"), *words(320, 315, "מכולת"),
        *words(320, 380, "חנות בדיקה"), *words(320, 500, "09/10/26"),
        *words(340, 420, "סה\"כ חיוב לתאריך 02/11/26"), *words(340, 240, "30.00"),
    ]
    st = parse_pages([page])
    assert (st.account_hint, st.billing_date) == ("1234", date(2026, 11, 2))
    usd, ils = st.sections
    assert (usd.currency, usd.printed_total) == ("USD", Decimal("-5.00"))
    line = ils.lines[0]
    assert (line.description, line.amount, line.extra["sector"]) == (
        "חנות בדיקה", Decimal("-30.00"), "מכולת")
    assert (line.purchase_date, line.date) == (date(2026, 10, 9), date(2026, 11, 2))
