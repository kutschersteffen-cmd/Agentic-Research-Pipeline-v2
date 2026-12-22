"""A project's review rules after routing (spec argus-projects, AC-34 to AC-38): which values go to review anyway."""

from arp.extraction.project_review import apply_project_review, apply_project_review_rows
from arp.schemas.datapoints import ExtractedField, FieldDataType, RouteKind, ValueState


def _row(field_id: str, route: RouteKind, reasons: list[str] | None = None) -> ExtractedField:
    return ExtractedField(
        field_id=field_id, field_name=field_id, value=1.0, confidence=0.99, data_type=FieldDataType.NUMBER, value_state=ValueState.FOUND,
        route=route, route_reasons=reasons or [],
    )


def _run(review, rows):
    return apply_project_review_rows(rows, review, run_id="r1", company_id="c1")


def test_sample_100_sends_every_auto_accept_to_review_but_not_a_rule_skip():
    rows = [_row("a", RouteKind.AUTO_ACCEPT), _row("n", RouteKind.AUTO_ACCEPT, ["not_applicable_by_rule"])]
    a, n = _run({"sample_pct": 100, "always_review_fields": []}, rows)
    assert (a.route, a.route_reasons) == ("review", ["project_sample"])
    assert (n.route, n.route_reasons) == ("auto_accept", ["not_applicable_by_rule"])


def test_no_rules_change_nothing():
    rows = [_row("a", RouteKind.AUTO_ACCEPT)]
    assert _run({"sample_pct": 0, "always_review_fields": []}, rows) == rows
    assert _run(None, rows) == rows


def test_always_review_field_wins_over_sample_and_leaves_other_fields_alone():
    a, b = _run({"sample_pct": 0, "always_review_fields": ["a"]}, [_row("a", RouteKind.AUTO_ACCEPT), _row("b", RouteKind.AUTO_ACCEPT)])
    assert (a.route, a.route_reasons) == ("review", ["project_always_review"])
    assert b.route == "auto_accept"


def test_sample_is_stable_and_near_its_share():
    review = {"sample_pct": 50, "always_review_fields": []}
    hits = lambda: {i for i in range(200) if apply_project_review("auto_accept", None, review=review, run_id="r", company_id="c", field_id=f"f{i}")[0] == "review"}  # noqa: E731
    first = hits()
    assert first == hits()
    assert 70 <= len(first) <= 130


def test_review_and_hold_keep_route_and_reasons():
    review = {"sample_pct": 100, "always_review_fields": ["a"]}
    for route, reason in (("review", "check:plausibility.range"), ("hold", "entity_mismatch")):
        assert apply_project_review(route, reason, review=review, run_id="r", company_id="c", field_id="a") == (route, reason)
