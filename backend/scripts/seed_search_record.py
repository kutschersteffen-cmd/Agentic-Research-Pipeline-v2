"""Seeds a company for the search record of the controversial activities (spec nine-fact-schemas, AC-20): an English report
with two pages nobody can read, a French one, and a document the search does not know. Its evidence is not collected yet.
With ARP_STANDINS_DIR set (as the API and the worker have it) it writes the answers of the stand-in model as well. Prints the
ids as JSON; then `POST /api/companies/<ref>/involvement/collect`.

    ARP_STANDINS_DIR=/tmp/arp-standins bash backend/scripts/e2e_stack.sh up
    ARP_STANDINS_DIR=/tmp/arp-standins python backend/scripts/seed_search_record.py
"""

from __future__ import annotations

import json
import os
from datetime import date
from uuid import UUID

from arp.config import get_settings
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.observation_types import ObservationIn
from arp.db.observations import record
from arp.db.session import transaction
from arp.domains.argus.involvement.facts import published
from arp.retrieval.content_store_factory import content_store_for
from arp.retrieval.index import index_documents, read_document
from arp.schemas.segment_fields import EXTERNAL, GROUP, NACE_SHARE

KEY, NAME, YEAR = "search-record-demo", "Search Record Demo", 2025
PUMPS = "The Pumps segment develops, builds and sells water pumps for the industry and for the cities of the region."
ENGLISH = ["# Annual report 2025\nThe company makes pumps.", f"# Segment information\n{PUMPS}", "", "# Strategy\nThe plan of the company is to grow in the region.",
           "# People\nThe number of people in the company rose.", "# Risks\nThe price of steel is the main risk.", " . ", "# Outlook\nThe company expects a good year."]
FRENCH = ["# Rapport annuel 2024\nLa société fabrique des pompes pour les villes et les industries de la région.",
          "# Activité\nLes ventes de la société sont en hausse dans les pays de la région et dans le reste du monde."]
NOTE = ["# Supplier note 2025\nThe suppliers of the company are in the region."]
DOCUMENTS = [("search_record_ar_2025", "annual_report", "Annual report 2025", ENGLISH, True), ("search_record_ra_2024", "annual_report", "Rapport annuel 2024", FRENCH, True),
             ("search_record_note_2025", "other", "Supplier note 2025", NOTE, False)]
ANSWERS = {"SegmentsDraft": {"segments": [{"number": 1, "quote": PUMPS}]}, "FitDraft": {"fits": []}, "SortDraft": {"passages": []}}


def _company() -> UUID:
    with transaction() as s:
        found = resolve(s, [(m.IdScheme.INTERNAL, KEY), (m.IdScheme.UNIVERSE, KEY)], name=NAME, allow_create=True).company_id
        assert found is not None
        return found


def _revenue(company_id: UUID) -> None:
    """One segment with all the revenue: a collection needs published segment revenue."""
    if published(company_id):
        return
    facts = [(GROUP, "", 500, "EUR million"), (EXTERNAL, "segment:Pumps", 500, "EUR million"), (NACE_SHARE, "segment:Pumps nace:28.13", 100, None)]
    with transaction() as s:
        record(s, [ObservationIn(
            company_id=company_id, field_id=field, field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=date(YEAR, 12, 31), basis=basis,
            value=value, unit=unit, canonical_value=value * 1e6 if unit else value, canonical_unit=unit and "EUR", value_state=m.ValueState.FOUND,
            route=m.Route.AUTO_ACCEPT, method="demo") for field, basis, value, unit in facts])


def _documents() -> None:
    settings = get_settings()
    store = content_store_for(settings)
    for doc_id, doc_type, title, pages, indexed in DOCUMENTS:
        text = "\n\n".join(pages)
        breaks = [sum(len(p) + 2 for p in pages[:n]) for n in range(len(pages))]
        store.store(doc_id, key_kind="file_bytes", parser_version="demo", source_suffix=".md", byte_size=len(text), text=text, page_breaks=breaks)
        store.register_document(doc_id=doc_id, company_id=KEY, doc_type=doc_type, content_key=doc_id, title=title, local_path=None, source_url=None)
        if indexed:
            with transaction() as s:
                document = read_document(s.get_one(m.Document, doc_id), store, "demo")
            assert document is not None
            index_documents([document], settings, embed=False)


def _stand_ins() -> None:
    if folder := get_settings().standins_dir:
        (folder / "model").mkdir(parents=True, exist_ok=True)
        for name, output in ANSWERS.items():
            (folder / "model" / f"{name}.json").write_text(json.dumps({"output": output}))


def main() -> dict:
    company_id = _company()
    _documents()
    _revenue(company_id)
    _stand_ins()
    out = {"ref": str(company_id), "english": DOCUMENTS[0][0], "french": DOCUMENTS[1][0], "not_indexed": DOCUMENTS[2][0]}
    print(json.dumps(out))
    return out


if __name__ == "__main__":
    os.environ.setdefault("ARP_POSTGRES_DSN", "postgresql+psycopg://arp:arp@localhost:5432/arp_test")  # as e2e_stack.sh
    main()
