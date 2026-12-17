"""Isracard and Amex monthly statement PDFs (same layout). Their fonts report glyph numbers instead
of characters, so the text is decoded with a fixed table per font. Columns are read by x position
(points)."""
import re
from datetime import date, datetime
from pathlib import Path

import pdfplumber
from pdfplumber.utils import extract_words

from app.parsers.amex_glyphs import AMEX
from app.parsers.base import ParsedLine, ParsedSection, ParsedStatement, register
from app.parsers.isracard_pdf import AMOUNT, _amount, _text, _visual_lines

HEBREW = [0x1E7, 0x1EB, 0x1EE, 0x1F0, 0x1F2, 0x1F4, 0x1F7, 0x1F9, 0x1FA, 0x1FC, 0x1FE, 0x202, 0x205,
          0x207, 0x208, 0x20A, 0x20B, 0x20D, 0x20F, 0x210, 0x212, 0x215, 0x216, 0x218, 0x21A, 0x21C,
          0x222]  # alef to tav, final forms included
# Latin capitals seen so far; the rest decode as "?"
LATIN = {0x04: "A", 0x24: "D", 0x2E: "E", 0x40: "F", 0x41: "G", 0x47: "H", 0x5C: "K", 0x5F: "L",
         0x6A: "M", 0x6D: "N", 0x78: "O", 0x94: "R", 0x9C: "S", 0xA5: "T", 0xAC: "U"}
GLYPHS = ({g: chr(0x5D0 + i) for i, g in enumerate(HEBREW)}
          | {0x225 + d: str(d) for d in range(10)} | LATIN
          | {0x03: " ", 0x20: " ", 0x28C: ".", 0x28D: ",", 0x29C: "/", 0x2A6: "(", 0x2A7: ")",
             0x2B2: "-", 0x2CE: '"', 0x2F4: "$"})
DATE = re.compile(r"\d\d/\d\d/\d\d")
TOTAL = re.compile(r"חיוב לתאריך")
DATE_X, MERCHANT_X, SECTOR_X, DETAILS_X = 480, 358, 300, 225
# shekel-billed purchases abroad: original amount and currency, then merchant
ORIGINAL_X, ABROAD_NAME_X, ABROAD_NAME_END = 320, 375, 476
CURRENCY_SIGNS = {"$": "USD", "\u20ac": "EUR", "\u20aa": "ILS"}
RATE = re.compile(r"\d+\.\d{4}")
UNKNOWN = "\u00a4"  # an Amex glyph that is not in the table


def decode(text: str, table: dict = GLYPHS, unknown: str = "?") -> str:
    return "".join(table.get(ord(c), unknown) for c in text)


def _day(text: str) -> date:
    return datetime.strptime(text, "%d/%m/%y").date()


def _domestic(words: list[dict]) -> ParsedLine:
    day = next(w for w in words if DATE.fullmatch(w["text"]))
    money = sorted((w for w in words if AMOUNT.fullmatch(w["text"]) and w["x0"] >= DETAILS_X),
                   key=lambda w: w["x0"])
    if not money:
        raise ValueError(f"no amount found for the purchase on {day['text']}")
    billed, original = _amount(money[0]["text"]), _amount(money[-1]["text"])
    name = [w for w in words if MERCHANT_X <= w["x0"] and w["x1"] < DATE_X - 25 and w not in money]
    sector = [w for w in words if SECTOR_X <= w["x0"] < MERCHANT_X and w not in money]
    extra = {"sector": _text(sector)}
    details = _text([w for w in words if w["x1"] < DETAILS_X])
    if m := re.search(r"תשלום (\d+) מתוך (\d+)", details):
        extra["installment"] = (int(m[1]), int(m[2]))
    if original != billed:
        extra["original_amount"] = -original
    return ParsedLine(date=_day(day["text"]), amount=-billed, description=_text(name),
                      purchase_date=_day(day["text"]), extra=extra)


def _abroad(row: list[dict]) -> ParsedLine:
    """A purchase abroad billed in shekels. Only the first line: below it are city and fee lines."""
    anchor = next(w for w in row if DATE.fullmatch(w["text"]) and w["x0"] >= DATE_X)
    first = sorted((w for w in row if abs(w["top"] - anchor["top"]) <= 4), key=lambda w: w["x0"])
    money = [w for w in first if AMOUNT.fullmatch(w["text"])]
    original = [w for w in money if w["x0"] >= ORIGINAL_X]
    if len(money) < 2 or not original:
        raise ValueError(f"no amount found for the purchase on {anchor['text']}")
    billed = _amount(money[0]["text"])
    sign = next((w["text"] for w in first
                 if ORIGINAL_X <= w["x0"] < ABROAD_NAME_X and w not in money), "")
    currency = CURRENCY_SIGNS.get(sign, sign)
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError(f"unknown currency for the purchase on {anchor['text']}")
    words = [w for w in first if w["x0"] >= ABROAD_NAME_X and w["x1"] <= ABROAD_NAME_END]
    name = " ".join(w["text"] for w in words)  # Latin names are already in reading order
    if re.search("[\u05d0-\u05ea]", name):
        name = _text(words)
    extra = {}
    if currency != "ILS":
        extra = {"original_amount": -_amount(original[-1]["text"]), "original_currency": currency}
    return ParsedLine(date=_day(anchor["text"]), amount=-billed, description=name,
                      purchase_date=_day(anchor["text"]), extra=extra)


