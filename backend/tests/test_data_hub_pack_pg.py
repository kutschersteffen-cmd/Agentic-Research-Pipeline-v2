"""The data package after a release (spec `data-hub`, AC-110 and AC-111): it carries the released state, and the update
scripts of its README still write."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

import pytest
from sqlalchemy import text

from arp.db.session import transaction
from tests.data_hub_helpers import NEW, SAP, SIEMENS, data_hub, esg_file, holdings_file
from tests.test_demo_pack_pg import _database, _settings, demo_pack

pytestmark = pytest.mark.skipif(shutil.which("pg_dump") is None or shutil.which("psql") is None, reason="needs pg_dump and psql")

# written as the scripts of the data package are: SQL and the app's own store, against ARP_POSTGRES_DSN
UPDATE_SCRIPT = """
from sqlalchemy import text
from arp.config import get_settings
from arp.db.session import transaction
from arp.schemas.portfolio import DataPointObservation
from arp.storage.portfolio_store_factory import build_portfolio_store

with transaction() as s:
    s.execute(text("UPDATE companies SET sector = 'Industrials' WHERE name = 'Siemens'"))
build_portfolio_store(get_settings()).append_observation(DataPointObservation(
    company_id="c_siemens", field_id="climate_scope1_tco2e", field_name="Scope 1", value=77, period="2026-12", source="internal_api"))
"""


@pytest.fixture
def released(pg):
    with data_hub(pg) as hub:
        rows = [(SIEMENS, "Siemens", 70), (SAP, "SAP", 30)]
        hub.load(holdings_file(P1=rows, P2=rows))
        hub.load(esg_file(c_siemens=5, c_sap=6), "esg", as_of=NEW)
        hub.release()
        yield hub


def test_a_package_made_after_a_release_brings_the_released_state(released, tmp_path, monkeypatch):
    monkeypatch.setattr(demo_pack, "COUNTS", ("companies",))  # an import checks that a real package has runs and documents
    pack = tmp_path / "pack.tar.gz"
    assert demo_pack.export(_settings(released.dsn, tmp_path / "from"), pack) == 0
    state, figures, data = released.state(), released.get(f"/states/{released.state()['in_use']['state_id']}/compare"), released.in_use()
    with _database(None) as target:
        monkeypatch.setenv("ARP_POSTGRES_DSN", target)
        assert demo_pack.import_pack(_settings(target, tmp_path / "to"), pack) == 0
        released.dsn = target
        released.settings = released.settings.model_copy(update={"postgres_dsn": target})
        assert released.state() == state
        assert released.get(f"/states/{state['in_use']['state_id']}/compare") == figures
        assert released.in_use() == data
        state_id = state["in_use"]["state_id"]
        released.step(state_id, "go-back", reason="Wrong file")  # its journal came along


def test_an_update_script_of_the_package_still_writes_after_a_release(released):
    done = subprocess.run([sys.executable, "-c", UPDATE_SCRIPT], env={**os.environ, "ARP_POSTGRES_DSN": released.dsn}, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    with transaction(released.dsn) as s:
        assert s.scalar(text("SELECT sector FROM companies WHERE name = 'Siemens'")) == "Industrials"
        assert s.scalar(text("SELECT COUNT(*) FROM portfolio_observations WHERE payload->>'value' IN ('77', '77.0')")) == 1
