from decimal import Decimal as D

from app.classify import UserRules, classify_bank_line


def kind(desc, amt, rules=None):
    return classify_bank_line(desc, D(amt), rules)


def test_card_settlements():
    assert kind("ישראכרט בע'מ- 0000", "-10").kind == "card_settlement"
    assert kind("פרימיום אקספרס", "-10").kind == "card_settlement"
    assert kind("כאל", "-10").kind == "card_settlement"


def test_issuer_keyword_needs_whole_token():
    assert kind("מכאלון", "-10").kind != "card_settlement"


def test_fx_with_lost_spaces_is_transfer():
    c = kind("רכישתמטחנוכחי", "-10")
    assert (c.kind, c.category) == ("transfer", "fx_purchase")


def test_rule_beats_fallback_and_fallback_needs_review():
    r = UserRules([("EmployerX", "income", "Salary")])
    assert kind("EmployerX payroll", "100", r).by == "rule"
    f = kind("unknown", "-5")
    assert (f.kind, f.needs_review) == ("expense", True)
