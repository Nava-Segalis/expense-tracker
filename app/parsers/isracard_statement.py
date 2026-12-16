"""Isracard's own monthly statement PDF. Its fonts report glyph numbers instead of characters,
so the text is decoded with a fixed table. Columns are read by x position (points)."""
import re
from datetime import date, datetime
from pathlib import Path

import pdfplumber
from pdfplumber.utils import extract_words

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
DATE_X, MERCHANT_X, SECTOR_X, DETAILS_X = 480, 358, 307, 225


def decode(text: str) -> str:
    return "".join(GLYPHS.get(ord(c), "?") for c in text)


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


def parse_pages(pages: list[list[dict]]) -> ParsedStatement:
    """pages: decoded words (text, x0, x1, top) for each page."""
    sections: list[ParsedSection] = []
    card = billing = None
    foreign = dollars = False
    for words in pages:
        rows: list[list[dict]] = []
        for line in _visual_lines(words):
            text = _text(line)
            dated = any(DATE.fullmatch(w["text"]) and w["x0"] >= DATE_X for w in line)
            if m := re.search(r"בספרות\D*(\d{4})", text):
                card = card or m[1]
            if "רכישות בחו" in text:
                foreign, dollars, rows = True, False, []
            elif "בארץ" in text and "עסקות" in text:
                foreign, rows = False, []
            elif foreign and "$" in text and not dated and not TOTAL.search(text):
                dollars = True
            if TOTAL.search(text):
                day = re.search(DATE, text)
                total = AMOUNT.findall(text)
                if not day or not total:
                    raise ValueError("could not read a section total")
                if foreign and not dollars:
                    raise ValueError("foreign purchases billed in shekels are not supported yet")
                if foreign:  # ignored by the import, so only the billed amounts are needed
                    lines = []
                    for row in rows:
                        money = [w for w in row if AMOUNT.fullmatch(w["text"])]
                        first = min(money, key=lambda w: w["x0"])
                        lines.append(ParsedLine(_day(day[0]), -_amount(first["text"]), "foreign"))
                    currency = "USD"
                else:
                    lines = [_domestic(row) for row in rows]
                    billing, currency = _day(day[0]), "ILS"
                    for ln in lines:
                        ln.date = billing
                sections.append(ParsedSection(currency, currency, _amount(total[0]), lines))
                rows = []
            elif dated:
                rows.append(list(line))
            elif rows and line[0]["top"] - rows[-1][-1]["top"] <= 8:  # wrapped text
                rows[-1] += line
    if not sections or not billing:
        raise ValueError("no domestic section total found in this statement")
    return ParsedStatement(card, billing, sections)


def _pages(path: Path) -> list[list[dict]]:
    with pdfplumber.open(path) as pdf:
        return [extract_words([c | {"text": decode(c["text"])} for c in p.chars])
                for p in pdf.pages]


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
