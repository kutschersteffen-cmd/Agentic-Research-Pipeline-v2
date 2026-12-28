"""The layers of a stored theme run, as `arp theme layers` and the agent read them (`load_run_layers`)."""

from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from arp.cli.theme import theme_app
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.research.exposure_layers import LayerSettingsError, load_run_layers, parse_as_of
from arp.schemas.common import RunManifest
from tests.theme_layers_helpers import fixture_f, make_theme_run


def _import(csv):
    assert CliRunner().invoke(theme_app, ["edges", "import", "--csv", str(csv)]).exit_code == 0


def _layers(run_store, run_id="R", as_of="2024-06-30"):
    settings = Settings()
    with transaction(require_dsn(settings)) as session:
        return load_run_layers(settings, session, run_store, run_id, parse_as_of(as_of))


def test_settings_and_rows(run_store, tmp_path):
    keys, csv = fixture_f(run_store, tmp_path)
    _import(csv)
    params, rows = _layers(run_store)
    assert (params.w1, params.w2, params.w3) == (0.45, 0.35, 0.2)
    assert (params.decay, params.max_hops, params.pure_play_threshold) == (0.85, 2, 0.5)
    assert [r.issuer_key for r in rows] == [keys[n] for n in ("A", "B", "S1", "S2", "C")]
    a, s2 = rows[0], rows[3]
    assert (a.name, a.in_run, a.l1, a.l2, a.l3, a.pure_play, a.status, a.rank, a.l2_via) == (
        "A", True, 0.6, None, None, True, "scored", 1, None)
    assert a.score == pytest.approx(0.27)
    assert (round(s2.l2, 4), round(s2.score, 4), s2.rank, s2.l2_via) == (0.0867, 0.0303, 4, [keys["S2"], keys["S1"], keys["A"]])


def test_before_publication_lists_run_only(run_store, tmp_path):
    keys, csv = fixture_f(run_store, tmp_path)
    _import(csv)
    assert [r.issuer_key for r in _layers(run_store, as_of="2024-02-01")[1]] == [keys[n] for n in ("A", "B", "C")]


def test_an_unknown_run_and_a_run_of_another_type_are_refused(run_store):
    run_store.save_manifest(RunManifest(run_id="ext1", run_type="extraction"))
    for run_id in ("nope", "ext1"):
        with pytest.raises(LookupError, match=f"unknown theme run '{run_id}'"):
            _layers(run_store, run_id=run_id)


def test_as_of_is_a_date_and_defaults_to_today():
    with pytest.raises(ValueError, match="as_of must be a date in YYYY-MM-DD form"):
        parse_as_of("30.06.2024")
    assert parse_as_of(None) == datetime.now(UTC).date()


def test_a_bad_setting_names_itself(run_store, tmp_path, monkeypatch):
    fixture_f(run_store, tmp_path)
    monkeypatch.setenv("ARP_THEME_LAYER_DECAY", "0")
    with pytest.raises(LayerSettingsError, match="ARP_THEME_LAYER_DECAY"):
        _layers(run_store)


def test_no_edges_gives_the_run_companies_only(run_store, tmp_path):
    keys = fixture_f(run_store, tmp_path)[0]
    assert [r.issuer_key for r in _layers(run_store)[1]] == [keys[n] for n in ("A", "B", "C")]


def test_run_without_saved_companies_is_empty(run_store):
    run_store.save_manifest(RunManifest(run_id="old", run_type="theme"))
    assert _layers(run_store, run_id="old")[1] == []


def test_two_include_matches_take_the_highest(run_store):
    keys = make_theme_run(run_store, "M1", {"M": [(0.20, "catalogue"), (0.50, "extracted")]})
    row = _layers(run_store, run_id="M1")[1][0]
    assert (row.issuer_key, row.l1, round(row.score, 4)) == (keys["M"], 0.5, 0.225)