def parse_pages(pages: list[list[dict]]) -> ParsedStatement:
    """pages: decoded words (text, x0, x1, top) for each page."""
    sections: list[ParsedSection] = []
    card = billing = None
    foreign = dollars = False
    rows: list[list[dict]] = []  # of the current section, which may span pages
    for words in pages:
        on_page = len(rows)
        for line in _visual_lines(words):
            text = _text(line)
            dated = any(DATE.fullmatch(w["text"]) and w["x0"] >= DATE_X for w in line)
            if m := re.search(r"בספרות\D*(\d{4})", text):
                card = card or m[1]
            if "רכישות בחו" in text:
                foreign = True  # repeated on every page of the section
            elif "בארץ" in text and "עסקות" in text:
                foreign = False
            elif foreign and "$" in text and not dated and not TOTAL.search(text):
                dollars = True
            if TOTAL.search(text):
                day = re.search(DATE, text)
                total = AMOUNT.findall(text)
                if not day or not total:
                    raise ValueError("could not read a section total")
                shekels = foreign and any(
                    w["text"] == "\u20aa" or RATE.fullmatch(w["text"]) for r in rows for w in r)
                name = "ILS"
                if shekels:
                    lines = [_abroad(row) for row in rows]
                    billing, currency, name = _day(day[0]), "ILS", "abroad"
                    for ln in lines:
                        ln.date = billing
                elif foreign:
                    if not dollars:
                        raise ValueError("could not tell the currency of the purchases abroad")  # ignored by the import, so only the billed amounts are needed
                    lines = []
                    for row in rows:
                        money = [w for w in row if AMOUNT.fullmatch(w["text"])]
                        first = min(money, key=lambda w: w["x0"])
                        lines.append(ParsedLine(_day(day[0]), -_amount(first["text"]), "foreign"))
                    currency = name = "USD"
                else:
                    lines = [_domestic(row) for row in rows]
                    billing, currency = _day(day[0]), "ILS"
                    for ln in lines:
                        ln.date = billing
                if any(UNKNOWN in ln.description for ln in lines):
                    raise ValueError("a merchant name has a character that cannot be decoded")
                sections.append(ParsedSection(name, currency, _amount(total[0]), lines))
                rows, on_page = [], 0
            elif dated:
                rows.append(list(line))
            elif len(rows) > on_page and line[0]["top"] - rows[-1][-1]["top"] <= 8:  # wrapped text
                rows[-1] += line
    if not sections or not billing:
        raise ValueError("no domestic section total found in this statement")
    return ParsedStatement(card, billing, sections)


def _merge(words: list[dict]) -> list[dict]:
    """Rejoin words split with no gap between them (Amex splits off a first Latin letter)."""
    out: list[dict] = []
    for line in _visual_lines(words):
        for i, w in enumerate(line):
            if i and -0.5 <= w["x0"] - out[-1]["x1"] < 0.5:
                out[-1] = out[-1] | {"text": out[-1]["text"] + w["text"], "x1": w["x1"]}
            else:
                out.append(w)
    return out


def _pages(path: Path) -> list[list[dict]]:
    """Decode with the Isracard table, or with the Amex one if that finds no total."""
    with pdfplumber.open(path) as pdf:
        chars = [p.chars for p in pdf.pages]
    pages = [extract_words([c | {"text": decode(c["text"])} for c in page]) for page in chars]
    if any(TOTAL.search(_text(page)) for page in pages):
        return pages
    # only the Assistant font carries statement text; the others are adverts
    return [_merge(extract_words([c | {"text": decode(c["text"], AMEX, UNKNOWN)}
                                  for c in page if "Assistant" in c["fontname"]]))
            for page in chars]


class IsracardStatement:
    name = "isracard_statement"

    def can_parse(self, path: Path) -> bool:
        if path.suffix.lower() != ".pdf":
            return False
        try:
            return any(TOTAL.search(_text(page)) for page in _pages(path))
        except Exception:  # not a readable PDF
            return False

    def parse(self, path: Path) -> ParsedStatement:
        return parse_pages(_pages(path))


register(IsracardStatement())
