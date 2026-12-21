"""Design Studio scoring settings (spec design-studio-one-engine): which saved settings `framework_engine` scores and the
shape of `FrameworkScoring`."""

from __future__ import annotations

import pytest

from arp.core.auth import Principal
from arp.domains.transition.frameworks import (
    FrameworkScoring,
    FrameworkVersion,
    check_scored,
    check_scoring,
    default_scoring,
    ratify,
    seed_document,
    unscored_settings,
)
from arp.domains.transition.store import Invalid


def test_backward_compatibility_with_climate_transition_seed() -> None:
    model = FrameworkVersion.model_validate(seed_document())
    assert model.scoring.model_dump(exclude_none=True) == default_scoring()
    check_scoring(model.scoring.model_dump(exclude_none=True))


def test_scale_config_is_checked_on_save() -> None:
    scoring = {
        **default_scoring(),
        "scale_config": {"min": 1.0, "max": 5.0, "unit": "pts"},
        "grades": [{"grade": "5 - Leader", "min": 4.2}, {"grade": "3 - Mid", "min": 2.5}, {"grade": "1 - Laggard", "min": 1.0}],
    }
    check_scoring(scoring)
    with pytest.raises(Invalid):
        check_scoring({**scoring, "scale_config": {"min": 5.0, "max": 5.0, "unit": "pts"}})


def test_default_settings_are_scored_and_the_others_are_named() -> None:
    assert unscored_settings(default_scoring()) == []
    explicit = {**default_scoring(), "scale_config": {"min": 0, "max": 100, "unit": "pts"},
                "rules": [{**default_scoring()["rules"][0], "logic": "AND", "conditions": []}]}
    assert unscored_settings(explicit) == []  # AC-12: explicit defaults and an empty condition list are fine
    rule = {**default_scoring()["rules"][0], "logic": "AND", "conditions": [{"reads": "barrier", "field": "technology", "comparator": "eq", "value": "blocks"}]}
    assert unscored_settings({**default_scoring(), "scale_config": {"min": 1.0, "max": 10.0}}) == ["rating scale 1 to 10"]
    assert unscored_settings({**default_scoring(), "rules": [rule]}) == ["compound rule conditions"]
    everything = {**default_scoring(), "scale_config": {"min": 0.0, "max": 5.0}, "rules": [rule]}
    with pytest.raises(Invalid, match=r"^Not scored yet: rating scale 0 to 5; compound rule conditions\.$"):
        check_scored(everything)


def test_ratify_refuses_what_submit_would_have_refused() -> None:  # AC-13
    doc = {**seed_document(), "status": "to_ratify", "author": "someone", "scoring": {**default_scoring(), "scale_config": {"min": 0.0, "max": 5.0}}}
    with pytest.raises(Invalid, match=r"^Not scored yet: rating scale 0 to 5\.$"):
        ratify(doc, Principal(user_id="approver1", name="approver1", role="approver"))


def test_scoring_has_no_paradigm_fields() -> None:  # AC-23
    assert not {"paradigm", "power_mean_p", "matrix_config", "notching_config", "ladder_config"} & set(FrameworkScoring.model_fields)


def test_a_stored_architecture_is_ignored_on_read() -> None:  # S6-08
    stored = {**default_scoring(), "architecture": "canvas", "flat_config": {"mode": "pct"}, "canvas_graph": {"nodes": [], "edges": []}}
    assert FrameworkScoring.model_validate(stored).model_dump() == default_scoring()
    assert unscored_settings(stored) == []
