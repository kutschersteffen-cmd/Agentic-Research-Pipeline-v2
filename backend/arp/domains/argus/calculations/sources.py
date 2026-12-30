"""The document and page an input was read from (spec calculation-workbench, "The company panel"): the run's own record of the value,
as for any cell. Reads the runs of the inputs, so only an answer for one company asks for it."""

from __future__ import annotations

from arp.db.runs import RunStore
from arp.domains.argus.calculations.views import ResultView
from arp.schemas.review import results_field_key


def add_sources(rows: list[ResultView], run_store: RunStore) -> None:
    """Sets `document` and `page` on every input that was read from a run; a value the run has no citation for keeps none."""
    records: dict[str, dict[str, dict]] = {}  # run id -> its rows by issuer key, read once
    for row in rows:
        for i in row.inputs:
            if not (i.run_id and i.item_key):
                continue
            by_issuer = records.setdefault(i.run_id, {r.get("issuer_key"): r for r in run_store.read_results(i.run_id)})
            record = by_issuer.get(i.item_key.rsplit(":", 2)[0])
            if record:
                i.document, i.page = _source(record, i.item_key)


def _source(record: dict, item_key: str) -> tuple[str | None, int | None]:
    field = next((f for f in record.get("fields", []) if results_field_key(record, f) == item_key), None)
    cited = [c for c in (field or {}).get("citations", []) if c.get("doc_id")]
    if not cited:
        return None, None
    best = next((c for c in cited if c.get("page") is not None), cited[0])
    doc = next((d for d in record.get("documents", []) if d.get("doc_id") == best["doc_id"]), {})
    return doc.get("title") or doc.get("source_filename") or best.get("source_filename") or best["doc_id"], best.get("page")
