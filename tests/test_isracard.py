"""Synthetic words laid out like the Isracard printout (no real data)."""
from datetime import date
from decimal import Decimal

from bidi.algorithm import get_display

from app.parsers.isracard_pdf import parse_pages


def words(top, x0, text):
    """Logical text -> positioned words in visual order, as pdfplumber returns them."""
    out = []
    for w in get_display(text, base_dir="R").split():
        out.append({"text": w, "x0": x0, "x1": x0 + 6 * len(w), "top": top})
        x0 += 6 * len(w) + 3
    return out


def test_sections_installments_and_wrapped_names():
    page = [
        *words(100, 400, "1234 נובמבר 2026"),
        *words(200, 200, "סה״כ חיובים בשקלים (02.11) : 35.00 ₪"),
        *words(294, 570, "חנות"), *words(300, 660, "05.10.2026"), *words(306, 570, "בדיקה"),
        *words(300, 390, "10.00"), *words(300, 480, "10.00"),
        *words(350, 560, "קורס"), *words(350, 660, "26.10.2026"),
        *words(350, 390, "25.00"), *words(350, 475, "100.00"),
        *words(343, 240, "תשלום 1 מתוך 4"),
        *words(400, 180, "סה״כ חיובים בדולר (02.11) : 7.50 $"),
        *words(450, 660, "08.10.2026"), *words(450, 530, "TEST CAR"),
        *words(450, 290, "7.50"), *words(450, 420, "6.00"),
    ]
    st = parse_pages([page])
    assert (st.account_hint, st.billing_date) == ("1234", date(2026, 11, 2))
    ils, usd = st.sections
    assert [ln.description for ln in ils.lines] == ["חנות בדיקה", "קורס"]
    assert sum(ln.amount for ln in ils.lines) == -ils.printed_total
    assert ils.lines[1].extra == {"installment": (1, 4), "original_amount": Decimal("-100.00")}
    assert ils.lines[1].purchase_date == date(2026, 10, 26)
    assert (usd.currency, usd.lines[0].amount) == ("USD", Decimal("-7.50"))
