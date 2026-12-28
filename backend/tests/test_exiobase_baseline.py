"""Migrated ICIO data gives the numbers recorded before the change (Baseline B, AC-18, AC-19, AC-20, AC-44)."""

import json
from pathlib import Path

import pytest

from arp.config import Settings
from arp.research.indirect_exposure.exposure import compute_indirect_exposure
from arp.research.indirect_exposure.factory import resolve_indirect_exposure_model
from arp.research.indirect_exposure.migrate import icio_sectors

BASELINE = json.loads((Path(__file__).parent / "fixtures" / "icio_baseline.json").read_text())


def test_c9_exposure_match_baseline():  # AC-19, AC-20, AC-44
    model = resolve_indirect_exposure_model(Settings(), use_sample=True)
    r = compute_indirect_exposure(
        "c9", "", model, set(icio_sectors("B07")), model.edition_label, country="DE", nace=("nace2", "24.44", "2")
    )
    assert r.upstream_exposure == pytest.approx(BASELINE["c9"]["upstream_exposure"], abs=1e-12)
    assert r.downstream_exposure == pytest.approx(BASELINE["c9"]["downstream_exposure"], abs=1e-12)
    assert (r.code_scheme, r.isic_code) == ("nace2", "24.44")
    assert r.critical_input is True is BASELINE["c9"]["critical_input"]
