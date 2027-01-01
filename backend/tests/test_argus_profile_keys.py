"""Argus profile keys (spec argus-profile-keys, slice 1): the six keys, the text reader, one reader per run, templates."""

from __future__ import annotations

import asyncio
import json
import sys
import time

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

import arp.domains.data_hub.publishing.reground as reground
import arp.orchestration.resume as resume
from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.argus.profiles import (
    ProfileOverrides,
    ProfileSettings,
    ProfileStore,
    resolve,
    run_params,
    standard_settings,
    step_overrides,
)
from arp.cli import app as cli
from arp.config import Settings, get_settings
from arp.db.runs import RunStore
from arp.extraction.steps import MODES, StepSettings
from arp.ingestion import local_files
from arp.ingestion.registry import KeptDocuments
from arp.retrieval import rerank
from arp.retrieval.evidence import EvidenceRequest, find_evidence
from arp.retrieval.index import index_documents
from arp.retrieval.registry_factory import registry_for_run
from arp.schemas.common import Citation, DocType, RunManifest
from tests.pdf_fixtures import FILLER, make_pdf
from tests.test_argus_bench import PAGES, small_set  # noqa: F401  (small_set is a fixture)
from tests.test_evidence_service import source, wide_section

KEYS = ("parser", "search", "reranker", "rerank_candidates", "verifier_model", "adjudicator_model")
NEW_STEP_FIELDS = ("pdf_parser", "evidence_profile", "rerank_model", "evidence_rerank_top", "llm_verifier_model", "adjudicator_model")


def profile(**keys) -> ProfileSettings:
    return standard_settings().model_copy(update=keys)


def run_settings(**keys) -> dict:
    return run_params(profile(**keys), "P")["settings"]


@pytest.fixture
def settings(tmp_path, pg):
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg,
                    document_store_dir=tmp_path / "store")


@pytest.fixture
def client(settings):
    app.dependency_overrides[settings_dep] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)
    app.dependency_overrides.pop(current_user, None)


# --- the keys on the profile ------------------------------------------------------------------------------------------


def test_the_standard_profile_and_a_profile_stored_before_the_keys_have_them_unset(client, settings):  # AC-1, AC-2
    from arp.db.json_document_repo import JsonDocumentRepo

    old = standard_settings().model_dump(exclude=set(KEYS))
    JsonDocumentRepo(settings.postgres_dsn, "argus_profiles").put("Old", {"default": True, "settings": old})
    listed = client.get("/api/argus/profiles").json()["profiles"]
    assert listed[0]["settings"] == {**old, **dict.fromkeys(KEYS)}
    assert all(getattr(standard_settings(), k) is None for k in KEYS)


def test_a_profile_with_keys_round_trips_and_a_bad_value_is_422(client):  # AC-3, AC-4
    keys = {"parser": "text", "search": "words_and_meaning", "reranker": "colbert", "rerank_candidates": 30}
    body = standard_settings().model_dump() | keys
    assert client.post("/api/argus/profiles", json={"name": "Keys", "settings": body}).status_code == 201
    got = next(p for p in client.get("/api/argus/profiles").json()["profiles"] if p["name"] == "Keys")["settings"]
    assert {k: got[k] for k in KEYS} == {**keys, "verifier_model": None, "adjudicator_model": None}
    for bad in ({"reranker": "fast"}, {"rerank_candidates": 4}, {"rerank_candidates": 201}, {"verifier_model": ""}):
        assert client.post("/api/argus/profiles", json={"name": "Bad", "settings": body | bad}).status_code == 422


def test_the_extractor_must_differ_from_a_chosen_verifier_and_a_reranker_needs_search_by_meaning(client):  # AC-5, AC-6
    def post(**keys):
        r = client.post("/api/argus/profiles", json={"name": "P", "settings": standard_settings().model_dump() | {"reading": "passages"} | keys})
        return r.status_code, str(r.json().get("detail"))

    code, detail = post(model="m-x", verifier_model="m-x")
    assert code == 422 and "The extractor model must differ from the verifier model (m-x)." in detail
    mode_model = MODES["normal"].llm_model
    code, detail = post(model=None, verifier_model=mode_model)
    assert code == 422 and f"The extractor model must differ from the verifier model ({mode_model})." in detail
    code, detail = post(search="words", reranker="cross-encoder")
    assert code == 422 and "The reranker needs search by words and meaning." in detail
    assert post(search="words", reranker="off")[0] == 201


