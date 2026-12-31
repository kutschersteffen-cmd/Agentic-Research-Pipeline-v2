"""Non-involvement verdict, slice 2: the verdict from evidence and rules, without a database."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from arp import models as local_models
from arp.domains.argus.involvement import golden, reading
from arp.domains.argus.involvement.model import Block, Evidence, Fit, Item, RevenueAmount, SearchRecord
from arp.domains.argus.involvement.rules import VerdictRules, standard_rules
from arp.domains.argus.involvement.schema import build_involvement_schema
from arp.domains.argus.involvement.verdict import unexplained_pct, verdict_of
from arp.platform.llm.base import LLMUsage

STANDARD = standard_rules()
GAMBLING = next(a for a in STANDARD.activities if a.id == "gambling")
HIGH = {"answer": "unlikely", "entailment": 0.1}
MEDIUM = {"answer": "unlikely", "entailment": None}


def rules(**changes) -> VerdictRules:
    return VerdictRules(**{**STANDARD.model_dump(), **changes})


def eur(value: float, unit: str = "EUR") -> RevenueAmount:
    return RevenueAmount(value=value, unit=unit)


def item(effect: str, share: float | None = None, year: int | None = 2025, activity: str = "gambling") -> Item:
    return Item(activity=activity, effect=effect, kind="published", share_high_pct=share, doc_year=year)


def evidence(*items: Item, fits: tuple[dict, dict, dict] = (HIGH, HIGH, HIGH), consolidation: float = 4, complete: bool = True, unit: str = "EUR",
             more: tuple[Block, ...] = ()) -> Evidence:
    """AC-28: segments A and B with text and the profile, all `unlikely` and `high`; 0.4 % unexplained; the search is complete."""
    rest = 1000 - 600 - consolidation - sum(b.amount.value for b in more if b.kind == "segment" and b.amount)
    blocks = [Block(id="a", kind="segment", segment="A", text="We make cars.", nace=["29.10"], amount=eur(600, unit)),
              Block(id="b", kind="segment", segment="B", text="We make tiles.", nace=["23.32"], amount=eur(rest, unit)),
              Block(id="p", kind="profile", text="Cars and tiles.", nace=["29.10", "23.32"])]
    return Evidence(
        company_id="c", year=2025, collected_at="2026-01-01T00:00:00+00:00", group_revenue=eur(1000), consolidation=eur(consolidation),
        blocks=[*blocks, *more], fits=[Fit(block=b.id, activity=a.id, **f) for b, f in zip(blocks, fits, strict=True) for a in STANDARD.activities],
        searches=[SearchRecord(activity=a.id, words=a.search_words, documents=1, passages=[], search_complete=complete) for a in STANDARD.activities],
        items=list(items), activity_hashes={a.id: a.content_hash for a in STANDARD.activities})


def say(e: Evidence, activity=GAMBLING, **changes) -> tuple[str, str | None]:
    v = verdict_of(e, activity, rules(**changes))
    return v.verdict, v.confidence


UNCLEAR = ({"answer": "unclear"},) * 3


def test_a_sign_of_involvement_counts_above_the_limit():  # AC-22, AC-23, AC-24
    assert say(evidence(item("for", 0.7))) == ("involved", None)
    assert say(evidence(item("for", 0.7)), involved_above_pct=1) == ("limited", None)
    assert say(evidence(item("for")), involved_above_pct=5) == ("involved", None)


def test_a_denial_is_enough_unless_there_is_a_sign_of_involvement():  # AC-25, AC-26
    assert say(evidence(item("against"), fits=UNCLEAR)) == ("not_involved_stated", None)
    assert say(evidence(item("against"), item("for"), fits=UNCLEAR)) == ("involved", None)
    assert say(evidence(item("against"), item("open"), fits=UNCLEAR)) == ("limited", None)


def test_a_denial_must_be_young_enough_and_have_a_year():  # AC-27
    old = evidence(item("against", year=2024), fits=UNCLEAR)
    assert say(old) == ("limited", None) and say(old, denial_max_age_years=1) == ("not_involved_stated", None)
    assert "The newest denial is from 2024, oldest accepted year 2025." in verdict_of(old, GAMBLING, STANDARD).reasons
    unknown = verdict_of(evidence(item("against", year=None), fits=UNCLEAR), GAMBLING, STANDARD)
    assert unknown.verdict == "limited" and unknown.reasons[0] == "The year of the document with the denial is missing."


def test_the_derivation_needs_every_block():  # AC-28, AC-29, AC-30
    assert say(evidence()) == ("not_involved_derived", "high")
    one_medium = evidence(fits=(HIGH, MEDIUM, HIGH))
    assert say(one_medium, nli_threshold=0.8) == ("not_involved_derived", "medium")
    assert say(one_medium, nli_threshold=0.8, min_confidence="high") == ("limited", None)


def test_unexplained_revenue_has_a_limit():  # AC-31, AC-32, AC-33
    much = evidence(consolidation=51)
    assert verdict_of(much, GAMBLING, STANDARD).reasons == ["Unexplained revenue 5.1 %, limit 1 %."]
    assert say(much) == ("limited", None) and say(much, max_unexplained_pct=6) == ("not_involved_derived", "high")
    small = evidence(more=(Block(id="c", kind="segment", segment="C", amount=eur(5)),))
    assert unexplained_pct(small) == pytest.approx(0.9) and say(small) == ("not_involved_derived", "high")


def test_the_profile_the_denied_block_and_the_search():  # AC-34, AC-35, AC-36
    profile = evidence(fits=(HIGH, HIGH, {"answer": "possible"}))
    assert say(profile) == ("limited", None) and say(profile, use_profile=False) == ("not_involved_derived", "high")
    assert say(evidence(fits=(HIGH, {"answer": "denied"}, HIGH)), accept_denial=False) == ("not_involved_derived", "high")
    assert say(evidence(complete=False)) == ("limited", None)
    assert say(evidence(complete=False), require_search=False) == ("not_involved_derived", "high")


def _segment(name: str, amount: float, text: str | None) -> Block:
    return Block(id=name, kind="segment", segment=name, text=text, amount=eur(amount))


def test_revenue_in_no_segment_is_unexplained():  # AC-83
    e = evidence()
    e.consolidation, e.blocks[0].amount, e.blocks[1].amount = None, eur(300), eur(300)
    assert unexplained_pct(e) == 40.0 and say(e) == ("limited", None)


def test_unexplained_revenue_adds_up():  # AC-37
    e = evidence(consolidation=-2)
    e.group_revenue = eur(100)
    e.blocks = [_segment("A", 60, "Cars."), Block(id="o", kind="other", segment="A", text="Other: 3.", amount=eur(3)), _segment("B", 42, None),
                Block(id="p", kind="other", segment="B", text="Other: 5.", amount=eur(5))]  # B counts in full already
    assert unexplained_pct(e) == pytest.approx(47.0)


@pytest.mark.parametrize("e", [
    evidence(unit="USD"),  # AC-38
    evidence(more=(Block(id="o", kind="other", segment="A", text="Other revenue."),)), evidence(more=(Block(id="c", kind="segment", segment="C"),)),
    evidence(more=(Block(id="c", kind="segment", segment="C", text="We make ships."),)),  # AC-84
    evidence().model_copy(update={"group_revenue": None}), evidence().model_copy(update={"group_revenue": eur(0)})])
def test_unexplained_revenue_that_is_not_known_counts_as_too_much(e):
    assert unexplained_pct(e) is None and say(e, max_unexplained_pct=100) == ("limited", None)
    assert "Unexplained revenue not known, limit 1 %." in verdict_of(e, GAMBLING, STANDARD).reasons


def test_without_any_text_nothing_is_derived():
    e = evidence()
    e.blocks = [_segment("A", 600, None), _segment("B", 396, None)]
    e.fits = [Fit(block=b, activity="gambling", answer="unclear") for b in "AB"]
    assert say(e, use_profile=False, max_unexplained_pct=100) == ("limited", None)


def test_changed_words_need_a_new_collection_other_rules_do_not():  # AC-51, AC-52, AC-72
    changed = verdict_of(evidence(), GAMBLING.model_copy(update={"search_words": ["poker"]}), STANDARD)
    assert (changed.verdict, changed.evidence_outdated) == ("limited", True)
    marks = verdict_of(evidence(), GAMBLING.model_copy(update={"published_ids": {}}), STANDARD)
    assert (marks.verdict, marks.evidence_outdated) == ("limited", True)
    related = verdict_of(evidence(), GAMBLING.model_copy(update={"related_nace": ["29"]}), STANDARD)
    assert (related.verdict, related.evidence_outdated, related.reasons) == ("limited", False, ["Segment A: possible.", "Company profile: possible."])
    assert say(evidence(), open_wording=["TILES"]) == ("not_involved_derived", "medium")


def test_a_rejected_denial_does_not_carry_the_derivation():
    e = evidence(fits=(HIGH, {"answer": "denied"}, HIGH))
    e.items = [Item(activity="gambling", effect="against", kind="fit", block="b", quote="no", doc_year=2025, rejected_by="Ana")]
    v = verdict_of(e, GAMBLING, STANDARD)
    assert (v.verdict, v.reasons) == ("limited", ["Segment B: possible."])


def test_rejected_items_and_activities_never_collected():
    rejected = item("for").model_copy(update={"rejected_by": "Ana"})
    assert say(evidence(rejected)) == ("not_involved_derived", "high")
    new = GAMBLING.model_copy(update={"id": "fur"})
    assert say(evidence(), new) == say(None, new) == ("no_statement", None)
    assert say(evidence(item("for", activity="fur")), new) == ("involved", None)


def test_trade_and_production_have_their_own_verdicts():  # AC-81
    activities = {a.id: a for a in STANDARD.activities}
    e = evidence(item("for", activity="tobacco_trade"))
    assert say(e, activities["tobacco_trade"]) == ("involved", None) and say(e, activities["tobacco"]) == ("not_involved_derived", "high")


@pytest.mark.parametrize(("change", "name"), [
    ({"max_unexplained_pct": 101}, "max_unexplained_pct"), ({"involved_above_pct": -1}, "involved_above_pct"), ({"min_confidence": "sure"}, "min_confidence"),
    ({"open_wording": [" "]}, "open_wording"), ({"activities": [GAMBLING, GAMBLING]}, "activities"), ({"nli_threshold": 2}, "nli_threshold"), ({"activities": []}, "activities")])
def test_a_rule_out_of_range_is_named(change, name):
    with pytest.raises(ValidationError) as refused:
        rules(**{k: [a.model_dump() for a in v] if k == "activities" else v for k, v in change.items()})
    assert refused.value.errors()[0]["loc"][0] == name


# --- the golden set -------------------------------------------------------------------------------------------------


class _Model:
    """Finds what the block names; the passage about gambling is a denial."""

    async def complete_structured(self, *, output_model, **_):
        if output_model is reading.SortDraft:
            return reading.SortDraft(passages=[reading.SortLine(number=1, sort="denied", quote="We run no casinos.")]), LLMUsage()
        line = reading.FitLine
        fits = [line(block="a", activity="alcohol", answer="stated", quote="We brew beer."), line(block="a", activity="oil", answer="unlikely"),
                line(block="a", activity="gas", answer="possible")]
        return reading.FitDraft(fits=fits), LLMUsage()


def _golden(tmp_path, monkeypatch, labels: dict[str, str], answers: dict | None = None) -> tuple[list[str], bool]:
    monkeypatch.setattr(local_models, "classify", lambda texts, names, hypothesis: ([dict.fromkeys(names, 0.1) for _ in texts], {}))
    case = {"company": "Brewer", "year": 2025, "group_revenue": {"value": 100, "unit": "EUR"}, "labels": labels, "answers": answers or {},
            "blocks": [{"id": "a", "kind": "segment", "segment": "A", "text": "We brew beer.", "nace": ["11.05"], "amount": {"value": 100, "unit": "EUR"}}],
            "passages": {"gambling": [{"chunk_id": "1", "text": "We run no casinos.", "source": {"doc_id": "ar", "doc_year": 2025}}]}}
    file = tmp_path / "cases.jsonl"
    file.write_text(json.dumps(case) + "\n\n")
    return asyncio.run(golden.score(golden.load_cases(file), rules(use_profile=False), _Model(), build_involvement_schema()))


def test_the_golden_set_has_ten_companies_and_ten_denied_pairs():  # AC-58
    cases = [c for c in golden.load_cases(Path(__file__).parent / "golden" / "involvement" / "cases.jsonl") if c.labels]
    labels = [label for c in cases for label in c.labels.values()]
    assert len(cases) == 10
    assert labels.count("denied") >= 10
    assert {activity for c in cases for activity in c.labels} == {a.id for a in STANDARD.activities}


def test_the_golden_run_counts_the_derived_pairs(tmp_path, monkeypatch):  # AC-60
    labels = {"alcohol": "involved", "gambling": "denied", "oil": "not_involved", "gas": "not_involved"}
    assert _golden(tmp_path, monkeypatch, labels) == (["denied: 1 of 1 denied pairs", "derived: 1 of 3 not-involved pairs"], True)


def test_the_golden_run_checks_the_answer_about_a_text(tmp_path, monkeypatch):
    wanted = {"a": {"alcohol": "stated", "alcohol_trade": "not stated", "oil": "unlikely"}}
    assert _golden(tmp_path, monkeypatch, {}, wanted)[1] is True
    lines, passed = _golden(tmp_path, monkeypatch, {}, {"a": {"alcohol": "not stated", "gas": "unlikely", "oil": "stated"}})
    assert not passed and lines[:3] == ["wrong: Brewer, a, alcohol is stated, expected not stated", "wrong: Brewer, a, gas is possible, expected unlikely",
                                        "wrong: Brewer, a, oil is unlikely, expected stated"]


def test_the_golden_run_fails_on_an_involved_pair_called_not_involved(tmp_path, monkeypatch):
    lines, passed = _golden(tmp_path, monkeypatch, {"oil": "involved"})
    assert not passed and lines[0] == "wrong: Brewer, oil is involved, verdict not_involved_derived"
