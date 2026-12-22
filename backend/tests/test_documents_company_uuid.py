"""S5-02: the company page sends the company's registry UUID; files are filed, and listed, under its universe key."""

import pytest
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.deps import get_document_content_store
from arp.api.main import app
from arp.api.routers.documents import _pdf_path
from arp.config import Settings, get_settings
from arp.db.companies import ensure_universe_company
from arp.db.session import transaction
from arp.schemas.common import DocType
from arp.storage.document_store import DocumentContentStore
from tests.postgres_helpers import pg_dsn

pytestmark = pytest.mark.usefixtures("pg")


@pytest.fixture
def client(tmp_path):
    settings = Settings(documents_dir=tmp_path / "documents", postgres_dsn=pg_dsn())
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    app.dependency_overrides[deps.settings_dep] = lambda: settings
    app.dependency_overrides[get_document_content_store] = lambda: store
    yield TestClient(app), settings
    app.dependency_overrides.pop(deps.settings_dep, None)
    app.dependency_overrides.pop(get_document_content_store, None)
    get_settings.cache_clear()


def test_a_company_uuid_lists_and_receives_files_under_its_universe_key(client):
    c, settings = client
    with transaction(pg_dsn()) as session:
        uuid = str(ensure_universe_company(session, "RWE", name="RWE AG"))
    report = settings.documents_dir / "RWE" / "10-K"
    report.mkdir(parents=True)
    (report / "rwe.pdf").write_bytes(b"%PDF-1.4")

    assert [d["filename"] for d in c.get(f"/api/documents/{uuid}").json()["documents"]] == ["rwe.pdf"]

    up = c.post("/api/documents/upload", data={"company_id": uuid, "doc_type": "10-K"}, files={"file": ("new.pdf", b"x")})
    assert up.status_code == 200, up.text
    assert (report / "new.pdf").is_file() and not (settings.documents_dir / uuid).exists()
    assert c.get(f"/api/documents/{uuid}/10-K/rwe.pdf/raw").status_code == 200  # the listed file opens by the same id
    assert _pdf_path(settings, uuid, DocType.ANNUAL_REPORT_10K, "rwe.pdf") == (report / "rwe.pdf").resolve()  # pages and boxes


def test_a_key_that_is_not_a_uuid_is_used_as_it_is(client):
    c, settings = client
    c.post("/api/documents/upload", data={"company_id": "ACME", "doc_type": "10-K"}, files={"file": ("a.pdf", b"x")})
    assert (settings.documents_dir / "ACME" / "10-K" / "a.pdf").is_file()
