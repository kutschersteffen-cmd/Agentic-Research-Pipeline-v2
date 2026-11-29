"""`TransitionSource`: the transition-plan summary metrics (`tp_*`) of the newest finished assessment run per
company, read the way Ask reads them (spec agent-semantic-layer-ontology, Phase 1.3). Aligned and total CapEx are
stored facts (`tp_aligned_capex_eur`, `tp_total_capex_eur`) and come through the Data Hub `FactSource`."""

from __future__ import annotations

from datetime import datetime

from arp.ask import _FINISHED, _row_from_legacy_record, _row_from_preset_record, is_transition_plan_preset_run
from arp.db.session import transaction
from arp.domains.data_hub.public import legacy_keys
from arp.platform.semantic.ports import StoredFact

# tp metric id -> the column of the run's scored row (ask.py `_FIGURES`)
TP_COLUMNS = {
    "tp_indicators_disclosed": "Indicators_Disclosed_Count", "tp_walk_count": "Walk_Disclosed_Count",
    "tp_talk_count": "Talk_Disclosed_Count", "tp_walk_share_pct": "Walk_Share_pct",
    "tp_confidence_pct": "Assessment_Confidence_pct",
}


class RunTransitionSource:
    def __init__(self, dsn: str | None = None, run_store=None) -> None:
        self.dsn = dsn
        self._run_store = run_store

    @property
    def run_store(self):
        if self._run_store is None:
            from arp.storage.factories import get_run_store

            return get_run_store()
        return self._run_store

    def plan_metrics(self, company_uuids: list[str], metric_ids: list[str]) -> list[StoredFact]:
        with transaction(self.dsn) as s:
            keys = legacy_keys(s, company_uuids)
        by_key = {k.upper(): cid for cid, ks in keys.items() for k in ks | {cid}}
        store = self.run_store
        runs = sorted(
            (r for r in store.list_runs() if (r.run_type == "transition_plan" or is_transition_plan_preset_run(r))
             and r.status in _FINISHED and not r.params.get("trial")),
            key=lambda r: (r.created_at, r.run_id), reverse=True,
        )
        found: dict[str, tuple[dict, object]] = {}
        for run in runs:
            if len(found) == len(company_uuids):
                break
            build = _row_from_preset_record if is_transition_plan_preset_run(run) else _row_from_legacy_record
            for record in store.read_results(run.run_id):
                row = build(record)
                cid = by_key.get(row["Company_Id"].upper())
                if cid and cid not in found:
                    found[cid] = (row, run)
        out = []
        for cid, (row, run) in sorted(found.items()):
            for mid in metric_ids:
                raw = row.get(TP_COLUMNS[mid])
                if raw in (None, ""):
                    continue
                out.append(StoredFact(
                    company_uuid=cid, field_id=mid, period_end=None, basis="", tier="auto_accepted", value=float(raw),
                    valid_from=datetime.fromisoformat(run.created_at), source=f"run:{run.run_id}",
                ))
        return out