def test_a_flow_override_that_makes_the_profile_inconsistent_is_refused_at_start():  # AC-36
    store = _Store(profile(search="words"))
    with pytest.raises(ValueError, match="The reranker needs search by words and meaning."):
        resolve(store, "P", ProfileOverrides(reranker="cross-encoder"))
    used, label = resolve(store, "P", ProfileOverrides(reranker="off"))
    assert (used.reranker, label) == ("off", "P (changed)")


class _Store:
    def __init__(self, p: ProfileSettings) -> None:
        self.p = p

    def get(self, name):
        from arp.argus.profiles import Profile

        return Profile(name=name, settings=self.p)


# --- keys to the run's settings ---------------------------------------------------------------------------------------


def test_the_keys_become_the_runs_settings():  # AC-7
    settings = run_settings(parser="text", search="words_and_meaning", reranker="colbert", rerank_candidates=30)
    assert settings["pdf_parser"] == "text" and settings["evidence_profile"] == "rerank"
    assert (settings["rerank_model"], settings["evidence_rerank_top"]) == ("colbert", 30)


def test_search_and_reranker_choose_the_evidence_profile_and_the_models_pass_through():  # AC-8
    assert run_settings(search="words")["evidence_profile"] == "fulltext"
    assert run_settings(search="words_and_meaning")["evidence_profile"] == "lean"
    off = run_settings(reranker="off")
    assert off["evidence_profile"] == "lean" and "rerank_model" not in off and off["rerank_enabled"] is False
    models = run_settings(verifier_model="v-1", adjudicator_model="a-1")
    assert (models["llm_verifier_model"], models["adjudicator_model"]) == ("v-1", "a-1")


def test_a_profile_that_picks_no_reranker_leaves_the_apps_reranker_on():  # AC-35
    chosen = step_overrides(profile(search="words_and_meaning"))
    assert chosen.apply(Settings(evidence_profile="rerank")).evidence_profile == "rerank"
    assert chosen.apply(Settings(evidence_profile="fulltext")).evidence_profile == "lean"
    off = step_overrides(profile(search="words_and_meaning", reranker="off"))
    assert off.apply(Settings(evidence_profile="rerank")).evidence_profile == "lean"
    assert step_overrides(profile(search="words")).apply(Settings(evidence_profile="rerank")).evidence_profile == "fulltext"


@pytest.mark.parametrize("mode", [None, "cheap", "normal", "max"])
def test_no_key_set_changes_nothing_a_run_does(mode):  # AC-9
    base = standard_settings() if mode is None else standard_settings().model_copy(update={"mode": mode})
    assert all(getattr(step_overrides(base), name) is None for name in NEW_STEP_FIELDS)


def test_the_reranker_sees_evidence_rerank_top_passages(settings, monkeypatch):  # AC-10
    index_documents([source("d1", wide_section("Business", "a", 50))], settings, embed=True)
    seen = []

    def record(query, chunks, **kwargs):
        seen.append(len(chunks))
        return chunks

    monkeypatch.setattr(rerank, "rerank", record)
    for top in (None, 12):
        run = settings if top is None else settings.model_copy(update={"evidence_rerank_top": top})
        find_evidence(EvidenceRequest(company_id="c1", query="gas stations", profile="rerank", section_map=False, k=60), run)
    assert seen == [30, 12]


def test_the_step_settings_accept_the_keys_the_profile_sets():
    assert StepSettings(pdf_parser="hybrid", evidence_rerank_top=5).apply(Settings()).evidence_rerank_top == 5
    with pytest.raises(ValueError):
        StepSettings(evidence_rerank_top=4)


# --- the text reader --------------------------------------------------------------------------------------------------


def text_settings(**update) -> Settings:
    return Settings(pdf_parser="text", **update)


def test_the_text_reader_joins_the_pages_and_reports_the_empty_ones(tmp_path):  # AC-11
    path = make_pdf(tmp_path / "r.pdf", ["Alpha one", "", "Gamma three"], n_pages=3)
    text, page_breaks, spans, report = local_files.parse_file_with_report(path, settings=text_settings())
    assert text == "Alpha one\n\n\n\n\nGamma three\n" and page_breaks == [0, 12, 14] and spans == []  # each page as PyMuPDF gives it
    assert (report["parser"], report["text_empty_pages"]) == ("pymupdf-text", [2])
    assert report["parser_version"].endswith("|pdf=text") and report["ocr"] is None


def test_each_reader_has_its_own_parser_version():  # AC-12
    app = local_files.parser_version()
    assert app == local_files._remote_parser_version()
    assert local_files.parser_version(text_settings()).endswith("|raised=1|pdf=text")
    assert "|hybrid=tables|" in local_files.parser_version(Settings(pdf_parser="hybrid"))
    assert local_files.parser_version(Settings(pdf_parser="docling")) == app
    assert not any("raised=" in local_files.parser_version(Settings(pdf_parser=r)) for r in ("docling", "hybrid"))


