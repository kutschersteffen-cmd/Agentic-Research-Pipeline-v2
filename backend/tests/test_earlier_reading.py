"""A docling upgrade whose readings were compared keeps the readings made before it: the app uses them under their own
label instead of reading every report again."""

import asyncio
import uuid
from importlib.metadata import version as pkg_version

import pytest
from typer.testing import CliRunner

from arp.argus.documents import reading
from arp.config import Settings
from arp.db.models import Document
from arp.ingestion import local_files
from arp.ingestion.edgar import _edgar_parser_version
from arp.ingestion.local_files import LocalFileDocumentSource, earlier_version, earlier_versions, parser_version, stored_reading
from arp.retrieval.index import _load
from arp.schemas.common import CompanyRef, DocType
from arp.storage.document_store import DocumentContentStore

NOW = "logic=3|docling=2.144.0|docling-core=2.105.0|trafilatura=2.3.1|openpyxl=3.1.5"
BEFORE = "logic=3|docling=2.140.0|docling-core=2.101.1|trafilatura=2.3.1|openpyxl=3.1.5"


@pytest.fixture
def world(tmp_path, pg, monkeypatch):
    """A report in the documents folder, and how often it was read."""
    monkeypatch.setattr(local_files, "_docling_parser_version", lambda: NOW)
    monkeypatch.setattr(local_files, "_plain_pdf", False)
    path = tmp_path / "documents" / "co" / "10-K" / "report.txt"
    path.parent.mkdir(parents=True)
    path.write_text("the report")
    reads = []

    def read(p, settings=None):
        reads.append(p)
        return "read now", [0], [], {}

    monkeypatch.setattr(local_files, "parse_file_with_report", read)
    return DocumentContentStore(tmp_path / "store", dsn=pg), path, reads


def _store(store, path, label, text):
    store.store(store.content_key_for_file(path), key_kind="file_bytes", parser_version=label, source_suffix=".txt",
                byte_size=1, text=text, page_breaks=[0])


def _fetch(store, tmp_path):
    source = LocalFileDocumentSource(tmp_path / "documents", store)
    [doc] = asyncio.run(source.fetch(CompanyRef(company_id="co", name="Co"), [DocType.ANNUAL_REPORT_10K]))
    return doc


def test_the_pair_names_the_installed_docling():
    """The next docling upgrade makes the entry inert: compare the readings, then add a pair or drop this one."""
    pytest.importorskip("docling")
    installed = f"|docling={pkg_version('docling')}|docling-core={pkg_version('docling-core')}|"
    assert installed in local_files._KEEPS_READINGS_OF


def test_only_the_docling_part_of_a_label_changes():
    assert earlier_version(NOW + "|hybrid=tables|tf=fast|fast=1") == BEFORE + "|hybrid=tables|tf=fast|fast=1"
    assert earlier_version(BEFORE) is None
    assert earlier_version(NOW.replace("2.144.0", "2.145.0")) is None


def test_readings_from_every_earlier_step_stay_in_use_the_oldest_first():
    assert earlier_versions(NOW.replace("logic=3", "logic=4")) == [BEFORE, NOW]
    assert earlier_versions(BEFORE) == []


def test_a_reading_with_coded_digits_is_read_again(world):
    store, path, _ = world
    key, now = store.content_key_for_file(path), NOW.replace("logic=3", "logic=5")
    assert earlier_versions(now) == [BEFORE, NOW, NOW.replace("logic=3", "logic=4")]
    _store(store, path, NOW.replace("logic=3", "logic=4"), "Revenue 9.\uf033\uf036\uf034")
    assert local_files.earlier_reading(store, key, now) is None
    _store(store, path, NOW, "Revenue as printed")
    assert local_files.earlier_reading(store, key, now).full_text == "Revenue as printed"


def test_an_sec_filing_label_has_no_earlier_step():
    assert earlier_versions("logic=4|trafilatura=2.3.1") == earlier_versions(_edgar_parser_version()) == []


def test_a_reading_from_before_the_upgrade_is_used_under_its_own_label(world, tmp_path):
    store, path, reads = world
    _store(store, path, BEFORE, "read before")
    doc = _fetch(store, tmp_path)
    assert (doc.full_text, doc.parser_version, reads) == ("read before", BEFORE, [])
    key = store.content_key_for_file(path)
    assert store.lookup(key, NOW) is None  # nothing is relabelled
    assert reading(store, key)[0] == 1


def test_a_reading_from_before_the_upgrade_stays_in_use_next_to_a_newer_one(world, tmp_path):
    store, path, _ = world
    _store(store, path, BEFORE, "read before")
    _store(store, path, NOW, "read again")
    assert _fetch(store, tmp_path).full_text == "read before"
    assert stored_reading(store, store.content_key_for_file(path)).parser_version == BEFORE


def test_a_new_report_is_read_and_labelled_with_the_new_version(world, tmp_path):
    store, path, reads = world
    doc = _fetch(store, tmp_path)
    assert (doc.full_text, doc.parser_version, len(reads)) == ("read now", NOW, 1)


def test_a_reading_of_any_other_version_is_not_used(world, tmp_path):
    store, path, reads = world
    _store(store, path, BEFORE.replace("2.140.0", "2.139.0"), "read long ago")
    assert _fetch(store, tmp_path).full_text == "read now"
    assert len(reads) == 1


def test_cache_prune_keeps_the_readings_still_in_use(world, monkeypatch):
    from arp.cli import documents as cli

    store, path, _ = world
    _store(store, path, BEFORE, "read before")
    _store(store, path, "logic=1|docling=1", "stale")
    monkeypatch.setattr(cli, "_document_content_store", lambda: store)
    assert CliRunner().invoke(cli.documents_app, ["cache-prune", "--yes"]).exit_code == 0
    key = store.content_key_for_file(path)
    assert store.lookup(key, BEFORE) and store.lookup(key, "logic=1|docling=1") is None


def test_parser_version_itself_is_the_new_one(world):
    assert parser_version(Settings(pdf_parser="docling", pdf_hybrid_routing_enabled=False)) == NOW


def test_the_index_is_built_from_the_reading_the_runs_use(world):
    store, path, _ = world
    _store(store, path, BEFORE, "read before")
    _store(store, path, NOW, "read again")
    row = Document(doc_id="d", company_id=uuid.uuid4(), doc_type="10-K", title="report", local_path=str(path),
                   content_key=store.content_key_for_file(path))
    doc = _load(row, store)
    assert (doc.full_text, doc.parser_version) == ("read before", BEFORE)
