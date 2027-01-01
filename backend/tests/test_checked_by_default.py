"""The checked reading is what a new extraction uses, and what ran or was saved before keeps its own way (spec argus-checked-reading, AC-77 to AC-83)."""

from __future__ import annotations

import pytest

from arp.argus.profiles import (
    ProfileOverrides,
    ProfileSettings,
    ProfileStore,
    resolve,
    resolve_picked,
    standard_settings,
    step_overrides,
    templates,
    value_calls,
)
from arp.config import Settings
from arp.extraction.pipeline import input_settings
from arp.extraction.steps import MODES


def read_with(profile: ProfileSettings) -> tuple:
    s = step_overrides(profile).apply(MODES[profile.mode].apply(Settings()))
    return s.evidence_reading, s.checked_read_together, s.checked_ask_again, s.has_second_model


NEW = ("checked", "all", False, False)


def test_every_quality_and_every_template_reads_what_code_checked():  # AC-77
    assert read_with(standard_settings()) == NEW
    assert all(read_with(standard_settings().model_copy(update={"mode": mode})) == NEW for mode in MODES)
    assert all(read_with(t.settings) == NEW for t in templates().templates)


def test_the_earlier_reading_stays_one_choice_away_with_its_second_model(pg):  # AC-78
    used, _ = resolve(ProfileStore(pg), "Standard", ProfileOverrides(reading="passages"))
    reading, _, _, second = read_with(used)
    assert (reading, second) == ("passages", True)


def test_a_saved_default_keeps_the_reading_it_names_and_follows_the_app_where_it_names_none(pg):  # AC-79
    store = ProfileStore(pg)
    store.create("Mine", standard_settings().model_copy(update={"reading": "passages"}))
    store.create("Open", standard_settings().model_copy(update={"passages_per_field": 9}))
    store.make_default("Mine")
    assert read_with(resolve_picked(store, None, ProfileOverrides())[0])[0] == "passages"
    store.make_default("Open")
    assert read_with(resolve_picked(store, None, ProfileOverrides())[0]) == NEW


def test_values_read_the_earlier_way_keep_their_hash_and_the_new_way_makes_another():  # AC-80
    before = input_settings(Settings(evidence_reading="passages"))
    assert not {"evidence_reading", "checked_read_together", "checked_ask_again"} & before.keys()
    now = input_settings(Settings())
    assert (now["evidence_reading"], now["checked_read_together"], now["checked_ask_again"]) == ("checked", "all", False)


@pytest.mark.parametrize(("stored", "reading", "again"), [
    ({"evidence_max_chunks": 12}, "passages", True),  # stored before the key existed
    ({"evidence_reading": "passages"}, "passages", True),
    ({"evidence_reading": "checked"}, "checked", True),  # stored before a person could stop asking again
    ({"evidence_reading": "checked", "checked_ask_again": False}, "checked", False),
])
def test_a_resumed_run_reads_on_as_it_began(stored, reading, again):  # AC-81
    from types import SimpleNamespace

    from arp.orchestration.resume import _run_clients

    manifest = SimpleNamespace(run_id="r", run_type="xbrl_fetch", params={}, model_settings=dict)
    store = SimpleNamespace(get_input=lambda _run, _name: stored)
    settings = _run_clients(Settings(), manifest, store, None, None)[0]
    assert (settings.evidence_reading, settings.checked_ask_again) == (reading, again)


def test_the_extractor_may_be_any_model_where_no_second_model_checks_it():  # AC-82
    ProfileSettings(**standard_settings().model_dump() | {"model": "gemini-helium"})
    with pytest.raises(ValueError, match="differ from the verifier"):
        ProfileSettings(**standard_settings().model_dump() | {"model": "gemini-helium", "second_model": True})


@pytest.mark.parametrize(("changed", "calls"), [
    ({}, 1), ({"second_model": "open"}, 1), ({"second_model": True}, 1 + 28), ({"fields_per_call": 10}, 3),
    ({"reading": "passages", "batch_size": 8}, 4 + 28), ({"reading": "passages", "second_model": False}, 28),
])
def test_the_estimate_counts_a_check_only_where_a_second_model_makes_one(changed, calls):  # AC-83
    assert value_calls(Settings(), standard_settings().model_copy(update=changed), 28) == calls
