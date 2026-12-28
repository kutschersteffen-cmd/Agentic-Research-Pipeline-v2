"""Stores an analyst's reference case the way earlier versions of the app did; trials and the Argus workbench still read them."""

from arp.config import Settings
from arp.extraction.reference_cases import _repo


def add_case(dsn: str, schema_id: str, company_id: str, field_id: str, value) -> None:
    case = {"company_id": company_id, "field_id": field_id, "period_end": None, "value": value, "source": "analyst",
            "run_id": None, "schema_version": None, "note": None}
    repo = _repo(Settings(postgres_dsn=dsn))
    repo.put(schema_id, {"cases": [*(repo.get(schema_id) or {}).get("cases", []), case]})
