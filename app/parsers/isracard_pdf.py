"""Isracard charges page, printed to PDF from a bank portal.
The text layer is positioned words with Hebrew in visual order, so columns are read by x position."""
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pdfplumber
from bidi.algorithm import get_display

from app.parsers.base import ParsedLine, ParsedSection, ParsedStatement, register

MONTHS = "ינואר|פברואר|מרץ|אפריל|מאי|יוני|יולי|אוגוסט|ספטמבר|אוקטובר|נובמבר|דצמבר"
CURRENCIES = {"בשקלים": "ILS", "בדולר": "USD", "באירו": "EUR"}
TOTAL = re.compile(r"חיובים (בשקלים|בדולר|באירו)")
DATE = re.compile(r"\d\d\.\d\d\.\d{4}")
AMOUNT = re.compile(r"-?[\d,]+\.\d\d-?")
DETAILS_X = 350     # left of this is the free-text details column
MERCHANT_X = 520    # merchant and date columns are right of this


def _visual_lines(words: list[dict]) -> list[list[dict]]:
    lines: list[list[dict]] = []
    for w in sorted(words, key=lambda w: w["top"]):
        if lines and w["top"] - lines[-1][0]["top"] <= 5:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(line, key=lambda w: w["x0"]) for line in lines]


def _text(words: list[dict]) -> str:
    return " ".join(get_display(" ".join(w["text"] for w in line), base_dir="R")
                    for line in _visual_lines(words))


def _amount(text: str) -> Decimal:
    value = Decimal(text.strip("-").replace(",", ""))
    return -value if "-" in text else value


def _row(anchor: dict, words: list[dict], currency: str, billing: date) -> ParsedLine:
    ils = currency == "ILS"
    money = sorted((w for w in words if AMOUNT.fullmatch(w["text"])
                    and (not ils or w["x0"] >= DETAILS_X)), key=lambda w: w["x0"])
    if not money:
        raise ValueError(f"no amount found for the purchase on {anchor['text']}")
    billed = _amount(money[0]["text"])
    original = _amount(money[1]["text"]) if len(money) > 1 else billed
    name = [w for w in words if w is not anchor and w not in money and w["text"] not in "₪$€"
            and (not ils or w["x0"] >= MERCHANT_X)]
    extra = {}
    details = _text([w for w in words if w["x1"] < DETAILS_X]) if ils else ""
    if m := re.search(r"תשלום (\d+) מתוך (\d+)", details):
        extra["installment"] = (int(m[1]), int(m[2]))
    if original != billed:
        extra["original_amount"] = -original
    return ParsedLine(date=billing, amount=-billed, description=_text(name),
                      purchase_date=datetime.strptime(anchor["text"], "%d.%m.%Y").date(),
                      extra=extra)


def parse_pages(pages: list[list[dict]]) -> ParsedStatement:
    """pages: pdfplumber words (text, x0, x1, top) for each page."""
    first = _text(pages[0])
    year = re.search(rf"(?:{MONTHS}) (\d{{4}})", first)
    if not year:
        raise ValueError("could not find the statement month and year")
    card = next((n for line in _visual_lines(pages[0])
                 if re.search(MONTHS, _text(line))
                 for n in re.findall(r"(?<![\d,.])\d{4}(?![\d,.])", _text(line))
                 if n != year[1]), None)
    sections: list[ParsedSection] = []
    billing = None
    for words in pages:
        anchors = [w for w in words if DATE.fullmatch(w["text"]) and w["x0"] > MERCHANT_X]
        rows: list[list[dict]] = [[] for _ in anchors]
        for w in words:
            near = min(range(len(anchors)), default=None,
                       key=lambda i: abs(anchors[i]["top"] - w["top"]))
            if near is not None and abs(anchors[near]["top"] - w["top"]) <= 20:
                rows[near].append(w)
        events = [(a["top"], a, r) for a, r in zip(anchors, rows)]
        for line in _visual_lines(words):
            text = _text(line)
            if TOTAL.search(text):
                events.append((line[0]["top"], None, text))
        for _, anchor, content in sorted(events, key=lambda e: e[0]):
            if anchor is None:
                currency = CURRENCIES[TOTAL.search(content)[1]]
                day = re.search(r"(\d\d)\.(\d\d)(?![.\d])", content)
                total = next(iter(AMOUNT.findall(content.replace(day[0], "") if day else "")), None)
                if not day or not total:
                    raise ValueError("could not read a section total or billing date")
                billing = billing or date(int(year[1]), int(day[2]), int(day[1]))
                sections.append(ParsedSection(currency, currency, _amount(total), []))
            elif not sections:
                raise ValueError("found purchases before any section total")
            else:
                sec = sections[-1]
                sec.lines.append(_row(anchor, content, sec.currency, billing))
    if not sections:
        raise ValueError("no section totals found: is this an Isracard charges printout?")
    return ParsedStatement(card, billing, sections)


class IsracardPdf:
    name = "isracard_pdf"

    def can_parse(self, path: Path) -> bool:
        if path.suffix.lower() != ".pdf":
            return False
        try:
            with pdfplumber.open(path) as pdf:
                return bool(TOTAL.search(_text(pdf.pages[0].extract_words())))
        except Exception:  # not a readable PDF
            return False

    def parse(self, path: Path) -> ParsedStatement:
        with pdfplumber.open(path) as pdf:
            return parse_pages([p.extract_words() for p in pdf.pages])


register(IsracardPdf())
