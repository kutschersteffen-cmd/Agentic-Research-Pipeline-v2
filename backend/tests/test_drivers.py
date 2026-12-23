"""theme-drivers slice 1: driver store, links, four-eyes review, `arp drivers` (rows AC-1 to AC-18).

Real Postgres through the app's router; taxonomy T v1 with a small approved graph on a file-backed TaxonomyStore.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from typer.testing import CliRunner

from arp.api import deps
from arp.api.auth import Principal, authorize, current_user
from arp.api.main import app
from arp.cli import app as cli
from arp.db import models as m
from arp.db.postgres_models import DriverLinkModel, ThemeGraphModel, ThemeGraphNodeModel
from arp.db.session import transaction
from arp.domains.rd_lab.drivers import JURISDICTIONS
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

S = {"url": "https://eur-lex.europa.eu/x", "quote": "q", "location": "Art. 1"}
ITEM = {"sources": [], "proposer": {"kind": "user", "id": "u"}, "methodology_version": "v1"}
CBAM = {"key": "cbam", "kind": "regulation", "title": "CBAM", "jurisdiction": "EU", "stage": "in_effect", "source": S}
USERS = {r: Principal(user_id=f"u_{r}", name=r, role=r) for r in ("viewer", "analyst", "approver")}
USERS["analyst2"] = Principal(user_id="u_analyst2", name="a2", role="analyst")


@pytest.fixture
def world(pg, tmp_path):
    from datetime import UTC, datetime

    store = TaxonomyStore(pg)
    tid = store.create("T", ThemeDefinition(name="T", description="d", activities=[]), DerivationMethod.MANUAL).taxonomy_id
    now = datetime(2026, 12, 1, tzinfo=UTC)
    with transaction() as s:
        s.add(ThemeGraphModel(taxonomy_id=tid, taxonomy_version=1, created_by="t"))
        s.flush()
        s.add_all([ThemeGraphNodeModel(taxonomy_id=tid, taxonomy_version=1, node_id=n, kind=k, name=n.upper(), status=st,
                                       proposed_at=now, **ITEM)
                   for n, k, st in (("th", "Theme", "approved"), ("m1", "InputMaterial", "approved"), ("gone", "Application", "rejected"))])
        s.add(m.BackboneCode(scheme="HS2022", code="7208.10", label="Hot-rolled steel", level=6, parent_code=None, source="s"))
    app.dependency_overrides[deps.get_taxonomy_store] = lambda: store
    app.dependency_overrides.pop(authorize, None)  # these tests exercise the roles
    app.dependency_overrides[current_user] = lambda: USERS["analyst"]
    yield type("W", (), {"tid": tid, "client": TestClient(app), "store": store})
    app.dependency_overrides.clear()


def as_(role: str):
    app.dependency_overrides[current_user] = lambda: USERS[role]


def node_link(w, **over) -> dict:
    return {"target": "node", "taxonomy_id": w.tid, "version": 1, "node_id": "m1", "direction": "negative",
            "mechanism": "cost", "band": "strong", "rationale": "r", "evidence": S, **over}


def code_link(**over) -> dict:
    return {"target": "code", "scheme": "HS2022", "code": "7208.10", "direction": "negative", "mechanism": "cost",
            "band": "medium", "rationale": "r", "evidence": S, **over}


def test_iso_list_has_the_249_assigned_codes():
    assert len(JURISDICTIONS) == 249 + 2


def test_a_driver_is_created_read_listed_and_changed(world):  # AC-3, AC-4, AC-6, AC-15b
    c = world.client
    r = c.post("/api/drivers", json=CBAM)
    assert r.status_code == 201
    assert (r.json()["driver_id"], r.json()["keywords"], r.json()["created_by"], r.json()["updated_by"]) == (
        "drv_cbam", [], "u_analyst", None)
    assert c.post("/api/drivers", json=CBAM).json() == {"detail": "driver exists"}
    as_("analyst2")
    r = c.patch("/api/drivers/drv_cbam", json={"stage": "adopted", "stage_date": "2023-05-10"})
    assert (r.status_code, r.json()["stage"], r.json()["stage_date"], r.json()["updated_by"]) == (200, "adopted", "2023-05-10", "u_analyst2")
    for key, title in (("b", "b"), ("a", "A")):
        c.post("/api/drivers", json={**CBAM, "key": key, "title": title})
    assert [d["title"] for d in c.get("/api/drivers").json()] == ["A", "b", "CBAM"]


@pytest.mark.parametrize(("over", "detail"), [
    ({"key": "CBAM!"}, "bad key"),
    ({"kind": "rumour"}, "unknown kind rumour"),
    ({"kind": "rumour", "stage": "maybe"}, "unknown kind rumour"),
    ({"stage": "maybe"}, "unknown stage maybe"),
    ({"jurisdiction": "Europe"}, "unknown jurisdiction Europe"),
    ({"jurisdiction": "de"}, "unknown jurisdiction de"),
    ({"title": "x" * 201}, "title must be 1 to 200 characters"),
    ({"source": {**S, "url": "http://x"}}, "source needs url, quote and location"),
    ({"source": {**S, "quote": " "}}, "source needs url, quote and location"),
])
def test_a_bad_driver_is_refused_with_the_exact_message(world, over, detail):  # AC-5 to AC-5h
    r = world.client.post("/api/drivers", json={**CBAM, **over})
    assert (r.status_code, r.json()["detail"]) == (422, detail)
    assert world.client.get("/api/drivers").json() == []


def test_roles_and_unknown_drivers(world):  # AC-5f, AC-5i, AC-5j, AC-6b
    c = world.client
    c.post("/api/drivers", json=CBAM)
    as_("viewer")
    assert c.post("/api/drivers", json={**CBAM, "key": "x"}).status_code == 403
    assert [d["driver_id"] for d in c.get("/api/drivers").json()] == ["drv_cbam"]
    assert c.patch("/api/drivers/drv_cbam", json={"stage": "ended"}).status_code == 403
    as_("analyst")
    assert c.get("/api/drivers/drv_cbam").json()["stage"] == "in_effect"
    assert c.patch("/api/drivers/drv_nope", json={"stage": "ended"}).json() == {"detail": "unknown driver"}
    assert c.get("/api/drivers/drv_nope").status_code == 404
    r = c.patch("/api/drivers/drv_cbam", json={"kind": "policy"})
    assert (r.status_code, r.json()["detail"]) == (422, "kind cannot change")


def test_filters(world):  # AC-15d, AC-15e
    c = world.client
    c.post("/api/drivers", json=CBAM)
    c.post("/api/drivers", json={**CBAM, "key": "ira", "kind": "policy", "jurisdiction": "US"})
    assert [d["driver_id"] for d in c.get("/api/drivers?jurisdiction=US").json()] == ["drv_ira"]
    assert c.get("/api/drivers?kind=market").json() == []


def test_a_node_link_is_proposed_then_reviewed_by_another_approver(world):  # AC-7, AC-8, AC-8b, AC-11, AC-12, AC-12b, AC-13, AC-14, AC-15
    c = world.client
    c.post("/api/drivers", json=CBAM)
    r = c.post("/api/drivers/drv_cbam/links", json=node_link(world))
    body = r.json()
    assert (r.status_code, body["status"], body["proposed_by"], body["node_name"], body["node_kind"]) == (
        201, "proposed", "u_analyst", "M1", "InputMaterial")
    assert c.post("/api/drivers/drv_cbam/links", json=node_link(world)).json() == {"detail": "link exists"}
    assert c.post("/api/drivers/drv_cbam/links", json=node_link(world, direction="positive")).status_code == 201
    as_("viewer")
    assert c.post("/api/drivers/links/review", json={"link_id": body["link_id"], "decision": "approve"}).status_code == 403
    as_("approver")
    review = {"link_id": body["link_id"], "decision": "approve", "reason": ""}
    r = c.post("/api/drivers/links/review", json=review)
    assert (r.status_code, r.json()["status"], r.json()["reviewed_by"]) == (200, "approved", "u_approver")
    assert c.post("/api/drivers/links/review", json=review).json() == {"detail": "already approved"}
    assert c.post("/api/drivers/links/review", json={**review, "link_id": "drl_nope"}).json() == {"detail": "unknown link"}
    other = c.get("/api/drivers/drv_cbam").json()["links"][1]["link_id"]
    r = c.post("/api/drivers/links/review", json={"link_id": other, "decision": "reject", "reason": ""})
    assert (r.status_code, r.json()["detail"]) == (422, "reject needs a reason")
    r = c.post("/api/drivers/links/review", json={"link_id": other, "decision": "reject", "reason": "wrong"})
    assert (r.json()["status"], r.json()["review_reason"]) == ("rejected", "wrong")
    assert c.post("/api/drivers/links/review", json={"link_id": other, "decision": "approve"}).json() == {"detail": "already rejected"}
    assert c.post("/api/drivers/drv_cbam/links", json=node_link(world, direction="positive")).status_code == 201  # proposed anew
    listed = c.get("/api/drivers").json()[0]
    assert (listed["links_approved"], listed["links_proposed"]) == (1, 1)
    detail = c.get("/api/drivers/drv_cbam").json()
    assert [x["status"] for x in detail["links"]] == ["approved", "proposed", "rejected"]


def test_the_dev_sign_in_approves_its_own_link_and_the_row_says_so(world):
    c = world.client
    app.dependency_overrides[current_user] = lambda: Principal(user_id="dev", name="dev", role="approver", approves_own=True)
    c.post("/api/drivers", json=CBAM)
    link = c.post("/api/drivers/drv_cbam/links", json=node_link(world)).json()
    r = c.post("/api/drivers/links/review", json={"link_id": link["link_id"], "decision": "approve"})
    assert (r.status_code, r.json()["status"], r.json()["reviewed_by"]) == (200, "approved", "dev")
    with transaction() as s:
        assert s.get(DriverLinkModel, link["link_id"]).self_approved is True


def test_only_an_own_approval_carries_the_mark(world):
    c = world.client
    c.post("/api/drivers", json=CBAM)
    others = c.post("/api/drivers/drv_cbam/links", json=node_link(world)).json()["link_id"]
    app.dependency_overrides[current_user] = lambda: Principal(user_id="dev", name="dev", role="approver", approves_own=True)
    own = c.post("/api/drivers/drv_cbam/links", json=node_link(world, direction="positive")).json()["link_id"]
    assert c.post("/api/drivers/links/review", json={"link_id": others, "decision": "approve"}).status_code == 200
    assert c.post("/api/drivers/links/review", json={"link_id": own, "decision": "reject", "reason": "no"}).status_code == 200
    with transaction() as s:
        assert [s.get(DriverLinkModel, i).self_approved for i in (others, own)] == [False, False]


def test_a_proposer_cannot_review_their_own_link(world):  # AC-11
    c = world.client
    c.post("/api/drivers", json=CBAM)
    as_("approver")
    link = c.post("/api/drivers/drv_cbam/links", json=node_link(world)).json()
    r = c.post("/api/drivers/links/review", json={"link_id": link["link_id"], "decision": "approve"})
    assert (r.status_code, r.json()["detail"]) == (409, "a proposer cannot review their own link")
    assert c.get("/api/drivers/drv_cbam").json()["links"][0]["status"] == "proposed"


@pytest.mark.parametrize(("over", "status", "detail"), [
    ({"node_id": "th"}, 422, "drivers attach to activities, products, materials and applications, not Theme nodes"),
    ({"node_id": "nope"}, 404, "unknown node"),
    ({"node_id": "gone"}, 404, "unknown node"),
    ({"version": 9}, 404, "unknown taxonomy version"),
    ({"scheme": "HS2022"}, 422, "give taxonomy_id, version and node_id for a node, or scheme and code for a code"),
    ({"mechanism": "vibes"}, 422, "unknown mechanism vibes"),
    ({"direction": "up"}, 422, "unknown direction up"),
    ({"band": "huge"}, 422, "unknown band huge"),
    ({"rationale": "  "}, 422, "a link needs a rationale"),
    ({"evidence": {**S, "quote": ""}}, 422, "evidence needs url, quote and location"),
])
def test_a_bad_node_link_is_refused(world, over, status, detail):  # AC-9 to AC-9f, AC-10d, AC-10e
    world.client.post("/api/drivers", json=CBAM)
    r = world.client.post("/api/drivers/drv_cbam/links", json=node_link(world, **over))
    assert (r.status_code, r.json()["detail"]) == (status, detail)


def test_a_node_link_to_a_version_without_a_graph_is_refused(world):  # AC-9e
    world.client.post("/api/drivers", json=CBAM)
    world.store.new_version(world.tid, ThemeDefinition(name="T", description="d", activities=[]), None)  # v2, no graph
    r = world.client.post("/api/drivers/drv_cbam/links", json=node_link(world, version=2))
    assert (r.status_code, r.json()["detail"]) == (404, "no graph")


def test_a_code_link(world):  # AC-10, AC-10f, AC-10b, AC-10c
    c = world.client
    c.post("/api/drivers", json=CBAM)
    r = c.post("/api/drivers/drv_cbam/links", json=code_link())
    assert (r.status_code, r.json()["code_label"], r.json()["node_name"]) == (201, "Hot-rolled steel", None)
    assert c.post("/api/drivers/drv_cbam/links", json=code_link()).json() == {"detail": "link exists"}
    assert c.post("/api/drivers/drv_cbam/links", json=code_link(scheme="GICS")).json() == {"detail": "GICS codes cannot be linked"}
    assert c.post("/api/drivers/drv_cbam/links", json=code_link(code="9999.99")).json() == {"detail": "unknown code HS2022 9999.99"}
    assert c.post("/api/drivers/drv_nope/links", json=code_link()).json() == {"detail": "unknown driver"}


def test_a_link_works_on_a_ratified_version(world):  # AC-14
    world.store.ratify(world.tid, 1, "tester")
    world.client.post("/api/drivers", json=CBAM)
    link = world.client.post("/api/drivers/drv_cbam/links", json=node_link(world)).json()
    as_("approver")
    assert world.client.post("/api/drivers/links/review", json={"link_id": link["link_id"], "decision": "approve"}).json()["status"] == "approved"


def test_the_tables_refuse_what_the_checks_forbid(world):  # AC-2
    world.client.post("/api/drivers", json=CBAM)
    base = dict(driver_id="drv_cbam", direction="negative", mechanism="cost", band="strong", rationale="r", evidence=S,
                status="proposed", proposed_by="a", proposed_at="2026-12-01T00:00:00+00:00")
    bad = [dict(target="node", taxonomy_id=world.tid, taxonomy_version=1, node_id="m1", scheme="HS2022", code="x"),
           dict(target="code", scheme="HS2022", code="7208.10", band="huge"),
           dict(target="code", scheme="HS2022", code="7208.10", status="approved", reviewed_by="a")]
    for i, fields in enumerate(bad):
        with pytest.raises(IntegrityError), transaction() as s:
            s.add(DriverLinkModel(link_id=f"drl_{i}", **{**base, **fields}))


def test_import_and_list(world, tmp_path, monkeypatch):  # AC-16, AC-16b, AC-16c, AC-16d, AC-17, AC-17b
    folder = tmp_path / "F"
    folder.mkdir()
    (folder / "01_cbam.json").write_text(json.dumps({**CBAM, "links": [node_link(world), code_link()]}))
    nzia = {"key": "nzia", "kind": "regulation", "title": "NZIA", "jurisdiction": "EU", "stage": "adopted", "source": S,
            "links": [node_link(world, mechanism="vibes")]}
    (folder / "02_nzia.json").write_text(json.dumps(nzia))
    monkeypatch.setattr("arp.cli.drivers._taxonomy_store", lambda: world.store)
    run = CliRunner()
    r = run.invoke(cli, ["drivers", "import", str(folder), "--by", "U1"])
    assert r.exit_code == 0, r.output
    assert r.stdout.splitlines() == [
        "01_cbam.json: drv_cbam created, 2 links proposed, 0 skipped",
        "02_nzia.json: drv_nzia created, 0 links proposed, 1 skipped",
        "imported 2 drivers (0 already present), 2 links proposed, 1 skipped",
        "skipped: 02_nzia.json link 1: unknown mechanism vibes"]
    r = run.invoke(cli, ["drivers", "import", str(folder), "--by", "U1"])
    assert r.stdout.splitlines()[:3] == [
        "01_cbam.json: drv_cbam already present, 0 links proposed, 2 skipped",
        "02_nzia.json: drv_nzia already present, 0 links proposed, 1 skipped",
        "imported 0 drivers (2 already present), 0 links proposed, 3 skipped"]
    assert r.stdout.splitlines()[3:5] == ["skipped: 01_cbam.json link 1: link exists", "skipped: 01_cbam.json link 2: link exists"]
    assert run.invoke(cli, ["drivers", "list"]).stdout.splitlines() == [
        "drv_cbam regulation EU in_effect 0/2 CBAM", "drv_nzia regulation EU adopted 0/0 NZIA"]
    assert run.invoke(cli, ["drivers", "list", "--kind", "policy"]).stdout == ""
    bad = tmp_path / "F2"
    bad.mkdir()
    (bad / "01_ok.json").write_text(json.dumps({**CBAM, "key": "ok"}))
    (bad / "02_bad.json").write_text(json.dumps({**CBAM, "key": "bad", "kind": "rumour"}))
    (bad / "03_after.json").write_text("{not json")
    r = run.invoke(cli, ["drivers", "import", str(bad), "--by", "U1"])
    assert (r.exit_code, r.stderr.strip()) == (1, "02_bad.json: unknown kind rumour")
    assert [d["driver_id"] for d in world.client.get("/api/drivers?kind=regulation").json() if d["driver_id"] in ("drv_ok", "drv_bad")] == ["drv_ok"]
    r = run.invoke(cli, ["drivers", "import", str(tmp_path / "nope"), "--by", "U1"])
    assert (r.exit_code, r.stderr.strip()) == (1, f"no folder {tmp_path / 'nope'}")
    (bad / "02_bad.json").write_text("{not json")
    assert run.invoke(cli, ["drivers", "import", str(bad), "--by", "U1"]).stderr.strip() == "02_bad.json: not valid JSON"


def test_the_ontology_has_the_driver_and_affects(world):  # AC-18
    body = world.client.get("/api/semantic/ontology").json()
    driver = next(e for e in body["entity_kinds"] if e["kind"] == "Driver")
    assert (driver["key"], driver["store"], driver["workspaces"]) == ("driver_id", "drivers", ["R&D Lab"])
    affects = [r for r in body["relation_kinds"] if r["kind"] == "AFFECTS"]
    assert sorted(r["to_kind"] for r in affects) == ["Application", "BusinessActivity", "InputMaterial", "ProductTechnology", "Sector"]
    assert all((r["from_kind"], r["attributes"], r["store"], r["optional"], r["available"], r["family"]) == (
        "Driver", ["direction", "mechanism", "band", "status"], "driver_links", False, True, None) for r in affects)


def test_upgrade_creates_the_tables(pg):  # AC-1
    with transaction() as s:
        assert s.execute(text("select to_regclass('drivers'), to_regclass('driver_links')")).one() == ("drivers", "driver_links")


def test_import_skips_a_link_that_is_not_an_object_and_refuses_links_that_is_not_a_list(world, tmp_path, monkeypatch):
    monkeypatch.setattr("arp.cli.drivers._taxonomy_store", lambda: world.store)
    folder = tmp_path / "F"
    folder.mkdir()
    (folder / "01.json").write_text(json.dumps({**CBAM, "links": ["oops", {"target": "node"}]}))
    r = CliRunner().invoke(cli, ["drivers", "import", str(folder), "--by", "U1"])
    assert r.exit_code == 0, r.output
    lines = r.stdout.splitlines()
    assert lines[0] == "01.json: drv_cbam created, 0 links proposed, 2 skipped"
    assert lines[2].startswith("skipped: 01.json link 1: link: ") and lines[3].startswith("skipped: 01.json link 2: direction: ")
    (folder / "01.json").write_text(json.dumps({**CBAM, "key": "other", "links": {"a": 1}}))
    r = CliRunner().invoke(cli, ["drivers", "import", str(folder), "--by", "U1"])
    assert (r.exit_code, r.stderr.strip()) == (1, "01.json: links must be a list")


def test_source_and_evidence_keep_only_url_quote_and_location(world):
    c = world.client
    r = c.post("/api/drivers", json={**CBAM, "source": {**S, "note": "x"}})
    assert r.json()["source"] == S
    r = c.post("/api/drivers/drv_cbam/links", json=node_link(world, evidence={**S, "note": "x"}))
    assert r.json()["evidence"] == S
