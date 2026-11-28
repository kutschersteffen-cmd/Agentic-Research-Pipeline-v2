"""Area 3 (Feature 3 / PR F3): EXIOBASE Sectors Replace ICIO (#343), Leaf NACE & Migration."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_schema import ensure_schema
from arp.db.runs import RunStore
from arp.schemas.common import CompanyRef, JobStatus, RunManifest
from arp.storage.portfolio_store import PortfolioStore
from tests.e2e_roadmap.conftest import clear_runtime_caches
from tests.e2e_roadmap.helpers import build_fixture_value_chain

OLD_FORMAT_SUBSTR = "core_isic_codes (ICIO) is no longer supported"


def _legacy_taxonomy_doc(taxonomy_id: str = "tax_legacy", version: int = 1, icio_code: str = "B07") -> dict:
    return {
        "taxonomy_id": taxonomy_id,
        "name": "Legacy Mining",
        "version": version,
        "status": "ratified",
        "ratified_by": "ada",
        "ratified_at": "2026-10-01T00:00:00+00:00",
        "derivation_method": "manual",
        "created_at": "2026-10-01T00:00:00+00:00",
        "theme": {
            "theme_id": "theme_legacy",
            "name": "Legacy Mining",
            "description": "Mining theme.",
            "activities": [
                {
                    "activity_id": "act_mining",
                    "name": "Metal Ore Mining",
                    "in_scope_description": "Mining of non-ferrous metal ores.",
                    "out_of_scope_description": "Retail sales.",
                    "seed_keywords": ["copper", "ore"],
                    "core_isic_codes": [icio_code],
                    "standards_mapping": {
                        "nace": [],
                        "naics": [],
                        "sic": [],
                        "gics": [],
                        "unmapped_isic_codes": [icio_code],
                    },
                }
            ],
        },
    }


def _write_legacy_file_taxonomy(tax_dir: Path, taxonomy_id: str = "tax_legacy", icio_code: str = "B07") -> Path:
    tdir = tax_dir / taxonomy_id
    tdir.mkdir(parents=True, exist_ok=True)
    v1 = tdir / "v1.json"
    v1.write_text(json.dumps(_legacy_taxonomy_doc(taxonomy_id, 1, icio_code), indent=2), encoding="utf-8")
    (tdir / "latest.json").write_text(json.dumps({"latest_version": 1}), encoding="utf-8")
    return v1


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_exiobase_leaf_nace_exports_and_company_mapper_sectors():
    """arp.core.nace exports EXIOBASE helpers and company_mapper exposes company_nace_sectors."""
    from arp.core import nace as core_nace
    from arp.research.indirect_exposure import company_mapper
    from arp.research.indirect_exposure import nace as ie_nace
    from arp.research.value_chain import model as vc_model

    for name in ("sector_name", "nace2_to_isic4", "isic4_section", "code_set_sectors", "sector_nace2_codes"):
        assert hasattr(core_nace, name), f"missing {name} in arp.core.nace"
        assert hasattr(ie_nace, name), f"missing re-export {name} in indirect_exposure.nace"
    assert hasattr(vc_model, "sector_name")
    assert hasattr(company_mapper, "company_nace_sectors")
    sectors = core_nace.code_set_sectors("isic4", "07", "2")
    assert isinstance(sectors, (list, set, tuple)) and len(sectors) >= 1


@pytest.mark.tier1
def test_t1_exiobase_migrate_single_file_converts_core_and_unmapped_sectors(isolated_env, run_cli):
    """`arp io migrate-exiobase --file <path>` converts core_isic_codes & unmapped_isic_codes in place."""
    theme_file = isolated_env["runs_dir"].parent / "legacy_theme.json"
    theme_file.write_text(json.dumps(_legacy_taxonomy_doc()["theme"], indent=2), encoding="utf-8")
    untouched = _write_legacy_file_taxonomy(isolated_env["taxonomies_dir"], "tax_untouched")
    before_untouched = untouched.read_text(encoding="utf-8")

    res = run_cli("io", "migrate-exiobase", "--file", str(theme_file))
    assert res.exit_code == 0, res.output
    assert "1 changed" in res.output

    migrated = json.loads(theme_file.read_text(encoding="utf-8"))
    act = migrated["activities"][0]
    assert "core_isic_codes" not in act
    assert isinstance(act["core_sectors"], list) and len(act["core_sectors"]) >= 1
    assert "unmapped_isic_codes" not in act["standards_mapping"]
    assert act["standards_mapping"]["unmapped_sectors"] == act["core_sectors"]
    assert untouched.read_text(encoding="utf-8") == before_untouched


@pytest.mark.tier1
def test_t1_exiobase_migrate_converts_both_file_and_postgres_taxonomies(isolated_pg_db, isolated_env, run_cli, api_client):
    """`arp io migrate-exiobase` migrates file-backed v*.json AND Postgres JsonDocumentRepo taxonomy_versions."""
    ensure_schema(isolated_pg_db)
    v1_file = _write_legacy_file_taxonomy(isolated_env["taxonomies_dir"], "tax_file_1")
    repo_versions = JsonDocumentRepo(isolated_pg_db, "taxonomy_versions")
    repo_latest = JsonDocumentRepo(isolated_pg_db, "taxonomy_latest")
    repo_versions.put("tax_pg_1:v1", _legacy_taxonomy_doc("tax_pg_1", 1, "B07"))
    repo_latest.put("tax_pg_1", {"latest_version": 1})

    res = run_cli("io", "migrate-exiobase")
    assert res.exit_code == 0, res.output
    assert "changed" in res.output

    file_doc = json.loads(v1_file.read_text(encoding="utf-8"))
    assert file_doc["status"] == "ratified"
    assert file_doc["ratified_by"] == "ada"
    assert "core_isic_codes" not in file_doc["theme"]["activities"][0]
    assert len(file_doc["theme"]["activities"][0]["core_sectors"]) >= 1

    pg_doc = repo_versions.get("tax_pg_1:v1")
    assert pg_doc is not None
    assert "core_isic_codes" not in pg_doc["theme"]["activities"][0]
    assert len(pg_doc["theme"]["activities"][0]["core_sectors"]) >= 1

    r = api_client.get("/api/taxonomies/tax_pg_1")
    assert r.status_code == 200, r.text
    assert len(r.json()["theme"]["activities"][0]["core_sectors"]) >= 1


@pytest.mark.tier1
def test_t1_exiobase_value_chain_codes_returns_163_exiobase_sectors(api_client, set_principal):
    """GET /api/value-chain/codes returns 163 EXIOBASE Sector objects starting with paddy rice."""
    set_principal("viewer", "vic", "Vic")
    r = api_client.get("/api/value-chain/codes")
    assert r.status_code == 200, r.text
    items = r.json()
    assert len(items) == 163
    assert items[0] == {"name": "Cultivation of paddy rice"}
    assert all(set(item.keys()) == {"name"} for item in items)


@pytest.mark.tier1
def test_t1_exiobase_put_company_split_link_and_csv_import(
    tmp_path, monkeypatch, isolated_pg_db, isolated_env, api_client, set_principal, run_cli
):
    """PUT /api/value-chain/links/company/{id} and `arp io links import` accept EXIOBASE sector splits."""
    ensure_schema(isolated_pg_db)
    vc_dir = build_fixture_value_chain(tmp_path, run_cli)
    monkeypatch.setenv("ARP_VALUE_CHAIN_DIR", str(vc_dir))
    clear_runtime_caches()

    pstore = PortfolioStore(isolated_env["portfolios_dir"])
    pstore.save_company(CompanyRef(company_id="comp_exio_1", name="Exio One", country="DE"))
    pstore.save_company(CompanyRef(company_id="comp_exio_2", name="Exio Two", country="DE"))

    set_principal("analyst", "alice", "Alice")
    codes = api_client.get("/api/value-chain/codes").json()
    s0, s1 = codes[0]["name"], codes[1]["name"]

    body = {"kind": "split", "parts": [{"sectors": [s0], "share": 0.6}, {"sectors": [s1], "share": 0.4}]}
    put_res = api_client.put("/api/value-chain/links/company/comp_exio_1", json=body)
    assert put_res.status_code == 200, put_res.text
    got = api_client.get("/api/value-chain/links/company/comp_exio_1")
    assert got.status_code == 200, got.text
    assert got.json()["rule"]["parts"] == body["parts"]

    csv_file = isolated_env["runs_dir"].parent / "links.csv"
    csv_file.write_text(f"company_id,sector,share\ncomp_exio_2,{s0},1.0\n", encoding="utf-8")
    imp = run_cli("io", "links", "import", str(csv_file))
    assert imp.exit_code == 0, imp.output


@pytest.mark.tier1
def test_t1_exiobase_legacy_run_results_upgrade_icio_edition_to_io_edition(isolated_pg_db, isolated_env, api_client, set_principal):
    """GET /api/themes/runs/{id}/results upgrades legacy indirect_exposure.icio_edition to io_edition."""
    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    run_id = "run_legacy_icio_1"
    store.save_manifest(
        RunManifest(
            run_id=run_id,
            run_type="theme",
            status=JobStatus.COMPLETED,
            created_at="2026-10-01T00:00:00+00:00",
            company_count=1,
            params={},
        )
    )
    store.save_companies(run_id, [CompanyRef(company_id="c1", name="Legacy Co")])
    store.append_result(
        run_id,
        {
            "company_id": "c1",
            "name": "Legacy Co",
            "company_matches": [
                {
                    "company_id": "c1",
                    "name": "Legacy Co",
                    "activity_id": "act_1",
                    "activity_name": "Mining",
                    "verdict": "include",
                    "confidence": 0.8,
                    "exposure_estimate": "significant",
                    "adjudicator_rationale": "Legacy ICIO run match.",
                    "indirect_exposure": {
                        "icio_edition": "OECD_ICIO_2023",
                        "code_scheme": "icio",
                        "company_code": "B07",
                        "score": 0.42,
                    },
                }
            ],
        },
    )

    set_principal("viewer", "vic", "Vic")
    r = api_client.get(f"/api/themes/runs/{run_id}/results")
    assert r.status_code == 200, r.text
    ie = r.json()["results"][0]["indirect_exposure"]
    assert ie["io_edition"] == "OECD_ICIO_2023"
    assert ie["code_scheme"] == "icio"


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_exiobase_migrate_aborts_before_write_on_unknown_icio_code(isolated_env, run_cli):
    """Unknown ICIO code exits 1 with exact stderr and leaves all files byte-for-byte untouched."""
    bad = _write_legacy_file_taxonomy(isolated_env["taxonomies_dir"], "tax_bad", icio_code="ZZZ_NOPE")
    good = _write_legacy_file_taxonomy(isolated_env["taxonomies_dir"], "tax_good", icio_code="B07")
    before_bad = bad.read_text(encoding="utf-8")
    before_good = good.read_text(encoding="utf-8")

    res = run_cli("io", "migrate-exiobase")
    assert res.exit_code == 1
    assert "unknown ICIO code 'ZZZ_NOPE'" in res.output
    assert bad.read_text(encoding="utf-8") == before_bad
    assert good.read_text(encoding="utf-8") == before_good


@pytest.mark.tier2
def test_t2_exiobase_migrate_dry_run_and_idempotent_second_run(isolated_env, run_cli):
    """--dry-run writes nothing, and a second migration run outputs '0 changed'."""
    v1 = _write_legacy_file_taxonomy(isolated_env["taxonomies_dir"], "tax_idem", icio_code="B07")
    before = v1.read_text(encoding="utf-8")

    dry = run_cli("io", "migrate-exiobase", "--dry-run")
    assert dry.exit_code == 0, dry.output
    assert "1 changed" in dry.output
    assert v1.read_text(encoding="utf-8") == before

    first = run_cli("io", "migrate-exiobase")
    assert first.exit_code == 0, first.output
    after_first = v1.read_text(encoding="utf-8")
    assert after_first != before

    second = run_cli("io", "migrate-exiobase")
    assert second.exit_code == 0, second.output
    assert "0 changed" in second.output
    assert v1.read_text(encoding="utf-8") == after_first


@pytest.mark.tier2
def test_t2_exiobase_api_returns_422_old_format_message_on_core_isic_codes(isolated_pg_db, api_client, set_principal):
    """POST and GET /api/taxonomies reject unmigrated core_isic_codes with HTTP 422 OLD_FORMAT_MESSAGE."""
    from arp.schemas.thematic import OLD_FORMAT_MESSAGE

    ensure_schema(isolated_pg_db)
    set_principal("analyst", "alice", "Alice")
    payload = {
        "name": "Unmigrated",
        "theme": _legacy_taxonomy_doc()["theme"],
    }
    post_res = api_client.post("/api/taxonomies", json=payload)
    assert post_res.status_code == 422, post_res.text
    assert OLD_FORMAT_MESSAGE in json.dumps(post_res.json()["detail"])

    JsonDocumentRepo(isolated_pg_db, "taxonomy_versions").put("tax_old_pg:v1", _legacy_taxonomy_doc("tax_old_pg"))
    JsonDocumentRepo(isolated_pg_db, "taxonomy_latest").put("tax_old_pg", {"latest_version": 1})
    get_res = api_client.get("/api/taxonomies/tax_old_pg")
    assert get_res.status_code == 422, get_res.text
    assert OLD_FORMAT_MESSAGE in json.dumps(get_res.json()["detail"])


@pytest.mark.tier2
def test_t2_exiobase_cli_rejects_unmigrated_theme_with_exit_1(isolated_pg_db, isolated_env, run_cli):
    """`arp theme classify-sectors` exits 1 with OLD_FORMAT_MESSAGE on unmigrated theme JSON."""
    ensure_schema(isolated_pg_db)
    theme_file = isolated_env["runs_dir"].parent / "old_theme.json"
    out_file = isolated_env["runs_dir"].parent / "classified_out.json"
    theme_file.write_text(json.dumps(_legacy_taxonomy_doc()["theme"]), encoding="utf-8")
    res = run_cli("theme", "classify-sectors", "--theme", str(theme_file), "--out", str(out_file))
    assert res.exit_code == 1
    assert OLD_FORMAT_SUBSTR in res.output


@pytest.mark.tier2
def test_t2_exiobase_split_link_validation_422_exact_messages(
    tmp_path, monkeypatch, isolated_pg_db, isolated_env, api_client, set_principal, run_cli
):
    """PUT /api/value-chain/links/company/{id} rejects invalid sector split rules with exact 422 details."""
    ensure_schema(isolated_pg_db)
    vc_dir = build_fixture_value_chain(tmp_path, run_cli)
    monkeypatch.setenv("ARP_VALUE_CHAIN_DIR", str(vc_dir))
    clear_runtime_caches()
    PortfolioStore(isolated_env["portfolios_dir"]).save_company(
        CompanyRef(company_id="comp_bad_split", name="Bad Split Co", country="DE")
    )

    set_principal("analyst", "alice", "Alice")
    codes = api_client.get("/api/value-chain/codes").json()
    s0 = codes[0]["name"]

    cases = [
        ({"kind": "split", "parts": [{"icio_code": "B07", "share": 1.0}]}, "each part needs sectors and a numeric share"),
        ({"kind": "split", "parts": [{"sectors": [], "share": 1.0}]}, "sectors must not be empty"),
        ({"kind": "split", "parts": [{"sectors": ["Not a real sector"], "share": 1.0}]}, "unknown sector 'Not a real sector'"),
        ({"kind": "split", "parts": [{"sectors": [s0, s0], "share": 1.0}]}, f"duplicate sector '{s0}'"),
        ({"kind": "split", "parts": [{"sectors": [s0], "share": 0.0}]}, "share must be > 0"),
        ({"kind": "split", "parts": [{"sectors": [s0], "share": 0.5}]}, "shares must sum to 1"),
    ]
    for body, expected_detail in cases:
        res = api_client.put("/api/value-chain/links/company/comp_bad_split", json=body)
        assert res.status_code == 422, f"body={body} got {res.status_code} {res.text}"
        assert expected_detail in json.dumps(res.json()["detail"]), f"expected {expected_detail!r} in {res.json()}"


@pytest.mark.tier2
def test_t2_exiobase_old_csv_header_rejected_and_empty_legacy_codes_migrate_cleanly(
    tmp_path, monkeypatch, isolated_env, run_cli
):
    """`arp io links import` rejects old icio_code CSV header, while 5 empty legacy ICIO codes migrate to []."""
    vc_dir = build_fixture_value_chain(tmp_path, run_cli)
    monkeypatch.setenv("ARP_VALUE_CHAIN_DIR", str(vc_dir))
    clear_runtime_caches()

    bad_csv = isolated_env["runs_dir"].parent / "old_links.csv"
    bad_csv.write_text("company_id,icio_code,share\nc1,B07,1.0\n", encoding="utf-8")
    res = run_cli("io", "links", "import", str(bad_csv))
    assert res.exit_code == 1
    assert "header must be company_id,sector,share" in res.output

    legacy_file = isolated_env["runs_dir"].parent / "empty_legacy.json"
    theme = _legacy_taxonomy_doc()["theme"]
    theme["activities"][0]["core_isic_codes"] = ["B09", "C21", "C301", "H53", "J58T60"]
    theme["activities"][0]["standards_mapping"]["unmapped_isic_codes"] = ["B09"]
    legacy_file.write_text(json.dumps(theme), encoding="utf-8")

    mig = run_cli("io", "migrate-exiobase", "--file", str(legacy_file))
    assert mig.exit_code == 0, mig.output
    data = json.loads(legacy_file.read_text(encoding="utf-8"))
    assert data["activities"][0]["core_sectors"] == []
