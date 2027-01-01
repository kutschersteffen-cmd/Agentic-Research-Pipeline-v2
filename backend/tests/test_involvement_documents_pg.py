"""The search record of the controversial activities (spec nine-fact-schemas, slice 5): which documents a collection searched,
and that the collections it replaces stay."""

from __future__ import annotations

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.domains.argus.involvement.documents import _empty_pages
from arp.domains.argus.involvement.export import _documents
from arp.domains.argus.involvement.model import SearchedDocument
from arp.storage.parsed_content_cache import ParsedContent
from scripts import seed_search_record
from tests.test_involvement_collect_pg import world  # noqa: F401


@pytest.fixture
def seeded(world):  # noqa: F811
    """The company of the seed, collected once."""
    app.dependency_overrides[current_user] = lambda: Principal(user_id="ana", name="Ana", role="analyst")
    world.company = seed_search_record._company()
    world.ids = seed_search_record.main()
    world.collect()
    world.client, world.url = TestClient(app), f"/api/companies/{world.company}/involvement"
    yield world
    app.dependency_overrides.pop(current_user, None)


def _get(w, path: str = ""):
    answer = w.client.get(w.url + path)
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_a_collection_records_every_document(seeded):  # AC-20
    def document(doc_id, title, year, **read):
        return {"doc_id": seeded.ids[doc_id], "title": title, "year": year, "searched": False, "pages": None, "empty_pages": [], "language": None, "words_fit": None, **read}

    assert _get(seeded)["documents"] == [
        document("english", "Annual report 2025", 2025, searched=True, pages=8, empty_pages=[3, 7], language="en", words_fit=True),
        document("not_indexed", "Supplier note 2025", 2025),
        document("french", "Rapport annuel 2024", 2024, searched=True, pages=2, language="fr", words_fit=False)]


def test_the_excel_file_has_a_row_for_each_document(seeded):  # AC-23
    sheet = load_workbook(BytesIO(seeded.client.get(f"{seeded.url}/export.xlsx").content))["Searched documents"]
    assert [[c.value for c in row] for row in sheet][1:] == [
        ["Annual report 2025", 2025, "yes", 8, "3, 7", "English", "yes"], ["Supplier note 2025", 2025, "no", None, None, None, None],
        ["Rapport annuel 2024", 2024, "yes", 2, None, "French", "no"]]


def test_the_excel_file_says_when_nothing_was_recorded():
    assert list(_documents(None)) == [["This search did not record its documents. Collect again."]]
    unknown = SearchedDocument(doc_id="d", title="Scan", year=None, searched=True)
    assert list(_documents([unknown])) == [["Scan", None, "yes", None, None, "unknown", "unknown"]]


def test_a_replaced_collection_stays_as_it_was(seeded):  # AC-21
    first = _get(seeded, "/collections/1")
    assert seeded.client.post(f"{seeded.url}/items", json={"activity": "oil", "effect": "open", "note": "To check", "url": "https://example.com"}).status_code == 201
    corrected = _get(seeded, "/collections/2")
    seeded.collect()
    listed = _get(seeded, "/collections")
    assert [(c["version"], c["current"]) for c in listed] == [(3, True), (2, False)]
    assert listed[0]["collected_at"] > listed[1]["collected_at"] == first["collected_at"]
    assert _get(seeded, "/collections/2?year=2025") == corrected | {"current": False}
    assert corrected["documents"] == first["documents"] and len(corrected["items"]) == 1 and corrected["fits"]
    assert seeded.client.get(f"{seeded.url}/collections/1").status_code == 404  # the same collection, before the item was added
    assert _get(seeded, "/collections?year=2020") == []


@pytest.mark.parametrize(("pages", "empty"), [
    (["Text", "", " .\n", "7"], [2, 3]),
    (["<!-- image -->", "<!-- image -->\nText"], [1]),  # the parser's mark for a picture is no text of the page
])
def test_a_page_without_a_letter_or_digit_has_no_readable_text(pages, empty):
    breaks = [sum(map(len, pages[:n])) for n in range(len(pages))]
    assert _empty_pages(ParsedContent("key", "".join(pages), breaks, "sha")) == empty
