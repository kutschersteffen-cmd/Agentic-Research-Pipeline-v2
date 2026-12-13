"""The monitoring rule table is prepared once per evaluation; its output and its errors must stay what they were.

Spec stewardship-speed, slice 3 (AC-21..24, AC-38..42): every expected value below was recorded from `evaluate`
before the change.
"""

from __future__ import annotations

import pytest

from arp.schemas.engagement import EngagementIssue, EngagementRecord
from arp.stewardship.monitoring import evaluate, load_graph

OUTPUTS = [
    {"id": "o1", "field": "rule"},
    {"id": "o2", "field": "type"},
    {"id": "o3", "field": "theme"},
    {"id": "o4", "field": "severity"},
    {"id": "o5", "field": "reason"},
]
OUTPUT_CELLS = {"o1": "'r'", "o2": "'score_change'", "o3": "'climate'", "o4": "'high'", "o5": "'why'"}


def _graph(inputs: list, rules: list) -> dict:
    return {"nodes": [{"type": "decisionTableNode", "content": {"inputs": inputs, "outputs": OUTPUTS, "rules": rules}}]}


def _sample(*fields: dict) -> dict:
    return {
        "issuers": [
            {"issuer_id": f"I{n}", "name": f"Co {n}", "region": "EU", "sector": "S", "fields": f, "holding": {}}
            for n, f in enumerate(fields)
        ]
    }


def _one_rule(field: str, cell: str, **outputs: str) -> dict:
    return _graph([{"id": "a", "field": field}], [{"a": cell, **(OUTPUT_CELLS | outputs)}])


def test_a_bad_cell_raises_only_for_an_issuer_that_reaches_it():
    graph = _one_rule("issuer.portfolio.F", "<abc")
    assert evaluate(graph, _sample({}, {}), []) == []  # AC-21: no value, the cell is never parsed
    assert evaluate(graph, _sample({"portfolio.F": "n/a"}), []) == []  # AC-38: a threshold only reads numbers
    with pytest.raises(ValueError) as err:  # AC-22
        evaluate(graph, _sample({"portfolio.F": 5.0}), [])
    assert str(err.value) == "Invalid numeric threshold: '<abc'"


def test_a_bad_literal_raises_for_the_first_value_it_meets():
    with pytest.raises(ValueError) as err:  # AC-23
        evaluate(_one_rule("issuer.flag", "x y"), _sample({"flag": "a"}), [])
    assert str(err.value) == "Invalid rule literal: 'x y'"


def test_a_bad_output_cell_raises_only_when_its_rule_matches():
    graph = _one_rule("issuer.portfolio.F", "> 100", o1="x y")  # AC-39
    assert evaluate(graph, _sample({"portfolio.F": 5.0}), []) == []
    with pytest.raises(ValueError) as err:
        evaluate(graph, _sample({"portfolio.F": 500.0}), [])
    assert str(err.value) == "Invalid rule literal: 'x y'"


def test_a_malformed_graph_raises_on_the_first_issuer_not_before():
    graph = {"nodes": ["bad"]}
    assert evaluate(graph, {"issuers": []}, []) == []  # AC-40
    with pytest.raises(ValueError) as err:  # AC-41
        evaluate(graph, _sample({}), [])
    assert str(err.value) == "Monitoring graph has no decisionTableNode"


def test_an_input_without_a_field_raises_only_where_a_rule_reaches_it():
    graph = _graph([{"id": "a", "field": "issuer.x"}, {"id": "b"}], [{"a": "> 5"}])  # AC-42
    assert evaluate(graph, _sample({"x": 1}), []) == []
    with pytest.raises(ValueError) as err:
        evaluate(graph, _sample({"x": 10}), [])
    assert str(err.value) == "Malformed decisionTableNode entry: 'field'"


def test_the_house_policy_raises_the_triggers_it_always_raised():
    """AC-24: every rule fires; the open engagement on C1 / climate_transition is attached to its trigger."""
    sample = _sample(
        {"score.clti": 20},
        {
            "score.nature": 10,
            "nature.high_impact_sector": True,
            "controversy.max_severity": 5,
            "controversy.human_rights_severity": 4,
        },
        {
            "controversy.ungc_status": "fail",
            "climate.high_emitter": True,
            "climate.scope1_2_disclosed": False,
            "pay.misalignment_years": 3,
        },
        {
            "vote.against_management": 2,
            "vote.against_management_non_demo": True,
            "alert.open_news_controversy": 1,
            "alert.open_threshold_breach": 1,
        },
        {"score.clti": 90},
    )
    for n, issuer in enumerate(sample["issuers"], start=1):
        issuer["issuer_id"], issuer["name"], issuer["sector"] = f"C{n}", f"Co C{n}", "Utilities"
    sample["issuers"][0]["holding"] = {"change_pct": 100.0}
    record = EngagementRecord(
        company_id="C1", name="Co C1", issues=[EngagementIssue(issue_id="ISSUE-1", theme="climate_transition")]
    )
    keys = ("issuer_id", "company", "sector", "type", "theme", "severity", "rule", "reason", "engagement_id", "demo")
    got = [tuple(t[k] for k in keys) for t in evaluate(load_graph(), sample, [record])]
    assert got == RECORDED


# fmt: off
RECORDED = [
    ('C1', 'Co C1', 'Utilities', 'score_change', 'climate_transition', 'high', 'clti_laggard', 'CLTI score below 30', 'ISSUE-1', False),
    ('C1', 'Co C1', 'Utilities', 'holding_change', 'position_review', 'low', 'position_jump', 'Position up more than 50%', None, False),
    ('C2', 'Co C2', 'Utilities', 'score_change', 'nature', 'medium', 'nature_laggard', 'Nature score below 25 in a high-impact sector', None, False),
    ('C2', 'Co C2', 'Utilities', 'controversy', 'governance_controversy', 'high', 'severe_controversy', 'Controversy severity 4 or higher', None, False),
    ('C2', 'Co C2', 'Utilities', 'controversy', 'human_rights', 'high', 'human_rights', 'Human rights controversy severity 4 or higher', None, False),
    ('C3', 'Co C3', 'Utilities', 'controversy', 'human_rights', 'high', 'ungc_fail', 'Fails the UN Global Compact', None, False),
    ('C3', 'Co C3', 'Utilities', 'score_change', 'climate_transition', 'medium', 'climate_disclosure_gap', 'High emitter without scope 1 and 2 disclosure', None, False),
    ('C3', 'Co C3', 'Utilities', 'score_change', 'executive_compensation', 'medium', 'pay_misalignment', 'Pay misaligned with performance for 3+ years', None, False),
    ('C4', 'Co C4', 'Utilities', 'vote_outcome', 'shareholder_vote', 'medium', 'vote_against_management', 'Voted against management at the last meeting', None, False),
    ('C4', 'Co C4', 'Utilities', 'controversy', 'governance_controversy', 'medium', 'portfolio_news_controversy', 'Open news-controversy alert in Risk Monitoring', None, False),
    ('C4', 'Co C4', 'Utilities', 'holding_change', 'position_review', 'low', 'portfolio_threshold_breach', 'Open threshold-breach alert in Risk Monitoring', None, False),
]
# fmt: on
