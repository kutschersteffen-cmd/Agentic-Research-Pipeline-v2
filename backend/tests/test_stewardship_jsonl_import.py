"""Tests for Feature F04: idempotent 6-source stewardship JSONL -> Postgres importer and CLI."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

import pytest
from typer.testing import CliRunner

from arp.cli import app as cli_app
from arp.db.models import Company, CompanyIdentifier
from arp.db.session import transaction
from arp.stewardship.import_jsonl import import_stewardship_jsonl
from arp.stewardship.notes import NoteLog
from arp.stewardship.policies import PolicyStore
from arp.stewardship.programmes import ProgrammeLog
from arp.stewardship.tiers import PickStore, TierStore
from arp.stewardship.trigger_store import TriggerStore, trigger_id
from arp.stewardship.worklist import SelectionLog

pytestmark = pytest.mark.usefixtures("pg")


def _write_jsonl(path: Path, rows: list[dict | str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [r if isinstance(r, str) else json.dumps(r, ensure_ascii=False) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _populate_all_six_stores(root: Path, issuer_id: str = "SYN01") -> None:
    # 1. Programmes
    _write_jsonl(
        root / "programmes" / "events.jsonl",
        [
            {"event": "created", "programme_id": "water", "name": "Water Stewardship", "by": "alice", "at": "2026-09-01T10:00:00+00:00"},
            {"event": "proposed", "programme_id": "climate", "issuer_id": issuer_id, "company": "Alpha AG", "by": "alice", "at": "2026-09-02T10:00:00+00:00"},
            {"event": "confirmed", "programme_id": "climate", "issuer_id": issuer_id, "by": "bob", "at": "2026-09-03T10:00:00+00:00"},
        ],
    )
    # 2. Tiers & bilateral picks
    _write_jsonl(
        root / "tier_assignments.jsonl",
        [
            {
                "issuer_id": issuer_id,
                "name": "Alpha AG",
                "tier": "bilateral",
                "rule": "top_weight",
                "reason": "Weight > 1%",
                "inputs": {"holding": {"index_weight_pct": 1.5}},
                "confirmed_by": "alice",
                "assigned_at": "2026-09-04T10:00:00+00:00",
            }
        ],
    )
    _write_jsonl(
        root / "bilateral_picks.jsonl",
        [
            {"issuer_id": issuer_id, "event": "picked", "reason": "AGM priority", "by": "alice", "at": "2026-09-05T10:00:00+00:00"}
        ],
    )
    # 3. Policies (house + client + theme)
    pol_dir = root / "policies" / "priority_weights"
    pol_dir.mkdir(parents=True, exist_ok=True)
    default_weights = PolicyStore(root).active("priority_weights")
    (pol_dir / "v1.json").write_text(
        json.dumps(
            {
                "version": 1,
                "note": "Initial weight tweak",
                "created_by": "alice",
                "created_at": "2026-09-06T10:00:00+00:00",
                "content": default_weights,
            }
        ),
        encoding="utf-8",
    )
    _write_jsonl(
        pol_dir / "activations.jsonl",
        [{"version": 1, "approved_by": "bob", "approved_at": "2026-09-07T10:00:00+00:00"}],
    )
    # 4. Notes
    _write_jsonl(
        root / "notes" / "notes.jsonl",
        [
            {
                "note_id": "note_imp_1",
                "company_id": issuer_id,
                "text": "CFO confirmed 2030 coal exit.",
                "by": "alice",
                "at": "2026-09-08T10:00:00+00:00",
                "scope": "house",
            }
        ],
    )
    # 5. Triggers
    tid = trigger_id(issuer_id, "clti_laggard")
    _write_jsonl(
        root / "triggers" / "events.jsonl",
        [
            {
                "event": "run",
                "month": "2026-09",
                "at": "2026-09-09T10:00:00+00:00",
                "triggers": [
                    {
                        "issuer_id": issuer_id,
                        "company": "Alpha AG",
                        "sector": "Utilities",
                        "type": "climate",
                        "theme": "climate_transition",
                        "severity": "high",
                        "rule": "clti_laggard",
                        "reason": "Low transition score",
                    }
                ],
            },
            {
                "event": "transition",
                "trigger_id": tid,
                "status": "acknowledged",
                "decided_by": "alice",
                "reason": "In review",
                "at": "2026-09-10T10:00:00+00:00",
            },
        ],
    )
    # 6. Worklist selection logs
    _write_jsonl(
        root / "selection" / "2026-Q3" / "house.jsonl",
        [
            {"event": "added", "issuer_id": issuer_id, "company": "Alpha AG", "by": "alice", "at": "2026-09-11T10:00:00+00:00", "weights_version": 1},
            {"event": "confirmed", "issuer_id": issuer_id, "by": "bob", "at": "2026-09-12T10:00:00+00:00", "weights_version": 1},
        ],
    )


def test_import_all_six_sources_idempotent_and_survives_jsonl_deletion(pg, tmp_path):
    cuuid = uuid.uuid4()
    with transaction(pg) as s:
        s.add(Company(id=cuuid, name="Alpha AG"))
        s.flush()
        s.add(CompanyIdentifier(company_id=cuuid, scheme="INTERNAL", value="SYN01"))
        s.add(CompanyIdentifier(company_id=cuuid, scheme="ISIN", value="DE000ALPHA01"))

    streams = tmp_path / "streams"
    _populate_all_six_stores(streams, issuer_id="SYN01")

    r1 = import_stewardship_jsonl(pg, streams)
    assert r1.counts == {
        "programmes": 1,
        "programme_events": 2,
        "tier_assignments": 1,
        "bilateral_picks": 1,
        "policy_versions": 1,
        "policy_activations": 1,
        "notes": 1,
        "triggers": 1,
        "selection_rows": 1,
    }
    assert r1.skipped_malformed == []
    assert r1.unresolved_issuers == []

    # 2x and 3x re-runs are completely idempotent
    r2 = import_stewardship_jsonl(pg, streams)
    r3 = import_stewardship_jsonl(pg, streams)
    zeros = dict.fromkeys(r1.counts, 0)
    assert r2.counts == zeros
    assert r3.counts == zeros

    # Delete source JSONL files completely: Postgres stores still serve everything
    shutil.rmtree(streams)
    assert not streams.exists()

    assert any(p["programme_id"] == "water" for p in ProgrammeLog(streams).programmes())
    assert ProgrammeLog(streams).programme("climate")["confirmed"] == 1
    assert TierStore(streams).latest()["SYN01"]["tier"] == "bilateral"
    assert PickStore(streams).standing()[0]["issuer_id"] == "SYN01"
    assert PolicyStore(streams).active_version("priority_weights") == 1
    assert NoteLog(streams).notes("SYN01")[0]["text"] == "CFO confirmed 2030 coal exit."
    assert TriggerStore(streams).list_triggers("acknowledged")[0].issuer_id == "SYN01"
    assert SelectionLog(streams).rows("2026-Q3")[0]["status"] == "confirmed"


def test_incremental_append_duplicate_dedup_and_malformed_lines(pg, tmp_path):
    streams = tmp_path / "streams"
    note_row = {
        "note_id": "note_1",
        "company_id": "UNKNOWN_CO",
        "text": "First note",
        "by": "alice",
        "at": "2026-09-01T00:00:00+00:00",
        "scope": "house",
    }
    _write_jsonl(
        streams / "notes" / "notes.jsonl",
        [
            "not-valid-json{",
            note_row,
            note_row,  # duplicate line
            {"company_id": "UNKNOWN_CO", "text": "Model note", "by": "model", "at": "2026-09-01T00:00:00+00:00"},
        ],
    )

    r1 = import_stewardship_jsonl(pg, streams)
    assert r1.counts["notes"] == 1
    assert r1.skipped_duplicates == 1
    assert len(r1.skipped_malformed) == 2
    assert r1.unresolved_issuers == ["UNKNOWN_CO"]

    # Incremental append of a 2nd note imports only the new line
    with (streams / "notes" / "notes.jsonl").open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "note_id": "note_2",
                    "company_id": "UNKNOWN_CO",
                    "text": "Second note",
                    "by": "bob",
                    "at": "2026-09-02T00:00:00+00:00",
                    "scope": "house",
                }
            )
            + "\n"
        )
    r2 = import_stewardship_jsonl(pg, streams)
    assert r2.counts["notes"] == 1
    assert len(NoteLog(streams).notes("UNKNOWN_CO")) == 2


def test_strict_companies_quarantines_unknown_and_dry_run_rolls_back(pg, tmp_path):
    streams = tmp_path / "streams"
    _populate_all_six_stores(streams, issuer_id="GHOST_CO")

    strict_report = import_stewardship_jsonl(pg, streams, strict_companies=True)
    assert strict_report.counts["notes"] == 0
    assert strict_report.counts["tier_assignments"] == 0
    assert "GHOST_CO" in strict_report.unresolved_issuers

    dry = import_stewardship_jsonl(pg, streams, dry_run=True)
    assert dry.dry_run is True
    assert dry.counts["notes"] == 1
    assert NoteLog(streams).notes("GHOST_CO") == []


def test_cli_import_stewardship_empty_dir_and_populated_dir(pg, tmp_path):
    runner = CliRunner()
    empty_dir = tmp_path / "does_not_exist"
    res_empty = runner.invoke(cli_app, ["db", "import-stewardship", "--streams-dir", str(empty_dir)])
    assert res_empty.exit_code == 0, res_empty.output

    streams = tmp_path / "streams"
    _populate_all_six_stores(streams, issuer_id="SYN01")
    res_pop = runner.invoke(cli_app, ["db", "import-stewardship", "--streams-dir", str(streams)])
    assert res_pop.exit_code == 0, res_pop.output
    assert "Imported stewardship stores:" in res_pop.output
    assert "notes=1" in res_pop.output
