import os
import re

import pytest

from arp.research.indirect_exposure.factory import sectors
from arp.schemas.thematic import OLD_FORMAT_MESSAGE
from arp.storage.taxonomy_store import TaxonomyStore


def test_sectors_count_and_first():
    assert len(sectors()) == 163
    assert sectors()[0] == "Cultivation of paddy rice"
    assert not any(re.search(r" \(\d+\)$", s) for s in sectors())


DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")


def _valid_taxonomy_doc(taxonomy_id: str, version: int, **extra) -> dict:
    return {
        "taxonomy_id": taxonomy_id,
        "name": "T",
        "version": version,
        "derivation_method": "manual",
        "source_notes": "",
        "status": "draft",
        "ratified_by": None,
        "ratified_at": None,
        "based_on_version": None,
        "created_at": "2026-01-01T00:00:00Z",
        "theme": {
            "name": "x",
            "description": "d",
            "activities": [
                {
                    "activity_id": "a1",
                    "name": "A1",
                    "in_scope_description": "in",
                    "out_of_scope_description": "out",
                    "seed_keywords": ["kw"],
                    "core_isic_codes": ["B07"],
                    "standards_mapping": {
                        "activity_id": "a1",
                        "activity_name": "A1",
                        "unmapped_isic_codes": ["B07"],
                    },
                },
                {
                    "activity_id": "a2",
                    "name": "A2",
                    "in_scope_description": "in",
                    "out_of_scope_description": "out",
                    "seed_keywords": ["kw2"],
                    "core_isic_codes": [],
                },
            ],
        },
        **extra,
    }


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set")
def test_postgres_taxonomy_store_list_versions_rejects_unmigrated():
    from arp.db.json_document_repo import JsonDocumentRepo
    from arp.db.migrations import upgrade_head
    from tests.postgres_helpers import reset_postgres_tables

    upgrade_head(DSN)
    reset_postgres_tables(DSN)
    try:
        versions_repo = JsonDocumentRepo(DSN, "taxonomy_versions")
        latest_repo = JsonDocumentRepo(DSN, "taxonomy_latest")
        versions_repo.put("t1:v1", _valid_taxonomy_doc("t1", 1))
        latest_repo.put("t1", {"latest_version": 1})

        store = TaxonomyStore(dsn=DSN)
        with pytest.raises(ValueError, match=re.escape(OLD_FORMAT_MESSAGE)):
            store.get("t1")
        with pytest.raises(ValueError, match=re.escape(OLD_FORMAT_MESSAGE)):
            store.list_all()
        with pytest.raises(ValueError, match=re.escape(OLD_FORMAT_MESSAGE)):
            store.list_versions("t1")
    finally:
        reset_postgres_tables(DSN)


def test_a_blank_postgres_dsn_is_refused_by_the_store():
    with pytest.raises(ValueError, match="requires a dsn"):
        TaxonomyStore("   ")
