import pytest

from arp.storage.document_store import DocumentContentStore, derive_doc_id
from tests.postgres_helpers import pg_dsn

pytestmark = pytest.mark.usefixtures("pg")


def _register(store, company_id, content_key):
    store.register_document(
        doc_id=derive_doc_id(company_id, "10-K", content_key), company_id=company_id, doc_type="10-K",
        content_key=content_key, title=content_key, local_path=None, source_url=None,
    )


def test_readiness_counts_registered_and_parsed(tmp_path):
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    _register(store, "acme", "key_a")
    _register(store, "acme", "key_b")
    store.store("key_a", key_kind="file_bytes", parser_version="v1", source_suffix=".pdf", byte_size=10, text="t", page_breaks=[])

    result = store.readiness_by_company(["acme", "zeta"])

    assert result["acme"]["registered"] == 2
    assert result["acme"]["parsed"] == 1
    assert result["acme"]["doc_types"] == ["10-K"]
    assert "zeta" not in result


def test_readiness_batches_large_id_lists(tmp_path):
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    _register(store, "id1500", "key_a")

    result = store.readiness_by_company([f"id{i}" for i in range(2000)])

    assert list(result) == ["id1500"]
