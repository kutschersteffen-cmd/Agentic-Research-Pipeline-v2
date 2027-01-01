"""What a typed formula means, or the one mistake ARP shows (spec rule-formulas, slice 1, "The formula")."""

from __future__ import annotations

import pytest

from arp.core.rule_formula import FormulaError, FormulaField, check_stored, check_tree, example_facts, parse, run_rule, write
from arp.extraction.schema_builder import RuleSuggestions

FIELDS = [
    FormulaField("a", "Total capex", "number", "EUR"), FormulaField("b", "Green capex", "number", "EUR"),
    FormulaField("s1", "Scope 1", "number", "tCO2e"), FormulaField("s2", "Scope 2", "number", "tCO2e"),
    FormulaField("g", "Total emissions", "number", "tCO2e"), FormulaField("n", "Power generation", "number", "MWh"),
    FormulaField("e", "Emissions per MWh", "number", "tCO2e/MWh"), FormulaField("p", "Target reduction", "number", percent=True),
    FormulaField("c", "Claims progress", "yes_no"), FormulaField("d", "Report date", "date"), FormulaField("k", "Share", "made"), FormulaField("d2", "Signed on", "date"),
    FormulaField("l", "Plan", "text", choices=("Full", "Part")), FormulaField("x1", "Twin", "number"), FormulaField("x2", "Twin", "number"),
]
TOO_LONG = "The formula is too long. Split it into two rules."