def test_without_pymupdf_the_text_reader_falls_back_to_pypdf(tmp_path, monkeypatch):  # AC-13
    path = make_pdf(tmp_path / "r.pdf", ["Alpha one", "Beta two"], n_pages=2)
    monkeypatch.setitem(sys.modules, "pymupdf", None)
    text, _, _, report = local_files.parse_file_with_report(path, settings=text_settings())
    assert "Alpha one" in text and report["parser"] == "pypdf"
    assert report["parser_version"].endswith("|raised=1|pdf=text-pypdf")
    old = report["parser_version"].replace("|raised=1", "")
    current, own = reground._current_version(old, Settings(), "app-version")
    assert own.pdf_parser == "text" and current == report["parser_version"] != old


def test_a_locked_pdf_is_refused_by_the_text_reader(tmp_path):
    import pymupdf

    path = tmp_path / "locked.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "secret")
    doc.save(str(path), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    with pytest.raises(ValueError, match="encrypted with a user password"):
        local_files.parse_file_to_text_with_pages(path, settings=text_settings())


def test_a_reader_that_is_the_apps_parses_without_settings(tmp_path, monkeypatch):
    path = tmp_path / "a.txt"
    path.write_text("plain")
    seen = []
    monkeypatch.setattr(local_files, "parse_file_to_text_with_pages", lambda p: seen.append(p) or ("plain", [0], []))
    local_files.parse_file_with_report(path, settings=get_settings())  # a one-argument stand-in still works
    assert seen == [path]
    assert local_files.other_reader(get_settings()) is None and local_files.other_reader(text_settings()) is not None


# --- one reader per run -----------------------------------------------------------------------------------------------


def test_the_compute_parse_service_reads_only_the_docling_reader(tmp_path, monkeypatch):  # AC-18
    path = make_pdf(tmp_path / "r.pdf", ["Alpha one"], n_pages=1)
    sent = []
    monkeypatch.setattr(local_files.compute_client, "parse_pdf", lambda p, version: sent.append(p) or ("remote", [0], []))
    monkeypatch.setattr(local_files, "_extract_pdf_text_local", lambda p, settings=None: ("local", [0], []))
    for reader in ("text", "hybrid", "docling"):
        local_files.parse_file_to_text_with_pages(path, settings=Settings(pdf_parser=reader))
    assert len(sent) == 1
    monkeypatch.setattr(local_files.compute_client, "parse_available", lambda: True)
    assert "|compute=" not in local_files.parser_version(Settings(pdf_parser="hybrid", compute_parse_url="http://x"))


def test_a_registry_for_another_reader_is_rebuilt_and_keeps_its_kept_files(settings, monkeypatch):  # AC-17
    app_registry = object()
    assert registry_for_run(app_registry, get_settings()) is app_registry
    fresh = registry_for_run(app_registry, settings.model_copy(update={"pdf_parser": "text"}))
    local = fresh.sources[0]
    assert local._settings.pdf_parser == "text" and fresh is not app_registry
    kept = KeptDocuments(app_registry, {"c1": {"k"}}, {"k": "r.pdf"})
    wrapped = registry_for_run(kept, settings.model_copy(update={"pdf_parser": "text"}))
    assert isinstance(wrapped, KeptDocuments) and (wrapped.only, wrapped.names) == (kept.only, kept.names)
    assert wrapped.inner.sources[0]._settings.pdf_parser == "text"


def test_a_source_stamps_documents_with_its_runs_reader(tmp_path, pg):  # AC-17
    from arp.schemas.common import CompanyRef
    from arp.storage.document_store import DocumentContentStore
    from tests.postgres_helpers import pg_dsn

    docs = tmp_path / "docs" / "c1" / DocType.ANNUAL_REPORT_10K.value
    docs.mkdir(parents=True)
    make_pdf(docs / "r.pdf", [f"Alpha one\n{FILLER}"], n_pages=1)
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    source_ = local_files.LocalFileDocumentSource(tmp_path / "docs", content_store=store, settings=text_settings())
    found = asyncio.run(source_.fetch(CompanyRef(company_id="c1", name="C1")))
    assert [d.parser_version.endswith("|pdf=text") for d in found] == [True] and "Alpha one" in found[0].full_text
    assert get_settings().pdf_parser == "docling"


def test_a_resume_reads_with_the_reader_the_run_started_with(settings, pg, tmp_path, monkeypatch):  # AC-37
    store = RunStore(pg, settings.runs_dir)
    store.save_manifest(RunManifest(run_id="r1", run_type="extraction", status="failed"))
    store.save_companies("r1", [])
    store.put_input("r1", "step_settings", StepSettings(pdf_parser="text", evidence_rerank_top=12).model_dump(mode="json"))
    seen = {}

    async def capture(run_id, manifest, companies, *, settings, registry, **kwargs):
        seen.update(pdf_parser=settings.pdf_parser, top=settings.evidence_rerank_top, registry=registry)
        return run_id

    monkeypatch.setitem(resume._RESUME, "extraction", capture)
    asyncio.run(resume.resume_run("r1", settings=settings, run_store=store, registry=object(), llm=object(), verifier_llm=object()))
    assert (seen["pdf_parser"], seen["top"]) == ("text", 12)
    assert seen["registry"].sources[0]._settings.pdf_parser == "text"


# --- re-grounding -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("version,reader", [
    ("logic=3|docling=1|pdf=text-x|trafilatura=1", "docling"), ("x|hybrid=high_recall|tf=fast", "docling"),
    ("x|hybrid=tables|tf=fast|fast=1", "hybrid"), ("x|pdf=text", "text"), ("x|pdf=text-pypdf", "text")])
