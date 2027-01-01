"""Non-involvement verdict, slice 2: rules, items, corrections, confirmations and the demo company over the API."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from typer.testing import CliRunner

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.cli import app as cli
from arp.config import get_settings
from arp.db.companies import ensure_universe_company
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.domains.argus.involvement import collect as involvement
from arp.domains.argus.involvement import overview as overview_module
from arp.domains.argus.involvement import reading, review
from arp.domains.argus.involvement.collect import NAMESPACE
from arp.domains.argus.involvement.model import Evidence, Item, SearchPassage, SearchRecord, TextSource
from arp.domains.argus.involvement.overview import _search
from arp.domains.argus.involvement.rules import RulesChanged, newest_rules, save_rules, standard_rules
from tests.test_involvement_collect_pg import A_TEXT, B_TEXT, REPORT, world  # noqa: F401
from tests.test_segment_revenue_api import _facts

DEMO = "/api/companies/INTERNAL:involvement-demo/involvement"
RULES = "/api/involvement/rules"
TABLE = {"gambling": "not_involved_derived", "tobacco": "limited", "nuclear_power": "not_involved_stated", "thermal_coal": "involved"}


def seed() -> None:
    result = CliRunner().invoke(cli, ["involvement", "seed-demo"])
    assert result.exit_code == 0, result.output


@pytest.fixture
def client(pg, tmp_path, monkeypatch):
    monkeypatch.setenv("ARP_DOCUMENT_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.setattr("arp.llm.factory.build_llm_client", lambda *a, **k: pytest.fail("a model was asked for"))  # AC-44
    get_settings.cache_clear()
    app.dependency_overrides[current_user] = lambda: Principal(user_id="ana", name="Ana", role="analyst")
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)
    get_settings.cache_clear()


def state(client, url=DEMO) -> dict:
    answer = client.get(url)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    return body | {"by_id": {a["activity"]: a for a in body["activities"]}}


def put_rules(client, **changes):
    now = client.get(RULES).json()
    return client.put(RULES, json={**now, "base_version": now["version"], **changes})


def confirm(client, activity: str, seen: dict):
    body = {"verdict": seen["by_id"][activity]["verdict"], "rules_version": seen["rules_version"], "evidence_version": seen["evidence_version"]}
    return client.post(f"{DEMO}/{activity}/confirm", json=body)


def verdicts(s: dict) -> dict:
    return {a["activity"]: a["verdict"] for a in s["activities"]}


def test_the_demo_company_shows_four_verdicts(client):  # AC-41
    seed()
    s = state(client)
    assert verdicts(s) == {a.id: TABLE.get(a.id, "not_involved_derived") for a in standard_rules().activities}
    assert (s["year"], s["collection"], s["unexplained_pct"], s["rules_version"], s["newer_year_available"]) == (2025, "done", pytest.approx(0.4), 1, False)
    gambling, coal = s["by_id"]["gambling"], s["by_id"]["thermal_coal"]
    assert (gambling["confidence"], gambling["reasons"], gambling["search"]["documents"], gambling["search"]["passages"]) == ("high", [], 1, 0)
    assert {(f["answer"], f["level"]) for f in gambling["fits"]} == {("unlikely", "high")} and len(gambling["fits"]) == 3
    assert [i["note"] for i in coal["items"]] == ["Published revenue: thermal coal mining"] and coal["search"]["passages"] == 1
    assert coal["items"][0]["share_high_pct"] == pytest.approx(0.7) and coal["items"][0]["doc_id"] == "involvement_demo_ar_2025"


def test_the_overview_counts_the_sorts_and_has_the_group_revenue(client):  # involvement-evidence-map
    seed()
    s = state(client)
    none = {"sells": 0, "denied": 0, "own_use": 0, "mention": 0, "unsorted": 0}
    sorts = {name: a["search"]["sorts"] for name, a in s["by_id"].items()}
    found = {"thermal_coal": "sells", "nuclear_power": "denied", "thermal_coal_trade": "mention", "tobacco": "unsorted"}
    assert sorts == {name: {**none, **({found[name]: 1} if name in found else {})} for name in s["by_id"]}
    assert all(sum(a["search"]["sorts"].values()) == a["search"]["passages"] for a in s["activities"])
    assert {name for name, a in s["by_id"].items() if a["search"]["uncleared"]} == {"thermal_coal", "tobacco"}
    assert s["group_revenue"] == {"value": 1000000000, "unit": "EUR"}


def test_a_rejected_passage_clears_itself_and_no_other():  # involvement-evidence-map AC-29, AC-35
    def passage(quote, sort="sells"):
        return SearchPassage(chunk_id=quote, text=quote, source=TextSource(doc_id="ar", doc_year=2024), sort=sort, quote=quote)

    def uncleared(passages, *rejected):
        items = [Item(activity="oil", effect="for", kind="passage", quote=q, doc_id="ar", rejected_by="Ana") for q in rejected]
        search = SearchRecord(activity="oil", words=["oil"], documents=1, passages=passages, search_complete=True)
        evidence = Evidence(company_id="c", year=2025, collected_at="", group_revenue=None, consolidation=None, blocks=[], fits=[], searches=[search], items=items, activity_hashes={})
        return _search(evidence, "oil").uncleared

    both = [passage("We sell oil."), passage("Oil sales grew.")]
    assert (uncleared(both), uncleared(both, "We sell oil."), uncleared(both, "We sell oil.", "Oil sales grew.")) == (2, 1, 0)
    assert uncleared([passage("Oil sales grew.")], "We sold oil in 2020.") == 1  # its passage is gone
    assert uncleared([passage("We sell oil."), passage("We sell oil.")], "We sell oil.") == 1
    assert uncleared([passage("Oil heats our plant.", "own_use"), passage("Oil.", None)]) == 1


def test_the_export_has_the_verdicts_the_evidence_and_the_rules(client):  # AC-68
    seed()
    s = state(client)
    confirm(client, "gambling", s)
    client.post(f"{DEMO}/items", json={"activity": "oil", "effect": "neutral", "note": "=1+1", "url": "https://example.com/a"})
    answer = client.get(f"{DEMO}/export.xlsx")
    assert answer.status_code == 200 and "Involvement%20Demo%20Motors" in answer.headers["content-disposition"]
    book = load_workbook(BytesIO(answer.content))
    assert book.sheetnames == ["Verdicts", "Evidence", "Searched documents", "Rules"]
    verdict_rows, evidence_rows, _, rule_rows = ([[c.value for c in row] for row in sheet] for sheet in book)
    by_name = {row[2]: row for row in verdict_rows[1:]}
    assert len(by_name) == 22 and by_name["Gambling"][3:8] == ["Not involved, derived", "high", None, "Not involved, derived", "Ana"]
    assert by_name["Tobacco production"][5] == "Open evidence items: 1."
    assert (by_name["Tobacco production"][3], by_name["Nuclear power"][3]) == ("No sign confirmed, evidence incomplete", "Not involved, stated by the company")
    coal = next(row for row in evidence_rows if row[:3] == ["Thermal coal production", "Evidence item", "for"])
    assert coal[3].startswith("The sale of coal") and coal[5:8] == ["Annual report 2025", 1, 2025] and coal[10] == pytest.approx(0.7)
    assert ["Gambling", "Segment Cars", "unlikely, high"] in [row[:3] for row in evidence_rows]
    assert [c.data_type for row in book["Evidence"] for c in row if c.value == "=1+1"] == ["s"]
    assert ["Unexplained revenue, at most, % of group revenue", 1] in [row[:2] for row in rule_rows]
    assert ["Text match counts as named from, 0 to 1", "off"] in [row[:2] for row in rule_rows]
    assert load_workbook(BytesIO(client.get(f"{DEMO}/export.xlsx?year=2020").content)).sheetnames == book.sheetnames  # a year without evidence


def test_seeding_again_resets_everything(client):  # AC-75
    seed()
    s = state(client)
    assert confirm(client, "gambling", s).status_code == 200
    client.put(f"{DEMO}/items/{s['by_id']['tobacco']['items'][0]['id']}", json={"rejected": True})
    assert put_rules(client, max_unexplained_pct=0.1).status_code == 200
    seed()
    again = state(client)
    assert {k: again["by_id"][k]["verdict"] for k in TABLE} == TABLE and again["by_id"]["gambling"]["confirmed"] is None
    assert again["rules_version"] == 3 and again["evidence_version"] > s["evidence_version"]
    seed()
    assert state(client)["rules_version"] == 3  # already the standard


def test_a_rejected_item_no_longer_counts(client):  # AC-40
    seed()
    s = state(client)
    url = f"{DEMO}/items/{s['by_id']['tobacco']['items'][0]['id']}"
    assert client.put(url, json={"rejected": True}).status_code == 204
    rejected = state(client)["by_id"]["tobacco"]
    assert (rejected["verdict"], rejected["items"][0]["rejected_by"]) == ("not_involved_derived", "Ana")
    client.put(url, json={"rejected": False})
    assert state(client)["by_id"]["tobacco"]["verdict"] == "limited"
    assert client.put(f"{DEMO}/items/none", json={"rejected": True}).status_code == 404


def test_a_company_without_evidence(client, pg):  # AC-42
    with transaction(pg) as s:
        company = ensure_universe_company(s, "empty", name="Empty")
    url = f"/api/companies/{company}/involvement"
    s = state(client, url)
    assert (s["year"], s["collection"], s["evidence_version"], s["newer_year_available"]) == (None, "none", None, False)
    assert len(s["activities"]) == 22 and set(verdicts(s).values()) == {"no_statement"}
    _facts(company, 1000, 880, 120)
    assert state(client, url)["newer_year_available"] is True
    item = {"activity": "oil", "effect": "for", "note": "n", "url": "https://example.com"}
    assert (r := client.post(f"{url}/items", json=item)).status_code == 409 and r.json()["detail"] == "Collect the evidence first."
    r = client.post(f"{url}/oil/confirm", json={"verdict": "no_statement", "rules_version": 1, "evidence_version": None})
    assert (r.status_code, r.json()["detail"]) == (409, "There is nothing to confirm.")


def test_new_rules_act_at_once(client):  # AC-43, AC-44, AC-45, AC-46
    seed()
    saved = put_rules(client, max_unexplained_pct=0.1).json()
    assert (saved["version"], saved["saved_by"]) == (2, "Ana") and saved["saved_at"]
    s = state(client)
    assert (s["rules_version"], s["by_id"]["gambling"]["verdict"]) == (2, "limited")
    assert (saved["nli_threshold"], put_rules(client, nli_threshold=0.8).json()["nli_threshold"]) == (None, 0.8)
    r = put_rules(client, max_unexplained_pct=101)
    assert r.status_code == 422 and "max_unexplained_pct" in json.dumps(r.json()["detail"])
    r = put_rules(client, base_version=1)
    assert (r.status_code, r.json()["detail"]) == (409, "The rules were changed meanwhile.")
    now = client.get(RULES).json()
    now.pop("require_search")
    r = client.put(RULES, json={**now, "base_version": 3})
    assert r.status_code == 422 and "require_search" in json.dumps(r.json()["detail"])


def test_two_saves_at_once_keep_one(pg, monkeypatch):
    first = newest_rules(pg)
    save_rules(pg, 1, standard_rules(), "Ana")
    monkeypatch.setattr("arp.domains.argus.involvement.rules.newest_rules", lambda dsn: first)  # read before Ana saved
    with pytest.raises(RulesChanged):
        save_rules(pg, 1, standard_rules(), "Ben")
    assert JsonDocumentRepo(pg, "involvement_rules").get("standard:2")["saved_by"] == "Ana"


def test_published_ids_are_not_a_rule(client):
    activities = client.get(RULES).json()["activities"]
    new = {**activities[0], "id": "fur", "published_ids": {"tobacco": "proves"}}
    saved = put_rules(client, activities=[{k: v for k, v in a.items() if k != "published_ids"} for a in activities] + [new]).json()["activities"]
    assert saved[:-1] == activities and saved[-1]["published_ids"] == {}


def test_a_preview_counts_and_saves_nothing(client):  # AC-48
    seed()
    dsn = get_settings().postgres_dsn
    company, = JsonDocumentRepo(dsn, NAMESPACE).list_keys()

    def all_as_ac31(old: dict) -> dict:
        cars, *others = old["blocks"]
        cars["amount"]["value"] = 649e6  # 1000 = 649 + 300 + 51
        return {**old, "items": [], "blocks": [cars, *others], "consolidation": {**old["consolidation"], "value": 51e6}}

    JsonDocumentRepo(dsn, NAMESPACE).update(company, all_as_ac31)
    r = client.post(f"{RULES}/preview", json={**client.get(RULES).json(), "max_unexplained_pct": 6}).json()
    assert {k: n for k, n in r["before"].items() if n} == {"limited": 22} and {k: n for k, n in r["after"].items() if n} == {"not_involved_derived": 22}
    assert client.get(RULES).json()["version"] == 1


def test_a_viewer_changes_nothing(client):  # AC-47
    seed()
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert client.get(DEMO).status_code == client.get(RULES).status_code == 200
    answers = [client.put(RULES, json={}), client.post(f"{RULES}/preview", json={}), client.post(f"{DEMO}/items", json={}),
               client.put(f"{DEMO}/items/x", json={}), client.put(f"{DEMO}/fits/profile/oil", json={}), client.post(f"{DEMO}/oil/confirm", json={})]
    assert [r.status_code for r in answers] == [403] * 6


def test_a_confirmed_verdict_stays_when_the_proposal_changes(client):  # AC-49, AC-76
    seed()
    s = state(client)
    confirmed = confirm(client, "gambling", s).json()
    assert (confirmed["verdict"], confirmed["confirmed_by"], confirmed["rules_version"]) == ("not_involved_derived", "Ana", 1)
    item = {"activity": "gambling", "effect": "for", "note": "Runs a casino.", "url": "https://example.com/casino"}
    assert client.post(f"{DEMO}/items", json=item).status_code == 201
    r = confirm(client, "nuclear_power", s)
    assert (r.status_code, r.json()["detail"]) == (409, "The verdict changed. Read it again.")
    now = state(client)["by_id"]["gambling"]
    assert (now["verdict"], now["confirmed"]["verdict"], now["changed_since_confirmed"]) == ("involved", "not_involved_derived", True)
    assert confirm(client, "gambling", state(client)).status_code == 200
    assert state(client)["by_id"]["gambling"]["changed_since_confirmed"] is False


def test_confirming_needs_the_present_rules_and_evidence(client):  # AC-50, AC-51
    seed()
    s = state(client)
    put_rules(client, max_unexplained_pct=2)
    r = confirm(client, "gambling", s)
    assert (r.status_code, r.json()["detail"]) == (409, "The verdict changed. Read it again.")
    activities = client.get(RULES).json()["activities"]
    put_rules(client, activities=[{**a, "search_words": ["poker"]} if a["id"] == "gambling" else a for a in activities])
    s = state(client)
    assert (s["by_id"]["gambling"]["verdict"], s["by_id"]["gambling"]["evidence_outdated"]) == ("limited", True)
    r = confirm(client, "gambling", s)
    assert (r.status_code, r.json()["detail"]) == (409, "Collect the evidence again.")


@pytest.mark.parametrize("change", [{"note": " "}, {"url": None}, {"url": "javascript:alert(1)"}, {"effect": "maybe"}])
def test_an_item_needs_a_note_and_a_source(client, change):
    seed()
    item = {"activity": "oil", "effect": "for", "note": "n", "url": "https://example.com", **change}
    assert client.post(f"{DEMO}/items", json=item).status_code == 422


def test_an_added_item_from_an_earlier_year_shows_nothing(client):
    seed()
    item = {"activity": "oil", "note": "n", "doc_id": "involvement_demo_ar_2025"}
    added = [client.post(f"{DEMO}/items", json={**item, **more}).json()["effect"] for more in (
        {"effect": "for", "doc_year": 2024}, {"effect": "for", "doc_year": 2025}, {"effect": "against"})]
    assert added == ["neutral", "for", "against"]
    assert client.post(f"{DEMO}/items", json={**item, "effect": "for", "activity": "none"}).status_code == 404
    assert client.post(f"{DEMO}/items", json={**item, "effect": "for", "doc_id": "none"}).status_code == 404


# --- with a collection ----------------------------------------------------------------------------------------------


@pytest.fixture
def collected(world):  # noqa: F811
    """Segment A may include gambling, B and the profile do not."""
    app.dependency_overrides[current_user] = lambda: Principal(user_id="ana", name="Ana", role="analyst")
    line = reading.FitLine
    world.llm.fits = lambda prompt: reading.FitDraft(fits=[
        line(block="segment-1", activity="gambling", answer="possible"), line(block="segment-2", activity="gambling", answer="unlikely"),
        line(block="profile", activity="gambling", answer="unlikely"), line(block="segment-1", activity="oil", answer="stated", quote="steel tubes")])
    world.llm.segments = lambda prompt: reading.SegmentsDraft(segments=[reading.SegmentText(number=1, quote=A_TEXT)])
    world.document("ar", REPORT, "Annual report 2025")
    world.profile()
    world.index()
    world.collect()
    world.url = f"/api/companies/{world.company}/involvement"
    world.client = TestClient(app)
    yield world
    app.dependency_overrides.pop(current_user, None)


def _correct(w, block: str, activity: str, answer: str, note: str = "I read it."):
    return w.client.put(f"{w.url}/fits/{block}/{activity}", json={"answer": answer, "note": note})


def test_a_corrected_fit_decides(collected):  # AC-39
    put_rules(collected.client, max_unexplained_pct=20)  # segment B has no text
    assert state(collected.client, collected.url)["by_id"]["gambling"]["verdict"] == "limited"
    assert _correct(collected, "segment-1", "gambling", "unlikely").status_code == 204
    now = state(collected.client, collected.url)["by_id"]["gambling"]
    fit = next(f for f in now["fits"] if f["block"] == "segment-1")
    assert (now["verdict"], fit["level"], fit["corrected_by"], fit["note"]) == ("not_involved_derived", "high", "Ana", "I read it.")


def test_a_fit_set_to_stated_makes_an_item(collected):  # AC-73
    assert _correct(collected, "segment-1", "gambling", "stated").status_code == 204
    now = state(collected.client, collected.url)["by_id"]["gambling"]
    assert now["verdict"] == "involved" and [(i["effect"], i["note"], i["doc_year"], i["added_by"]) for i in now["items"]] == [("for", "I read it.", 2025, "Ana")]
    r = _correct(collected, "segment-2", "gambling", "stated")
    assert (r.status_code, r.json()["detail"]) == (409, "This block has no text.")
    assert _correct(collected, "segment-9", "gambling", "stated").status_code == 404


def test_the_former_item_of_a_corrected_fit_is_rejected(collected):
    def oil(evidence):
        return [(i.effect, i.note, i.rejected_by) for i in evidence.items if i.activity == "oil"]

    _correct(collected, "segment-1", "oil", "denied", "Only tubes.")
    assert oil(collected.evidence()) == [("for", None, "Ana"), ("against", "Only tubes.", None)]
    _correct(collected, "segment-1", "oil", "possible", "Not sure.")
    _correct(collected, "segment-1", "oil", "denied", "Only tubes.")  # the same answer as before counts again, also after a collection
    assert oil(collected.evidence()) == [("for", None, "Ana"), ("against", "Only tubes.", None)]
    assert oil(collected.collect()) == [("against", "Only tubes.", None), ("for", None, "Ana")]


def test_a_correction_whose_text_changed_is_dropped(collected):  # AC-74
    _correct(collected, "segment-1", "gambling", "unlikely")
    collected.llm.segments = lambda prompt: reading.SegmentsDraft(segments=[reading.SegmentText(number=1, quote="steel tubes")])
    collected.collect()
    s = state(collected.client, collected.url)
    assert [(d["segment"], d["activity"], d["corrected_by"]) for d in s["dropped_corrections"]] == [("A", "gambling", "Ana")]
    assert next(f for f in s["by_id"]["gambling"]["fits"] if f["block"] == "segment-1")["answer"] == "possible"


def test_a_rejected_denial_is_not_enough(collected):  # AC-85
    line = reading.FitLine
    put_rules(collected.client, max_unexplained_pct=20)  # segment B has no text
    collected.llm.fits = lambda prompt: reading.FitDraft(fits=[
        line(block="segment-1", activity="gambling", answer="denied", quote="steel tubes"), line(block="profile", activity="gambling", answer="unlikely")])
    collected.collect()
    now = state(collected.client, collected.url)["by_id"]["gambling"]
    assert now["verdict"] == "not_involved_stated"
    assert (now["denial_counts"], now["denial_reasons"]) == (True, [])
    put_rules(collected.client, max_unexplained_pct=20, accept_denial=False)
    refused = state(collected.client, collected.url)["by_id"]["gambling"]  # derived, so the verdict has no reason that says it
    assert (refused["verdict"], refused["denial_counts"], refused["denial_reasons"]) == ("not_involved_derived", False, ["A denial by the company is not accepted."])
    put_rules(collected.client, max_unexplained_pct=20, accept_denial=True)
    collected.client.put(f"{collected.url}/items/{now['items'][0]['id']}", json={"rejected": True})
    for _ in range(2):
        now = state(collected.client, collected.url)["by_id"]["gambling"]
        assert (now["verdict"], now["reasons"]) == ("limited", ["Segment A: possible."])
        collected.collect()


def test_a_dropped_correction_stays_until_somebody_sets_the_fit_again(collected):  # AC-86
    def gambling() -> tuple[str, list[str]]:
        now = state(collected.client, collected.url)["by_id"]["gambling"]
        return now["verdict"], now["reasons"]

    texts = {1: A_TEXT, 2: B_TEXT}
    collected.llm.segments = lambda prompt: reading.SegmentsDraft(segments=[reading.SegmentText(number=n, quote=q) for n, q in texts.items()])
    collected.llm.fits = lambda prompt: reading.FitDraft(fits=[
        reading.FitLine(block=b, activity="gambling", answer="unlikely") for b in ("segment-1", "segment-2", "profile")])
    collected.collect()
    assert gambling() == ("not_involved_derived", [])
    _correct(collected, "segment-1", "gambling", "stated", "They run casinos.")
    texts[1] = "steel tubes"
    dropped = ("limited", ['A corrected answer "stated" for A was dropped. Set the fit again.'])
    for _ in range(2):
        collected.collect()
        assert gambling() == dropped
    _correct(collected, "segment-2", "gambling", "unlikely")
    assert gambling() == dropped
    _correct(collected, "segment-1", "gambling", "unlikely")
    assert gambling() == ("not_involved_derived", [])


def test_a_dropped_correction_of_a_part_without_text_is_settled_by_any_block(collected):
    _correct(collected, "segment-1", "gambling", "stated")
    collected.llm.segments = lambda prompt: reading.SegmentsDraft()
    collected.collect()
    _correct(collected, "profile", "oil", "unlikely")
    assert len(collected.evidence().dropped_corrections) == 1
    _correct(collected, "profile", "gambling", "unlikely")
    assert collected.evidence().dropped_corrections == []


def test_a_collection_uses_the_newest_rules(collected):
    activities = [a.model_copy(update={"search_words": ["poker"]}) if a.id == "gambling" else a for a in standard_rules().activities]
    save_rules(collected.dsn, 1, standard_rules().model_copy(update={"activities": activities}), "Ana")
    assert state(collected.client, collected.url)["by_id"]["gambling"]["evidence_outdated"] is True
    evidence = collected.collect()
    assert next(s for s in evidence.searches if s.activity == "gambling").words == ["poker"]
    assert state(collected.client, collected.url)["by_id"]["gambling"]["evidence_outdated"] is False


def test_the_state_of_a_collection(collected):
    def job(status: str, error: str | None, age: timedelta) -> dict:
        with transaction(collected.dsn) as s:
            s.execute(text("INSERT INTO jobs (kind, params, status, error, created_at) VALUES (:k, CAST(:p AS jsonb), :s, :e, :t)"), {
                "k": involvement.JOB, "p": json.dumps({"company_id": str(collected.company)}), "s": status, "e": error, "t": datetime.now(UTC) - age})
        s = state(collected.client, collected.url)
        return s["collection"], s["collection_error"]

    assert job("failed", "old", timedelta(days=1)) == ("done", None)  # the evidence is newer
    assert job("failed", "RuntimeError: model down", timedelta()) == ("failed", "RuntimeError: model down")
    assert job("queued", None, timedelta()) == ("running", None)


def test_a_collection_that_ends_while_the_overview_is_read_still_counts_as_running(collected, monkeypatch):
    """Else the answer has no evidence and no running collection, and the screen stops asking (Journeys run 53133604256)."""
    with transaction(collected.dsn) as s:
        s.execute(text("DELETE FROM app_documents WHERE namespace = :n"), {"n": NAMESPACE})
        s.execute(text("INSERT INTO jobs (kind, params, status) VALUES (:k, CAST(:p AS jsonb), 'running')"), {"k": involvement.JOB, "p": json.dumps({"company_id": str(collected.company)})})
    load = overview_module.load

    def load_then_end(*args):
        found = load(*args)
        with transaction(collected.dsn) as s:
            s.execute(text("UPDATE jobs SET status = 'done' WHERE kind = :k"), {"k": involvement.JOB})
        return found

    monkeypatch.setattr(overview_module, "load", load_then_end)
    assert state(collected.client, collected.url)["collection"] == "running"


def test_confirmations_are_kept_as_a_list(client):
    seed()
    for _ in range(2):
        assert confirm(client, "gambling", state(client)).status_code == 200
    dsn = get_settings().postgres_dsn
    ((_, stored),) = JsonDocumentRepo(dsn, review.CONFIRMED).list_items()
    assert [c["verdict"] for c in stored["confirmations"]] == ["not_involved_derived"] * 2