@pytest.mark.parametrize("text, message, span", [
    ("  ", "Write a formula, or pick a ready-made rule.", (0, 0)),
    ("[Scope 9] > 1", "No field “Scope 9” in this schema.", (0, 9)),
    ("[Scope 9] >", "The formula is not finished.", (11, 11)),  # structure comes before names
    ("[Scope 1", "The formula is not finished.", (0, 8)),
    ("[Scope 1] < 3 [Sco", "The formula is not finished.", (14, 18)),
    ('[Scope 1] < 3 "', "The formula is not finished.", (14, 15)),
    ("[Twin] > 1", "Two fields are called “Twin”. Choose one.", (0, 6)),
    ("Scope 1 > 5", "“Scope” is not a function. Field names stand in [ ].", (0, 5)),
    ('__import__("os").system("id")', "“__import__” is not a function. Field names stand in [ ].", (0, 10)),
    ("([Scope 1] > 1", "A closing ) is missing.", (14, 14)),
    ("[Scope 1] + 2", "This gives a number. Compare it with something, for example <= 100.", (0, 13)),
    ("[Claims progress] > 1", "Both sides must be of the same kind.", (0, 21)),
    ("[Claims progress] + 1 > 2", "Both sides must be of the same kind.", (0, 21)),
    ("[Claims progress] > yes", "Yes, no and texts can only be compared with = or !=.", (0, 23)),
    ('"a" and 1 > 2', "“a” does not fit here.", (0, 3)),
    ("yes or 1 > 2", "“yes” does not fit here.", (0, 3)),
    ("[Plan]", "“Plan” does not fit here.", (0, 6)),
    ("1,000 > 2", "“,” does not fit here.", (1, 2)),
    ("1 < 2 < 3 < 4", "“<” does not fit here.", (10, 11)),
    ("[Scope 1] <= 5 %", "Write % only as the last part of about(…). Percent fields hold 0 to 100.", (15, 16)),
    ("[Scope 1] ^ 2 > 1", "Scope 1 is in tCO2e. Only numbers without a unit can stand at ^.", (0, 9)),
    ("[Scope 1] <= [Green capex]", "Scope 1 is in tCO2e, Green capex is in EUR. ARP cannot compare them.", (0, 26)),
    ("[Target reduction] <= [Green capex]", "Target reduction is in %, Green capex is in EUR. ARP cannot compare them.", (0, 35)),
    ("[Green capex] / [Total capex] <= [Green capex]", "Green capex ÷ Total capex has no unit, Green capex is in EUR. ARP cannot compare them.", (0, 46)),
    ('[Plan] = "none"', "“none” is not a choice of Plan.", (9, 15)),
    ("[Report date] > 1", "Report date is a date. Compare it with a date, or write year([Report date]).", (0, 13)),
    ("year_before([Report date]) = 1", "Report date is a date. Compare it with a date, or write year([Report date]).", (12, 25)),
    ("if([Claims progress], [Report date], 1) = 1", "Report date is a date. Compare it with a date, or write year([Report date]).", (22, 35)),
    ('[Report date] > if(yes = yes, "2030-01-01")', "Report date is a date. Compare it with a date, or write year([Report date]).", (0, 13)),
    ('[Report date] > "soon"', "“soon” is not a date. Write it like 2030-12-31.", (16, 22)),
    ('"2030-02-31" >= [Report date]', "“2030-02-31” is not a date. Write it like 2030-12-31.", (0, 12)),
    ('[Report date] = "20301231"', "“20301231” is not a date. Write it like 2030-12-31.", (16, 26)),
    ("if([Claims progress])", "Write if(condition, a, b) or if(condition, a).", (0, 21)),
    ('if([Claims progress], [Scope 1], "x") = 1', "Both sides must be of the same kind.", (0, 37)),
    ("if([Scope 1], yes, no)", "This gives a number. Compare it with something, for example <= 100.", (3, 12)),
    ("if([Claims progress], 1, 2)", "This gives a number. Compare it with something, for example <= 100.", (0, 27)),
    ("if([Claims progress], [Scope 1], [Green capex]) > 1", "Scope 1 is in tCO2e, Green capex is in EUR. ARP cannot compare them.", (0, 47)),
    ("at_least(3, [Claims progress], yes = yes)", "Write at_least(2, a, b, c), with conditions after the number.", (0, 41)),
    ("at_least(0, [Claims progress], yes = yes)", "Write at_least(2, a, b, c), with conditions after the number.", (0, 41)),
    ("at_least(1, [Claims progress])", "Write at_least(2, a, b, c), with conditions after the number.", (0, 30)),
    ("at_least(1, [Scope 1], yes = yes)", "This gives a number. Compare it with something, for example <= 100.", (12, 21)),
    ("min([Scope 1]) > 1", "Write min(a, b).", (0, 14)),
    ('max(1, "a") > 1', "Write max(a, b).", (0, 11)),
    ("max([Scope 1], [Green capex]) > 1", "Scope 1 is in tCO2e, Green capex is in EUR. ARP cannot compare them.", (0, 29)),
    ("max(" + "1, " * 20 + "1) > 1", "Write max(a, b).", (0, 66)),
    ('contains([Scope 1], "a")', 'Write contains([Field], "word").', (0, 24)),
    ('contains([Plan], "a", " ")', 'Write contains([Field], "word").', (0, 26)),
    ("contains([Plan])", 'Write contains([Field], "word").', (0, 16)),
    ("year([Scope 1]) > 1", "Write year([Date field]).", (0, 15)),
    ('Lookup("X") > 1', "lookup cannot be used here.", (0, 6)),
    ("1 < peer_rank([Scope 1])", "peer_rank cannot be used here.", (4, 13)),
    ("nearest([Scope 1], [Twin], 2030) > 1", "nearest cannot be used here.", (0, 7)),
    ("[Share] > 1", "Share is made from other fields. A rule cannot use it.", (0, 7)),
    ("about([Scope 1], 2)", "Write about(a, b, 2 %) or about(a, b, 0.5).", (0, 19)),
    ("year_before(1) > 1", "Write year_before([Field]).", (0, 14)),
    ("sum_found() > 1", "Write sum_found(a, b).", (0, 11)),
    ("total([Claims progress]) > 1", "Write total([Field]).", (0, 24)),
    ("falls([Scope 1], 11)", "Write falls([Field], 5), with 2 to 10 years.", (0, 20)),
    ("rises([Scope 1])", "Write rises([Field], 5), with 2 to 10 years.", (0, 16)),
    ("found [Scope 1]", "Write found([Field]).", (0, 5)),
    ("abs([Claims progress]) > 1", "Write abs(a).", (0, 22)),
    ("answer(1)", 'Write answer("question").', (0, 9)),
    ("1 + " * 500 + "1 > 1", TOO_LONG, (0, 2005)),
    ("(" * 51 + "1" + ")" * 51 + " > 1", TOO_LONG, (0, 0)),
    ("1+1-" * 499 + "1>1", TOO_LONG, (0, 1999)),  # short enough, but too deep as a tree
])
def test_the_one_mistake_shown(text, message, span):
    with pytest.raises(FormulaError) as error:
        parse(text, FIELDS)
    assert (error.value.message, (error.value.start, error.value.end)) == (message, span)


ABOUT = "about([Total emissions], [Scope 1] + [Scope 2], 2 %)"
JUMP = "abs([Scope 1] - year_before([Scope 1])) <= 0.5 * year_before([Scope 1])"
IF = "if([Claims progress], [Scope 1] < 10, [Scope 2] < 10)"
LEVELS = 'if([Scope 1] > 25, "high", if([Scope 1] > 5, "medium", "low")) = "High"'
TWO = "at_least(2, [Claims progress], [Scope 1] < 5, [Scope 2] < 5)"
YES_OR = "[Claims progress] = yes or [Scope 1] / 0 > 1"