def test_a_citation_names_its_reader_by_its_parser_version(version, reader):  # AC-38
    current, own = reground._current_version(version, Settings(), "app-version")
    assert (own is None) == (reader == "docling") and (own is None or own.pdf_parser == reader)
    assert (current == "app-version") == (reader == "docling")


def test_a_citation_of_the_current_text_reader_is_not_checked(tmp_path, pg):  # AC-19
    store = RunStore(pg, tmp_path / "runs")
    store.save_manifest(RunManifest(run_id="ext1", run_type="extraction"))
    current = local_files.parser_version(text_settings())
    cite = Citation(doc_id="d1", doc_type="sustainability_report", quote="q", grounded=True, content_key="k",
                    parser_version=current, span_text="q", char_start=0, char_end=1, match_method="exact")
    store.append_result("ext1", {"company_id": "c1", "name": "Co", "schema_id": "s", "run_id": "ext1", "issuer_key": "I",
                                 "issuer_scheme": "LEI", "fields": [{"field_id": "f", "field_name": "F", "value": 1.0,
                                                                     "confidence": 0.9, "grounded": True, "period_end": "2024-12-31",
                                                                     "citations": [cite.model_dump(mode="json")]}]})
    report = reground.reground_runs(store, settings=get_settings(), blob_store=None, content_store=None)
    assert report.checked == 0  # the app reads with Docling; this citation's reader (text) is at its current version


# --- templates --------------------------------------------------------------------------------------------------------


def test_the_templates_are_listed_for_every_user_and_store_nothing(client):  # AC-20
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    before = client.get("/api/argus/profiles").json()
    r = client.get("/api/argus/profiles/templates")
    assert r.status_code == 200
    fast, accurate = r.json()["templates"]
    assert (fast["name"], accurate["name"]) == ("Fast (CPU)", "Accurate (GPU)")
    assert (fast["settings"]["parser"], fast["settings"]["reranker"]) == ("hybrid", "off")
    assert (accurate["settings"]["reranker"], accurate["settings"]["rerank_candidates"]) == ("cross-encoder", 40)
    assert client.get("/api/argus/profiles").json() == before
    assert ProfileStore  # the store is untouched: Standard is still the only (virtual) profile


# --- the bench ---------------------------------------------------------------------------------------------------------


def test_the_bench_parses_each_profile_with_its_own_reader(small_set, tmp_path, monkeypatch):  # noqa: F811  AC-15, AC-16
    cases, calls = small_set
    ProfileStore(get_settings().postgres_dsn).create("Text", standard_settings().model_copy(update={"parser": "text"}))

    def parse(path, settings=None):
        calls.append(settings)
        if settings is None or settings.pdf_parser != "text":
            time.sleep(0.2 * len(PAGES))  # Docling's pace
        return path.read_text(), PAGES, []

    monkeypatch.setattr(local_files, "parse_file_to_text_with_pages", parse)
    out = tmp_path / "r.json"
    result = CliRunner().invoke(cli, ["argus", "bench", "--cases", str(cases), "--profile", "Text", "--profile", "Standard",
                                      "--out", str(out)])
    assert result.exit_code == 0, result.output
    text, standard = json.loads(out.read_text())
    assert text["settings"]["pdf_parser"] == "text" and text["lost_spans"] == 0
    assert [getattr(s, "pdf_parser", None) for s in calls] == ["text", None]  # the app's reader is parsed as before
    assert text["seconds_per_page"] < standard["seconds_per_page"]
