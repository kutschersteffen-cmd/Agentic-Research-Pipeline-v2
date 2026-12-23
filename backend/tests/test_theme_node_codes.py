"""ontology-context slice 2: official codes on theme graph nodes (rows AC-23 to AC-35j, AC-37 to AC-39, AC-42b).

Real Postgres through the app's router and the `arp theme-graph codes` commands, with a taxonomy on a file-backed
TaxonomyStore (like test_theme_graph_pg). Backbone codes are inserted by the fixture.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from typer.testing import CliRunner

import arp.db.models as m
from arp.api import deps
from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.cli.theme_graph import theme_graph_app
from arp.db.postgres_models import ThemeGraphNodeModel, ThemeNodeCodeModel
from arp.db.session import transaction
from arp.platform.semantic.ontology import build_ontology
from arp.schemas.common import Citation, DocType
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

QUOTE = "EV manufacturing is the assembly of battery electric vehicles."
BODY = {"methodology_version": "sag-v1", "proposer": {"kind": "user", "id": "u1"}, "sources": [{"title": "t", "quote": "q"}]}
U1 = Principal(user_id="U1", name="U1", role="analyst")
U1_APPROVER = Principal(user_id="U1", name="U1", role="approver")
U2 = Principal(user_id="U2", name="U2", role="approver")
U3 = Principal(user_id="U3", name="U3", role="analyst")
HS = {"node_id": "", "scheme": "HS2022", "code": "8501.10", "match": "narrower"}
runner = CliRunner()


def _as(user: Principal) -> None:
    app.dependency_overrides[current_user] = lambda: user


@pytest.fixture
def world(pg, tmp_path, monkeypatch):
    """Taxonomy ELEC v1 (draft) with an initialised graph (theme, activity a1 with NACE 27.11 and GICS and 99.99 codes),
    a product node p1, and a backbone with the codes the tests use. `ids` maps node names to node ids."""
    store = TaxonomyStore(pg)
    act = ActivityDefinition(
        activity_id="act_ev", name="EV manufacturing", in_scope_description=("Assembly of battery electric passenger cars and vans, including the drivetrain integration, "
                              "final assembly lines and the vehicle testing done before delivery."),
        out_of_scope_description="Combustion engines.", human_approved=True,
        source_citation=Citation(doc_id="doc_iea", doc_type=DocType.RESEARCH_PAPER, quote=QUOTE, page=12))
    taxonomy = store.create("Electrification", ThemeDefinition(name="Electrification", description="Shift.", activities=[act]),
                            DerivationMethod.MANUAL)
    app.dependency_overrides.update({deps.get_taxonomy_store: lambda: store})
    _as(U1)
    monkeypatch.setattr("arp.cli.theme_graph._taxonomy_store", lambda: store)
    client = TestClient(app)
    base = f"/api/theme-graph/{taxonomy.taxonomy_id}/1"
    assert client.post(f"{base}/init").status_code == 201
    p1 = client.post(f"{base}/nodes", json={"kind": "ProductTechnology", "name": "Inverter", **BODY}).json()
    ids = {n["name"]: n["node_id"] for n in client.get(base).json()["nodes"]}
    with transaction() as session:
        session.add_all([
            m.BackboneCode(scheme="NACE2.1", code="27.11", label="Electric motors", level=4, parent_code=None, source="s"),
            m.BackboneCode(scheme="CPA2.1", code="27.11.10", label="Electric motors products", level=6, parent_code=None, source="s"),
            m.BackboneCode(scheme="HS2022", code="8501.10", label="Small motors", level=4, parent_code=None, source="s"),
        ])
        node = session.get(ThemeGraphNodeModel, (taxonomy.taxonomy_id, 1, ids["EV manufacturing"]))
        node.industry_codes = [{"scheme": "NACE", "code": "C27.11"}, {"scheme": "GICS", "code": "201040"},
                               {"scheme": "NACE", "code": "99.99"}]
    yield type("World", (), {"client": client, "tid": taxonomy.taxonomy_id, "base": base, "ids": ids, "p1": p1["node_id"],
                             "store": store})
    app.dependency_overrides.clear()


def _propose(w, node_id: str | None = None, **fields):
    return w.client.post(f"{w.base}/codes", json={**HS, "node_id": node_id or w.p1, **fields})


def _review(w, code_id: str, decision: str = "approve", reason: str = ""):
    return w.client.post(f"{w.base}/codes/review", json={"code_id": code_id, "decision": decision, "reason": reason})


def _cli(w, *args: str):
    return runner.invoke(theme_graph_app, ["codes", *args])


def test_propose_stores_a_proposed_user_link_with_the_backbone_label(world):
    res = _propose(world)
    body = res.json()
    assert res.status_code == 201 and body["code_id"].startswith("tgc_")
    assert (body["status"], body["source"], body["proposed_by"], body["label"]) == ("proposed", "user", "U1", "Small motors")
    assert (body["scheme"], body["code"], body["match"]) == ("HS2022", "8501.10", "narrower")


@pytest.mark.parametrize(("fields", "status", "detail"), [
    ({"scheme": "NACE2.1", "code": "27.11"}, 422, "NACE2.1 codes do not attach to ProductTechnology nodes"),
    ({"code": "9999.99"}, 422, "unknown code HS2022 9999.99"),
    ({"node_id": "nope"}, 404, "unknown node"),
    ({"match": "same"}, 422, None),
])
def test_propose_refusals(world, fields, status, detail):
    res = _propose(world, **fields)
    assert res.status_code == status
    if detail:
        assert res.json()["detail"] == detail


def test_propose_checks_run_in_order_node_scheme_code_duplicate(world):
    assert _propose(world, node_id="nope", scheme="NACE2.1", code="zz").json()["detail"] == "unknown node"
    assert _propose(world, scheme="NACE2.1", code="zz").json()["detail"] == "NACE2.1 codes do not attach to ProductTechnology nodes"
    assert _propose(world, code="zz").json()["detail"] == "unknown code HS2022 zz"
    assert _propose(world).status_code == 201
    dup = _propose(world)
    assert (dup.status_code, dup.json()["detail"]) == (409, "code already linked")


def test_a_theme_node_takes_no_code(world):
    theme = world.ids["Electrification"]
    res = _propose(world, node_id=theme, scheme="NACE2.1", code="27.11")
    assert (res.status_code, res.json()["detail"]) == (422, "NACE2.1 codes do not attach to Theme nodes")


def test_the_dev_sign_in_approves_its_own_code_and_the_row_says_so(world):
    code_id = _propose(world).json()["code_id"]
    _as(Principal(user_id="U1", name="U1", role="approver", approves_own=True))
    ok = _review(world, code_id)
    assert (ok.status_code, ok.json()["status"], ok.json()["reviewed_by"]) == (200, "approved", "U1")
    with transaction() as session:
        assert session.get(ThemeNodeCodeModel, code_id).self_approved is True


def test_only_an_own_approval_carries_the_mark(world):
    code_id = _propose(world).json()["code_id"]  # by U1
    for user, decision, reason in (("U2", "approve", ""), ("U1", "reject", "wrong heading")):
        _as(Principal(user_id=user, name=user, role="approver", approves_own=True))
        assert _review(world, code_id, decision, reason).status_code == 200
        with transaction() as session:
            assert session.get(ThemeNodeCodeModel, code_id).self_approved is False, decision


def test_four_eyes_review(world):
    code_id = _propose(world).json()["code_id"]
    _as(U1_APPROVER)
    own = _review(world, code_id)
    assert (own.status_code, own.json()["detail"]) == (409, "a proposer cannot review their own code")
    _as(U3)
    assert _review(world, code_id).status_code == 403
    _as(U2)
    blank = _review(world, code_id, "reject", "  ")
    assert (blank.status_code, blank.json()["detail"]) == (422, "reject needs a reason")
    ok = _review(world, code_id)
    assert (ok.status_code, ok.json()["status"], ok.json()["reviewed_by"]) == (200, "approved", "U2")
    assert _review(world, code_id).json()["detail"] == "already approved"
    rej = _review(world, code_id, "reject", "wrong heading")
    assert (rej.json()["status"], rej.json()["review_reason"]) == ("rejected", "wrong heading")
    assert _review(world, code_id).json()["detail"] == "already rejected"
    assert _review(world, "tgc_nope").json()["detail"] == "unknown code link"
    _as(U1)
    again = _propose(world)  # the unique index skips rejected links
    assert again.status_code == 201 and again.json()["code_id"] != code_id


def test_a_link_of_another_taxonomy_version_is_unknown(world):
    code_id = _propose(world).json()["code_id"]
    _as(U2)
    res = world.client.post(f"/api/theme-graph/{world.tid}/2/codes/review", json={"code_id": code_id, "decision": "approve"})
    assert (res.status_code, res.json()["detail"]) == (404, "unknown taxonomy version")


def test_the_list_filters_and_sorts(world):
    a = _propose(world).json()["code_id"]
    _propose(world, scheme="CPA2.1", code="27.11.10", match="related")
    _as(U2)
    _review(world, a)
    _as(U1)
    everything = world.client.get(f"{world.base}/codes").json()
    assert [(c["scheme"], c["status"]) for c in everything] == [("CPA2.1", "proposed"), ("HS2022", "approved")]
    approved = world.client.get(f"{world.base}/codes?status=approved").json()
    assert [c["code_id"] for c in approved] == [a]
    assert world.client.get(f"{world.base}/codes?node_id=nope").json() == []
    assert world.client.get(f"{world.base}/codes?status=maybe").status_code == 422
    out = runner.invoke(theme_graph_app, ["codes", "list", world.tid, "1", "--status", "approved"])
    assert (out.exit_code, out.stdout) == (0, f"{a} {world.p1} HS2022 8501.10 narrower approved\n")


def test_a_code_that_left_the_backbone_lists_without_label(world):
    _propose(world)
    with transaction() as session:
        session.execute(text("DELETE FROM backbone_codes WHERE scheme = 'HS2022'"))
    assert world.client.get(f"{world.base}/codes").json()[0]["label"] is None


def test_a_version_without_a_graph(world):
    other = world.store.create("Other", ThemeDefinition(name="Other", description="d", activities=[]), DerivationMethod.MANUAL)
    res = world.client.get(f"/api/theme-graph/{other.taxonomy_id}/1/codes")
    assert (res.status_code, res.json()["detail"]) == (404, "no graph")
    for command in ("seed", "list"):
        out = runner.invoke(theme_graph_app, ["codes", command, other.taxonomy_id, "1"])
        assert out.exit_code == 1 and f"no theme graph for {other.taxonomy_id} v1" in out.output
    unknown = runner.invoke(theme_graph_app, ["codes", "seed", "nope", "1"])
    assert unknown.exit_code == 1 and "unknown taxonomy version" in unknown.output


def test_seed_proposes_known_codes_and_counts_the_rest(world):
    out = runner.invoke(theme_graph_app, ["codes", "seed", world.tid, "1"])
    node = world.ids["EV manufacturing"]
    assert out.exit_code == 0
    assert out.stdout.splitlines() == [
        "seeded 1, already linked 0, skipped: 1 unknown code, 1 scheme, 0 node kind", f"unknown: {node} NACE2.1 99.99"]
    [link] = world.client.get(f"{world.base}/codes").json()
    assert (link["node_id"], link["scheme"], link["code"], link["match"], link["status"], link["source"], link["proposed_by"]) == (
        node, "NACE2.1", "27.11", "exact", "proposed", "seed", "seed")
    again = runner.invoke(theme_graph_app, ["codes", "seed", world.tid, "1"])
    assert again.stdout.splitlines()[0] == "seeded 0, already linked 1, skipped: 1 unknown code, 1 scheme, 0 node kind"
    assert len(world.client.get(f"{world.base}/codes").json()) == 1


def test_seed_reads_taxonomy_nace_as_rev_2_and_hs_without_a_dot(world):
    """Rev. 2 25.30 (steam generators) is 2.1 25.21; Rev. 2 35.14 split into several 2.1 codes, so it is not guessed."""
    with transaction() as session:
        session.add(m.BackboneCode(scheme="NACE2.1", code="25.21", label="Boilers", level=4, parent_code=None, source="s"))
        session.get(ThemeGraphNodeModel, (world.tid, 1, world.ids["EV manufacturing"])).industry_codes = [
            {"scheme": "NACE", "code": "C25.30"}, {"scheme": "NACE", "code": "D35.14"}]
        session.get(ThemeGraphNodeModel, (world.tid, 1, world.p1)).industry_codes = [{"scheme": "HS", "code": "850110"}]
    out = runner.invoke(theme_graph_app, ["codes", "seed", world.tid, "1"])
    ev = world.ids["EV manufacturing"]
    assert out.stdout.splitlines() == [
        "seeded 2, already linked 0, skipped: 1 unknown code, 0 scheme, 0 node kind", f"unknown: {ev} NACE2.1 35.14"]
    assert sorted((c["scheme"], c["code"]) for c in world.client.get(f"{world.base}/codes").json()) == [
        ("HS2022", "8501.10"), ("NACE2.1", "25.21")]


def test_seed_skips_a_code_the_node_kind_does_not_take(world):
    with transaction() as session:
        session.get(ThemeGraphNodeModel, (world.tid, 1, world.p1)).industry_codes = [{"scheme": "NACE", "code": "27.11"}]
        session.get(ThemeGraphNodeModel, (world.tid, 1, world.ids["EV manufacturing"])).industry_codes = []
    out = runner.invoke(theme_graph_app, ["codes", "seed", world.tid, "1"])
    assert out.stdout.splitlines() == ["seeded 0, already linked 0, skipped: 0 unknown code, 0 scheme, 1 node kind"]


def test_a_seeded_link_is_approved_by_any_approver(world):
    runner.invoke(theme_graph_app, ["codes", "seed", world.tid, "1"])
    [link] = world.client.get(f"{world.base}/codes").json()
    _as(U2)
    res = _review(world, link["code_id"])
    assert (res.json()["status"], res.json()["proposed_by"], res.json()["reviewed_by"]) == ("approved", "seed", "U2")


def test_codes_work_on_a_ratified_version_but_nodes_do_not(world):
    world.store.ratify(world.tid, 1, "tester")
    assert _propose(world).status_code == 201
    code_id = world.client.get(f"{world.base}/codes").json()[0]["code_id"]
    _as(U2)
    assert _review(world, code_id).json()["status"] == "approved"
    node = world.client.post(f"{world.base}/nodes", json={"kind": "ProductTechnology", "name": "Cable", **BODY})
    assert node.status_code == 409


def test_the_review_queue_does_not_list_codes(world):
    _propose(world)
    items = world.client.get(f"{world.base}/queue").json()
    assert [i["item_type"] for i in items] == ["node"]


def _next_version(world, activities) -> int:
    theme = world.store.get(world.tid, 1).theme
    return world.store.new_version(world.tid, theme.model_copy(update={"activities": activities}), DerivationMethod.MANUAL).version


def test_init_copies_approved_codes_of_kept_nodes_only(world):
    kept = _propose(world).json()["code_id"]
    _propose(world, scheme="CPA2.1", code="27.11.10")  # stays proposed: not copied
    _as(U2)
    approved = _review(world, kept).json()
    v2 = _next_version(world, world.store.get(world.tid, 1).theme.activities)
    assert world.client.post(f"/api/theme-graph/{world.tid}/{v2}/init").status_code == 201
    [copied] = world.client.get(f"/api/theme-graph/{world.tid}/{v2}/codes").json()
    assert (copied["node_id"], copied["scheme"], copied["code"], copied["status"], copied["reviewed_by"]) == (
        world.p1, "HS2022", "8501.10", "approved", "U2")
    assert copied["reviewed_at"] == approved["reviewed_at"] and copied["proposed_at"] == approved["proposed_at"]
    assert copied["code_id"] != kept


def test_init_does_not_copy_codes_of_nodes_the_taxonomy_dropped(world):
    ev = world.ids["EV manufacturing"]
    code_id = _propose(world, node_id=ev, scheme="NACE2.1", code="27.11", match="exact").json()["code_id"]
    _as(U2)
    _review(world, code_id)
    v2 = _next_version(world, [])
    res = world.client.post(f"/api/theme-graph/{world.tid}/{v2}/init")
    assert res.status_code == 201 and ev in res.json()["removed_nodes"]
    assert world.client.get(f"/api/theme-graph/{world.tid}/{v2}/codes").json() == []


def test_the_table_refuses_what_the_rules_forbid(world):
    def row(**fields):
        base = dict(code_id="tgc_x", taxonomy_id=world.tid, taxonomy_version=1, node_id=world.p1, scheme="HS2022",
                    code="8501.10", match="exact", status="proposed", source="user", proposed_by="U1",
                    proposed_at=text("now()"))
        return ThemeNodeCodeModel(**{**base, **fields})

    for bad in (dict(match="same"), dict(status="open"), dict(source="bot"),
                dict(status="approved", reviewed_by=None), dict(status="approved", reviewed_by="U1")):
        with pytest.raises(IntegrityError), transaction() as session:
            session.add(row(**bad))
    with transaction() as session:
        session.add(row())
    with pytest.raises(IntegrityError), transaction() as session:  # one live link per node, scheme and code
        session.add(row(code_id="tgc_y"))
    with transaction() as session:
        session.get(ThemeNodeCodeModel, "tgc_x").status = "rejected"
    with transaction() as session:  # a rejected link does not block a new one
        session.add(row(code_id="tgc_y"))
        assert len(session.scalars(select(ThemeNodeCodeModel)).all()) == 2


def test_the_ontology_has_one_classified_as_per_node_kind():
    entries = [r for r in build_ontology(value_chain_built=False).relation_kinds if r.kind.value == "CLASSIFIED_AS"]
    assert sorted(r.from_kind.value for r in entries) == ["BusinessActivity", "InputMaterial", "ProductTechnology"]
    for r in entries:
        assert (r.to_kind.value, r.attributes, r.store, r.optional, r.available, r.family) == (
            "Sector", ["scheme", "match", "status"], "theme_node_codes", False, True, None)