@pytest.mark.parametrize("text, values, result", [
    (ABOUT, {"g": 102, "s1": 60, "s2": 40}, ("kept", None, "")),
    (ABOUT, {"g": 102.1, "s1": 60, "s2": 40}, ("broken", None, "Found Total emissions = 102.1 tCO2e, Scope 1 = 60 tCO2e, Scope 2 = 40 tCO2e.")),
    (ABOUT, {"g": 100, "s1": 60}, ("not_checked", "missing", "Not found: Scope 2.")),
    ("about([Scope 1], 1, 2 %)", {"s1": 1.02}, ("kept", None, "")),  # rounding inside the computer does not count
    ("[Scope 1] + 0.2 > 0.3", {"s1": 0.1}, ("broken", None, "Found Scope 1 = 0.1 tCO2e.")),
    (YES_OR, {"c": True, "s1": 5}, ("kept", None, "")),
    (YES_OR, {"c": False, "s1": 5}, ("not_checked", "no_result", "Division by zero.")),
    (YES_OR, {}, ("not_checked", "missing", "Not found: Claims progress, Scope 1.")),
    ("[Claims progress] and [Scope 1] > 5", {"c": False}, ("broken", None, "Found Claims progress = no.")),
    (JUMP, {"s1": 15, "s1@-1": 10}, ("kept", None, "")),
    (JUMP, {"s1": 16, "s1@-1": 10}, ("broken", None, "Found Scope 1 = 16 tCO2e, Scope 1 a year earlier = 10 tCO2e.")),
    ("falls([Scope 1], 3)", {"s1@-2": 9, "s1@-1": 12, "s1": 8}, ("kept", None, "")),
    ("falls([Scope 1], 3)", {"s1@-2": 9, "s1": 8}, ("not_checked", "missing", "Not found: Scope 1 a year earlier.")),
    ("total([Scope 1]) = 30", {"s1@all": [10, 21]}, ("broken", None, "Found Scope 1, all rows = 31 tCO2e.")),
    ("sum_found([Scope 1], [Scope 2]) > 1", {}, ("not_checked", "missing", "Not found: Scope 1, Scope 2.")),
    ("found([Scope 1])", {}, ("broken", None, "")),
    ("9 ^ 9 ^ 9 ^ 9 > [Scope 1]", {"s1": 1}, ("not_checked", "no_result", "The calculation has no result.")),
    ("2 + 3 * 2 ^ 2 = 14 and not [Scope 1] > 5 or [Scope 1] = 9", {"s1": 6}, ("broken", None, "Found Scope 1 = 6 tCO2e.")),
    ("about([Emissions per MWh], [Scope 1] / [Power generation], 5 %)", {"e": 0.4, "s1": 40, "n": 100}, ("kept", None, "")),
    ("[Green capex] / [Total capex] * 100 <= [Target reduction]", {"a": 10, "b": 5, "p": 50}, ("kept", None, "")),
    ('[Plan] = "part"', {"l": "Part"}, ("kept", None, "")),
    (IF, {"c": True, "s1": 5}, ("kept", None, "")),  # the other part is never looked at
    (IF, {"c": False, "s2": 5}, ("kept", None, "")),
    (IF, {"s1": 5, "s2": 5}, ("not_checked", "missing", "Not found: Claims progress.")),
    (IF, {"c": False, "s1": 5}, ("not_checked", "missing", "Not found: Scope 2.")),
    ("if([Claims progress], [Scope 1] < 10)", {"c": False, "s1": 5}, ("not_checked", "no_result", "No case applies.")),
    (LEVELS, {"s1": 30}, ("kept", None, "")),
    (LEVELS, {"s1": 20}, ("broken", None, "Found Scope 1 = 20 tCO2e.")),
    (TWO, {"c": True, "s1": 1}, ("kept", None, "")),  # settled, whatever Scope 2 is
    (TWO, {"c": False, "s1": 9}, ("broken", None, "Found Claims progress = no, Scope 1 = 9 tCO2e.")),
    (TWO, {"c": True, "s1": 9}, ("not_checked", "missing", "Not found: Scope 2.")),
    (TWO, {}, ("not_checked", "missing", "Not found: Claims progress, Scope 1, Scope 2.")),
    ("max([Scope 1], [Scope 2]) <= [Total emissions]", {"s1": 5, "s2": 9, "g": 8}, ("broken", None, "Found Scope 1 = 5 tCO2e, Scope 2 = 9 tCO2e, Total emissions = 8 tCO2e.")),
    ("min([Scope 1], 3, [Scope 2]) = 2", {"s1": 5, "s2": 2}, ("kept", None, "")),
    ("min([Scope 1], [Scope 2]) > 4", {"s1": 5}, ("not_checked", "missing", "Not found: Scope 2.")),
    ('CONTAINS([Plan], "ul", "credit")', {"l": "FULL"}, ("kept", None, "")),
    ('contains([Plan], "ul", "credit")', {"l": "Part"}, ("broken", None, "Found Plan = Part.")),
    ('contains([Plan], "ul")', {}, ("not_checked", "missing", "Not found: Plan.")),
    ('[Report date] >= "2025-01-01"', {"d": "2025-01-01"}, ("kept", None, "")),
    ('"2025-01-01" < [Report date] <= "2025-12-31"', {"d": "2026-01-01"}, ("broken", None, "Found Report date = 2026-01-01.")),
    ('[Report date] != "2025-01-01"', {"d": "2025"}, ("not_checked", "no_result", "Report date has no full date.")),
    ("[Report date] < [Signed on]", {"d": "2024-12-31", "d2": "2025-01-01"}, ("kept", None, "")),
    ("[Report date] < [Signed on]", {}, ("not_checked", "missing", "Not found: Report date, Signed on.")),
    ("found([Report date])", {"d": "2025"}, ("kept", None, "")),
    ("year([Report date]) - 2019 <= 10", {"d": "2025"}, ("kept", None, "")),
    ("year([Report date]) - 2019 <= 10", {"d": "2031-03"}, ("broken", None, "Found Report date = 2031-03.")),
    ("year([Report date]) > 2000", {"d": "March 2025"}, ("not_checked", "no_result", "Report date has no year.")),
    ("+".join(["[Scope 1]"] * 60) + " > 1", {"s1": 1}, ("kept", None, "")),
])
def test_what_a_formula_says_about_values(text, values, result):
    tree = parse(text, FIELDS)
    check_stored(tree)
    check_tree(tree, FIELDS)
    assert parse(write(tree, FIELDS), FIELDS) == tree
    verdict = run_rule(tree, None, FIELDS, example_facts(values, FIELDS))
    assert (verdict.outcome, verdict.reason, verdict.detail) == result


@pytest.mark.parametrize("text", ["[Claims progress] = no and 0 < [Scope 1]", "[Claims progress] = yes and 1 <= [Scope 1]"])
def test_a_yes_or_no_beside_the_same_number_is_no_chain(text):
    assert write(parse(text, FIELDS), FIELDS) == text


def test_a_field_is_named_by_its_id_where_its_name_is_shared():  # AC-23
    assert write(parse("[x2] > 1", FIELDS), FIELDS) == "[x2] > 1"


@pytest.mark.parametrize("tree", [
    "1 > 2", {}, {"left": {"value": 1}, "op": "==", "right": {"value": 2}}, {"all": [{"call": "found", "field": "a"}]}, {"value": 'a"b'},
    {"calc": "^", "args": [{"value": 2}]}, {"call": "falls", "field": "a", "years": "5"}, {"call": "falls", "field": "a", "years": 5.0},
    {"call": "about", "args": [{"value": 1}, {"value": 1}], "pct": True}, {"call": "eval", "args": []}, {"value": -1},
    {"call": "answer", "question": 'is "it" firm'}, {"call": "answer", "question": 5},
    {"call": "falls", "field": "a", "years": 10**30}, {"call": "rises", "field": "a", "years": 1}, {"calc": []}, {"calc": {}, "args": []},
    {"value": 10**400}, {"call": "about", "args": [{"value": 1}, {"value": 1}], "pct": 10**400},
    {"call": "if", "args": [{"value": True}]}, {"call": "max", "args": [{"value": 1}] * 21}, {"call": "min", "args": 5},
    {"call": "at_least", "n": 3, "args": [{"value": True}] * 2}, {"call": "at_least", "n": True, "args": [{"value": True}] * 2},
    {"call": "contains", "field": "l", "words": []}, {"call": "contains", "field": "l", "words": ['a"b']}, {"call": "contains", "field": "l", "words": [" "]},
    {"call": "contains", "field": "l", "words": "ab"}, {"call": "lookup", "table": "t", "args": []},
])
def test_a_tree_no_text_gives_is_refused(tree):  # AC-26
    with pytest.raises(FormulaError, match="does not fit here"):
        check_stored(tree)


def test_a_model_is_never_offered_a_formula():  # AC-71b
    kinds = {d["properties"]["kind"]["const"] for d in RuleSuggestions.model_json_schema()["$defs"].values() if "kind" in d.get("properties", {})}
    assert kinds == {"requires", "threshold", "series", "label", "computed"}
