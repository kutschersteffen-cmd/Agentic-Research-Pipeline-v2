"""Postgres-backed RunStore: a run's manifest, companies, results, errors and review rows live in
the run/review tables, and so do the run log (events), snapshots and traces. Side artifacts with no table
(restatement candidates, regrounds.jsonl, the downloaded documents, ...) stay files under `runs_dir/<run_id>/`, reached via
`run_dir`; a run's inputs (schema, step settings, start request, ...) are `run_inputs` rows."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from sqlalchemy import (
    ARRAY,
    BigInteger,
    bindparam,
    case,
    delete,
    func,
    literal,
    literal_column,
    select,
    text,
    union_all,
    update,
)
from sqlalchemy import column as sql_column
from sqlalchemy.dialects.postgresql import JSONB, aggregate_order_by, insert
from sqlalchemy.orm import Session

from arp.core.jsonl_io import append_jsonl, read_jsonl
from arp.core.safe_path import safe_id
from arp.db import observations as observations_db
from arp.db.companies import resolve_universe
from arp.db.company_merge import merged_into
from arp.db.models import (
    Company,
    DecisionKind,
    Document,
    ReviewCosign,
    ReviewDecision,
    ReviewItem,
    Run,
    RunCompany,
    RunError,
    RunHeldDocument,
    RunResult,
)
from arp.db.observations import ObservationIn
from arp.db.run_files import _jsonb_safe, done_keys_from_rows
from arp.db.session import transaction
from arp.db.table_versions import kept
from arp.db.trace_models import RunInput, RunLog, RunSnapshot, RunTrace
from arp.schemas.common import CompanyRef, JobStatus, RunManifest, now_iso
from arp.schemas.review import field_item_key, period_key

_DECISIONS = {d.value for d in DecisionKind}
# Decision-log rows that are not review-queue decisions, so carry no DecisionKind: emerging-theme
# candidate actions (arp/emerging_themes/pipeline.py), which have `action` and no `decision`.
_NON_REVIEW_ACTIONS = {"promote", "reject", "disconfirm"}


def _decision_kind(row: dict) -> DecisionKind | None:
    decision = row.get("decision")
    if decision in _DECISIONS:
        return DecisionKind(decision)
    if decision is None and row.get("action") in _NON_REVIEW_ACTIONS:
        return None
    raise ValueError(f"not a review decision: {decision!r}")


def _ts(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _row_ts(row: dict, key: str):
    """The row's own timestamp (imported history keeps when it was decided), else now()."""
    try:
        return _ts(row[key])
    except (KeyError, TypeError, ValueError):
        return func.now()


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


_CHECK_ROWS_SQL = """
SELECT jsonb_build_object(
  'issuer_key', coalesce(r.result -> 'issuer_key', '""'::jsonb), 'name', r.result -> 'name', 'company_id', r.result -> 'company_id',
  'fields', coalesce((
    SELECT jsonb_agg(jsonb_build_object(
      'field_id', f -> 'field_id', 'period_end', f -> 'period_end', 'basis', f -> 'basis',
      'checks', coalesce(jsonb_path_query_array(f -> 'checks', '$[*] ? (@.outcome == "fail")'), '[]'::jsonb),
      'provenance', jsonb_build_object(
        'field_version', f #> '{provenance,field_version}', 'extractor_model', f #> '{provenance,extractor_model}'),
      'citations', CASE WHEN jsonb_typeof(f #> '{citations,0}') = 'object'
        THEN jsonb_build_array(jsonb_build_object('doc_type', f #> '{citations,0,doc_type}')) ELSE '[]'::jsonb END
    ) ORDER BY o)
    FROM jsonb_array_elements(CASE WHEN jsonb_typeof(r.result -> 'fields') = 'array' THEN r.result -> 'fields' ELSE '[]'::jsonb END)
      WITH ORDINALITY AS t(f, o)
  ), '[]'::jsonb))
FROM run_results r WHERE r.run_id = :run_id ORDER BY r.id
"""


# (dsn, run_id) -> ((result row count, newest result id), `read_check_rows` of that run), per process, oldest first out.
# Capped by rows, not runs: the readers walk every run in a fixed order, so a cap below the number of runs would evict
# exactly the run needed next and never hit. A reduced row is about 2 kB, so 50,000 rows are about 100 MB per process.
_CHECK_ROWS_KEPT: dict[tuple[str, str], tuple[tuple[int, int | None], list[dict]]] = {}
_CHECK_ROWS_KEPT_ROWS = 50_000
# (dsn, run_id, kind) -> (row count, newest id, value): `RunStore._scanned`, per process, oldest first out.
_SCANS: dict[tuple, tuple[int, int, object]] = {}
_SCANS_KEPT = 64
_SCANS_LOCK = threading.Lock()
_CHECK_ROWS_LOCK = threading.Lock()


def clear_check_rows_kept() -> None:
    """Forgets every kept copy of result rows (`read_check_rows`, the scans): for a test that empties the tables."""
    with _CHECK_ROWS_LOCK:
        _CHECK_ROWS_KEPT.clear()
    with _SCANS_LOCK:
        _SCANS.clear()


class ReviewRows(NamedTuple):
    """One run's review rows as the single-run readers return them; `results` is empty unless asked for."""

    queue: list[dict]
    results: list[dict]
    restatements: list[dict]
    schemas: list[dict]  # the run's `schema` input: one entry, or none (asked for with `results`)


# Run types no list shows unless it asks for the type by name: the values a theme's schema reads for its companies (spec theme-lab-values).
HIDDEN_RUN_TYPES = ("theme_values",)


class RunStore:
    def __init__(self, dsn: str, runs_dir: Path) -> None:
        self.dsn = dsn
        self.runs_dir = runs_dir
        self._local = threading.local()  # run_id -> the session holding that run's lock, per thread

    def _held(self) -> dict[str, Session]:
        if not hasattr(self._local, "sessions"):
            self._local.sessions = {}
        return self._local.sessions

    @contextmanager
    def _tx(self, run_id: str) -> Iterator[Session]:
        """The run's lock-holding session when this thread holds `lock(run_id)` (another connection
        would wait on that row lock forever), else a fresh transaction."""
        held = self._held().get(run_id)
        if held is not None:
            yield held
        else:
            with transaction(self.dsn) as s:
                yield s

    @staticmethod
    def _ensure_run(s: Session, run_id: str) -> None:
        # Rows may be appended before the manifest is saved; run_type "" marks "no manifest yet".
        s.execute(insert(Run).values(run_id=run_id, run_type="", status=JobStatus.PENDING).on_conflict_do_nothing())

    @staticmethod
    def _universe_company(run_id: str, universe_id):
        return (
            select(RunCompany.company_id)
            .where(RunCompany.run_id == run_id, RunCompany.ref["company_id"].astext == str(universe_id))
            .limit(1)
            .scalar_subquery()
        )

    @contextmanager
    def lock(self, run_id: str) -> Iterator[None]:
        """Serializes a read-modify-write cycle against one run (JobManager._update, decide, ...):
        a transaction holding `SELECT ... FOR UPDATE` on the runs row, across processes too.
        Re-entrant per thread; every store call this thread makes for the run inside it uses that
        transaction, so its writes commit when the outermost lock exits. Re-entrancy and session
        reuse are per RunStore instance: writing the same run through another instance on the same
        thread while this lock is held waits on the row lock forever (deadlock)."""
        held = self._held()
        if run_id in held:
            yield
            return
        with transaction(self.dsn) as s:
            self._ensure_run(s, run_id)
            s.execute(select(Run.run_id).where(Run.run_id == run_id).with_for_update())
            held[run_id] = s
            try:
                yield
            finally:
                del held[run_id]

    def is_locked_here(self, run_id: str) -> bool:
        """This thread holds `lock(run_id)` or `bind`s the run: its writes are not yet committed."""
        return run_id in self._held()

    @contextmanager
    def bind(self, run_id: str, session: Session) -> Iterator[None]:
        """Every call this thread makes for the run uses `session` (an importer's transaction, which
        the caller commits or rolls back) until exit."""
        held = self._held()
        held[run_id] = session
        try:
            yield
        finally:
            del held[run_id]

    def run_dir(self, run_id: str) -> Path:
        d = self.runs_dir / safe_id(run_id, label="run_id")
        d.mkdir(parents=True, exist_ok=True)
        return d

    # --- rows -----------------------------------------------------------------

    def read_results(self, run_id: str) -> list[dict]:
        with self._tx(run_id) as s:
            return list(s.scalars(select(RunResult.result).where(RunResult.run_id == run_id).order_by(RunResult.id)))

    def count_matches_with(self, run_ids: list[str], without: tuple[str, ...]) -> dict[str, int]:
        """For each theme run: how many results have a match whose `evidence_status` is none of `without`. Counted in the database: the rows are large."""
        match = func.jsonb_array_elements(func.coalesce(RunResult.result["company_matches"], text("'[]'::jsonb"))).table_valued("value")
        status = func.coalesce(func.jsonb_extract_path_text(match.c.value, "evidence_status"), "")
        with transaction(self.dsn) as s:
            return dict(s.execute(select(RunResult.run_id, func.count()).where(
                RunResult.run_id.in_(run_ids), select(1).select_from(match).where(status.not_in(without)).exists()).group_by(RunResult.run_id)).all())

    def companies_read(self, run_id: str) -> frozenset[str | None]:
        """The `company_id` of the run's results, without reading them."""
        return _companies_read(self.dsn, run_id)

    def _scanned(self, s: Session, run_id: str, kind: tuple, scan, merge, empty):
        """The result of a scan over the run's rows that read them whole (the filters, the summary), kept per process.
        Result rows are only inserted (a key already stored is skipped) or deleted with the run, and ids only grow, so a
        kept result stays valid while the rows up to its newest id are the same count, and a new row costs a scan of that
        row only: `scan(s, after, upto)` reads the rows with `after < id <= upto`, `merge(kept, new)` joins the two.
        Returns `(count, value)`: how many rows the run has now, and the result over all of them."""
        key = (self.dsn, run_id, kind)
        with _SCANS_LOCK:
            kept = _SCANS.get(key)
        known = kept[1] if kept else 0
        count, newest, upto_known = s.execute(
            select(func.count(), func.coalesce(func.max(RunResult.id), 0), func.count().filter(RunResult.id <= known)).where(RunResult.run_id == run_id)
        ).one()
        if kept and (kept[0], kept[1]) == (count, newest):
            return count, kept[2]
        value = merge(kept[2], scan(s, known, newest)) if kept and upto_known == kept[0] else merge(empty(), scan(s, 0, newest))
        with _SCANS_LOCK:
            _SCANS.pop(key, None)
            while len(_SCANS) >= _SCANS_KEPT:
                del _SCANS[next(iter(_SCANS))]
            _SCANS[key] = (count, newest, value)
        return count, value

    def _summary(self, s: Session, run_id: str) -> tuple[int, list[dict]]:
        """`(companies, fields)` of `results_summary`, from `_scanned`."""
        def scan(s, after, upto):
            field = func.jsonb_array_elements(RunResult.result["fields"]).table_valued(sql_column("value", JSONB), with_ordinality="ord").render_derived(name="f").lateral()
            where = (RunResult.run_id == run_id, RunResult.id > after, RunResult.id <= upto, func.jsonb_typeof(RunResult.result["fields"]) == "array")
            position = RunResult.id * 100_000 + field.c.ord  # a field's first place: the first row that holds it, then its place in that row
            fid = field.c.value["field_id"].astext.label("field_id")
            found = (
                select(
                    fid,
                    func.array_agg(aggregate_order_by(field.c.value["field_name"].astext, position)).label("names"),
                    func.count(func.distinct(RunResult.id)).filter(func.jsonb_typeof(field.c.value["value"]) != "null").label("found"),
                    func.min(position).label("first"),
                )
                .select_from(RunResult).join(field, literal(True)).where(*where)
                .group_by("field_id").order_by("first")
            )
            return [{"field_id": r.field_id, "field_name": r.names[0], "found": r.found} for r in s.execute(found)]

        def merge(kept, new):
            out = {f["field_id"]: dict(f) for f in kept}  # first-appearance order: the kept fields, then the new ones
            for f in new:
                if f["field_id"] in out:
                    out[f["field_id"]]["found"] += f["found"]
                else:
                    out[f["field_id"]] = dict(f)
            return list(out.values())

        return self._scanned(s, run_id, ("summary",), scan, merge, list)

    def read_results_page(
        self, run_id: str, offset: int = 0, limit: int = 200, *, needs_review: bool = False, missing: bool = False,
        company_ids: list[str] | None = None,
    ) -> tuple[int, list[dict]]:
        """`(total, rows)`: the rows `offset` to `offset + limit` of `read_results`, cut in SQL, and how many rows match.
        `needs_review`: only rows flagged for review; `missing`: only rows in which a field of the run (see `results_summary`)
        holds no value or is absent; `company_ids`: only these companies' rows (an extraction row's `result_key` is its
        company, so the large result is not read). The filters are ANDed; none: every row. The first call with a row filter
        reads every row, later ones only the rows stored since."""
        where = [RunResult.run_id == run_id]
        if company_ids is not None:
            where.append(RunResult.result_key.in_(company_ids))
        with self._tx(run_id) as s:
            if needs_review or missing:
                fields = len(self._summary(s, run_id)[1]) if missing else 0

                def scan(s, after, upto):
                    held = [RunResult.run_id == run_id, RunResult.id > after, RunResult.id <= upto]
                    if needs_review:
                        held.append(RunResult.result["needs_review"].as_boolean().is_(True))
                    if missing:
                        field = func.jsonb_array_elements(RunResult.result["fields"]).table_valued(sql_column("value", JSONB))
                        found = select(func.count(func.distinct(field.c.value["field_id"].astext))).where(func.jsonb_typeof(field.c.value["value"]) != "null").scalar_subquery()
                        held += [func.jsonb_typeof(RunResult.result["fields"]) == "array", found < fields]
                    return list(s.scalars(select(RunResult.id).where(*held).order_by(RunResult.id)))

                ids = self._scanned(s, run_id, ("ids", needs_review, missing, fields), scan, lambda kept, new: kept + new, list)[1]
                where.append(RunResult.id == func.any(bindparam("ids", ids, type_=ARRAY(BigInteger))))
            total = s.scalar(select(func.count()).select_from(RunResult).where(*where)) or 0
            rows = list(s.scalars(select(RunResult.result).where(*where).order_by(RunResult.id).offset(offset).limit(limit)))
        return total, rows

    def results_summary(self, run_id: str) -> dict:
        """What the run has found, counted in SQL: `{"companies", "fields": [{"field_id", "field_name", "found"}]}`, where
        `found` is the number of companies with a value for the field, in the order the fields first appear. The first call
        reads every row, later ones only the rows stored since."""
        with self._tx(run_id) as s:
            companies, fields = self._summary(s, run_id)
        return {"companies": companies, "fields": [dict(f) for f in fields]}

    def append_result(self, run_id: str, row: dict) -> None:
        """Re-appending a `_key` already stored is a no-op. A row without `_key` (replication
        steps, calibration flags, ...) is always appended, under a key of its own."""
        with self._tx(run_id) as s:
            self._insert_result(s, run_id, _jsonb_safe(row))

    def _insert_result(self, s: Session, run_id: str, row: dict, company_id=None) -> bool:
        """False when the row's `_key` was already stored."""
        key = row.get("_key") or f"~{uuid.uuid4().hex}"
        self._ensure_run(s, run_id)
        return s.execute(
            insert(RunResult)
            .values(run_id=run_id, result_key=key, company_id=company_id or self._universe_company(run_id, key), result=row)
            .on_conflict_do_nothing(constraint="uq_run_results_key")
            .returning(RunResult.id)
        ).first() is not None

    def read_errors(self, run_id: str) -> list[dict]:
        with self._tx(run_id) as s:
            return list(s.scalars(select(RunError.error).where(RunError.run_id == run_id).order_by(RunError.id)))

    def read_check_rows(self, run_id: str) -> list[dict]:
        """The result rows reduced to what the check readers (check effectiveness, open issues, error analytics) use:
        `issuer_key`, `name`, `company_id` and per field its id, period, basis, its failed checks only (as stored),
        `provenance` (field_version, extractor_model) and the first citation's `doc_type`. Built in SQL: a full
        results row carries every passed check and citation (hundreds of kB), and these readers walk all runs.
        The list is shared: callers must not change it."""
        with self._tx(run_id) as s:
            # Result rows are only inserted (a key already stored is skipped) or deleted with the run, and ids only grow,
            # so (row count, newest id) identifies the rows: the reduced copy is kept per process while it is unchanged.
            count, newest = s.execute(select(func.count(), func.max(RunResult.id)).where(RunResult.run_id == run_id)).one()
            with _CHECK_ROWS_LOCK:
                kept = _CHECK_ROWS_KEPT.get((self.dsn, run_id))
            if kept is not None and kept[0] == (count, newest):
                return kept[1]
            rows = list(s.scalars(text(_CHECK_ROWS_SQL), {"run_id": run_id}))
        with _CHECK_ROWS_LOCK:
            _CHECK_ROWS_KEPT.pop((self.dsn, run_id), None)
            while _CHECK_ROWS_KEPT and sum(len(v[1]) for v in _CHECK_ROWS_KEPT.values()) + len(rows) > _CHECK_ROWS_KEPT_ROWS:
                del _CHECK_ROWS_KEPT[next(iter(_CHECK_ROWS_KEPT))]
            if len(rows) <= _CHECK_ROWS_KEPT_ROWS:
                _CHECK_ROWS_KEPT[(self.dsn, run_id)] = ((count, newest), rows)
        return rows

    def append_error(self, run_id: str, row: dict) -> None:
        row = _jsonb_safe(row)
        with self._tx(run_id) as s:
            self._ensure_run(s, run_id)
            company = self._universe_company(run_id, row.get("key") or row.get("company_id"))
            s.execute(insert(RunError).values(run_id=run_id, company_id=company, error=row))

    def read_review_queue(self, run_id: str) -> list[dict]:
        with self._tx(run_id) as s:
            return list(s.scalars(select(ReviewItem.payload).where(ReviewItem.run_id == run_id).order_by(ReviewItem.id)))

    def read_queued_item(self, run_id: str, item_key: str) -> dict | None:
        """The row `read_review_queue` ends with for this key, without reading the others."""
        with self._tx(run_id) as s:
            return s.scalar(select(ReviewItem.payload).where(ReviewItem.run_id == run_id, ReviewItem.item_key == item_key)
                            .order_by(ReviewItem.id.desc()).limit(1))

    def append_review_item(self, run_id: str, row: dict, *, observation_id: int | None = None) -> None:
        """Requires `item_key`; re-queueing a key replaces its row. `company_id` is the company's
        UUID, or a universe id resolved through the run's companies; NULL when neither matches.
        `observation_id` links the item to the observation it is about."""
        with self._tx(run_id) as s:
            self._insert_review_item(s, run_id, _jsonb_safe(row), observation_id)

    def _insert_review_item(
        self, s: Session, run_id: str, row: dict, observation_id: int | None = None, company_id=None
    ) -> None:
        """`company_id`, when given, is the company's UUID already known to the caller."""
        cid = row.get("company_id")
        try:
            company = company_id or select(Company.id).where(Company.id == uuid.UUID(str(cid))).scalar_subquery()
        except ValueError:
            company = self._universe_company(run_id, cid)
        self._ensure_run(s, run_id)
        observations_db.queue_item(
            s, run_id, row["item_key"], row, company_id=company,
            observation_id=observation_id or row.get("observation_id"), queued_at=_row_ts(row, "queued_at"),
        )

    def record_company_result(
        self,
        run_id: str,
        row: dict,
        *,
        observations: list[ObservationIn],
        review_items: list[tuple[str, dict]],
        company: CompanyRef | None,
        errors: list[dict] = (),
        apply_facts: bool = True,
    ) -> int:
        """One company's result in one transaction (spec §3.1): the run_results row, `errors`
        (values left out of `observations`), the observations with their citations and fact
        updates (unless `apply_facts` is False: the importer replays facts afterwards), held documents,
        then the review items, each linked to the observation its payload names (field, period and
        basis). A `_key` already stored writes nothing. A new value against an accepted fact queues one
        `conflict` item (data rule 1), on the value item's key when the value was routed to review.
        Returns how many items were queued beyond `review_items`: conflicts added, minus value items
        dropped because their value is already accepted or was kept once before."""
        row = _jsonb_safe(row)
        entity = company.entity_id if company is not None else None
        with self._tx(run_id) as s:
            if not self._insert_result(s, run_id, row, entity):
                return 0
            for e in errors:
                s.execute(insert(RunError).values(run_id=run_id, company_id=entity, error=_jsonb_safe(e)))
            conflicts: list = []
            settled: list = []
            observations_db.record(s, observations, apply_facts=apply_facts, conflicts=conflicts, settled=settled)
            if entity is not None:
                held = {d["doc_id"]: d.get("reason") for d in row.get("held_documents") or [] if d.get("doc_id")}
                known = set(s.scalars(select(Document.doc_id).where(Document.doc_id.in_(held)))) if held else set()
                for doc_id in known:
                    s.execute(insert(RunHeldDocument).values(
                        run_id=run_id, company_id=entity, doc_id=doc_id, reason=held[doc_id],
                    ).on_conflict_do_nothing())
            items: dict[str, tuple[dict, int | None]] = {key: (_jsonb_safe(p), None) for key, p in review_items}
            added = 0
            for o in settled:  # the accepted value again: no review item either, even if it was routed to review
                added -= items.pop(_conflict_target(row, o, company)[0], None) is not None
            for o, obs, fact in conflicts:
                key, base = _conflict_target(row, o, company)
                if observations_db.rejected_before(s, fact, obs.value):
                    added -= items.pop(key, None) is not None  # kept once already: not raised again (AC-51)
                    continue
                payload = {**(items[key][0] if key in items else base), "kind": "conflict", "new_value": obs.value,
                           "accepted": {"value": fact.value, "fact_id": fact.id, "status": str(fact.status),
                                        "observation_id": fact.observation_id}}
                added += key not in items
                items[key] = (payload, obs.id)
            for key, (payload, obs_id) in items.items():
                item = {"item_key": key, "queued_at": now_iso(), **payload}
                if company is not None:
                    item.setdefault("company_id", company.company_id)
                same = company is not None and item.get("company_id") == company.company_id
                self._insert_review_item(s, run_id, item, obs_id, entity if same else None)
            return added

    def _item_id(self, run_id: str, row: dict):
        return (
            select(ReviewItem.id).where(ReviewItem.run_id == run_id, ReviewItem.item_key == row.get("item_key")).scalar_subquery()
        )

    def read_decisions(self, run_id: str) -> list[dict]:
        with self._tx(run_id) as s:
            return list(s.scalars(select(ReviewDecision.row).where(ReviewDecision.run_id == run_id).order_by(ReviewDecision.id)))

    def append_decision_row(self, run_id: str, row: dict, *, apply_facts: bool = True) -> None:
        """Raises ValueError for a `decision` that is no DecisionKind; only the non-review
        actions in _NON_REVIEW_ACTIONS are stored without one. `apply_facts=False` stores the row
        without touching facts (the importer replays them afterwards)."""
        row = _jsonb_safe(row)
        decision = _decision_kind(row)
        with self._tx(run_id) as s:
            self._ensure_run(s, run_id)
            if decision is not None:
                observations_db.queue_unqueued(s, run_id, row, queued_at=_row_ts(row, "decided_at"))
            s.execute(
                insert(ReviewDecision).values(
                    run_id=run_id, review_item_id=self._item_id(run_id, row),
                    decision=decision,
                    reviewer=row.get("reviewer"), user_id=row.get("user_id"), role=row.get("role"),
                    edited_value=row.get("edited_value"), comment=row.get("comment"), row=row,
                    decided_at=_row_ts(row, "decided_at"),
                )
            )
            if decision is not None and apply_facts:
                observations_db.apply_review(s, run_id, row.get("item_key"))

    def read_review_rows(
        self, run_ids: list[str], *, results_for: frozenset[str] = frozenset(), slim: bool = False,
    ) -> dict[str, ReviewRows]:
        """`read_review_queue` (and `read_results`, `read_restatements` and the `schema` input for `results_for`)
        of many runs in two statements at most, however many runs there are. Shared between readers until a
        row changes: never change them.
        A result is cut in SQL to what review items need of it (company, name, issuer key, held documents), never the
        fields. `slim`: a queue row is cut to what decides an item's kind, state, risk and place (`item_key`, `kind`, `field_id`, `entered_by`), its company name
        (`name`, `input_name`) and, as `true`, `accepted`, `field`, `fields`, `url` where the row has them: a list needs no payloads."""
        return _kept_review_rows(self.dsn, run_ids, results_for, slim)

    def read_decision_rows(self, run_ids: list[str]) -> dict[str, tuple[list[dict], list[dict]]]:
        """`read_decisions` and `read_cosigns` of many runs, in two statements."""
        out: dict[str, tuple[list[dict], list[dict]]] = {r: ([], []) for r in run_ids}
        if not run_ids:
            return out
        with transaction(self.dsn) as s:
            for n, table in enumerate((ReviewDecision, ReviewCosign)):
                for run_id, row in s.execute(select(table.run_id, table.row).where(table.run_id.in_(run_ids)).order_by(table.id)):
                    out[run_id][n].append(row)
        return out

    def read_cosigns(self, run_id: str) -> list[dict]:
        with self._tx(run_id) as s:
            return list(s.scalars(select(ReviewCosign.row).where(ReviewCosign.run_id == run_id).order_by(ReviewCosign.id)))

    def append_cosign(self, run_id: str, row: dict, *, apply_facts: bool = True) -> None:
        row = _jsonb_safe(row)
        with self._tx(run_id) as s:
            self._ensure_run(s, run_id)
            observations_db.queue_unqueued(s, run_id, row, queued_at=_row_ts(row, "cosigned_at"))
            s.execute(
                insert(ReviewCosign).values(
                    run_id=run_id, review_item_id=self._item_id(run_id, row), reviewer=row.get("name"),
                    user_id=row.get("user_id"), role=row.get("role"), row=row,
                    decided_at=_row_ts(row, "cosigned_at"),
                )
            )
            if apply_facts:
                observations_db.apply_review(s, run_id, row.get("item_key"))

    # --- run log, snapshots, traces (spec postgres-job-engine, slice 4) -------------

    def append_log(self, run_id: str, stream: str, row: dict) -> None:
        with self._tx(run_id) as s:
            self._ensure_run(s, run_id)
            s.add(RunLog(run_id=run_id, stream=stream, body=_jsonb_safe(row)))

    def read_log(self, run_id: str, stream: str, after: int = 0) -> tuple[list[dict], int]:
        """The rows of a stream after the first `after`, in append order, and how many rows the stream has now."""
        rows = select(RunLog.body).where(RunLog.run_id == run_id, RunLog.stream == stream)
        with self._tx(run_id) as s:
            count = s.scalar(select(func.count()).select_from(rows.subquery()))
            # Offsets count rows in id order; concurrent appends can commit out of id order, so a poll may rarely
            # show one line twice and miss another until the next poll.
            return list(s.scalars(rows.order_by(RunLog.id).offset(max(after, 0)))), count

    def read_restatements(self, run_id: str) -> list[dict]:
        return self.read_log(run_id, "restatements")[0]

    def append_restatement(self, run_id: str, row: dict) -> None:
        self.append_log(run_id, "restatements", row)

    def read_events(self, run_id: str) -> list[dict]:
        return self.read_log(run_id, "events")[0]

    def append_event(self, run_id: str, row: dict) -> None:
        self.append_log(run_id, "events", row)

    # --- run inputs (spec run-inputs-in-postgres, slice 1) ---------------------------

    def put_input(self, run_id: str, name: str, body: dict | list) -> None:
        """Stores a run input under one of the `RUN_INPUT_NAMES`; storing a name again replaces it."""
        values = {"run_id": run_id, "name": name, "body": _jsonb_safe(body)}
        with self._tx(run_id) as s:
            self._ensure_run(s, run_id)
            s.execute(insert(RunInput).values(**values).on_conflict_do_update(
                index_elements=[RunInput.run_id, RunInput.name], set_={"body": values["body"], "saved_at": func.now()}))

    def get_input(self, run_id: str, name: str) -> dict | list | None:
        """The stored body (an object, or a list for `routing` and `field_requests`), None when the run has none."""
        with self._tx(run_id) as s:
            return s.scalar(select(RunInput.body).where(RunInput.run_id == run_id, RunInput.name == name))

    def list_runs_with_input(self, name: str) -> list[tuple[RunManifest, dict | list | None]]:
        """`list_runs()`, each run with its input `name` (None when it stored none), in one statement."""
        query = (select(Run, RunInput.body).outerjoin(RunInput, (RunInput.run_id == Run.run_id) & (RunInput.name == name))
                 .where(Run.run_type != "", Run.run_type.not_in(HIDDEN_RUN_TYPES)).order_by(Run.created_at.desc()))
        with transaction(self.dsn) as s:
            return [(self._manifest(run), body) for run, body in s.execute(query)]

    def append_screening(self, run_id: str, row: dict) -> None:
        self.append_log(run_id, "screening", row)

    def screenings(self, run_id: str) -> dict[str, dict]:
        """Company id -> its newest screening row (the last row of a company wins)."""
        return {row["company_id"]: row for row in self.read_log(run_id, "screening")[0]}

    def read_snapshot(self, run_id: str, snapshot_id: str) -> dict | None:
        safe_id(snapshot_id, label="snapshot_id")  # raises ValueError: the review API answers 400
        with self._tx(run_id) as s:
            return s.scalar(select(RunSnapshot.data).where(RunSnapshot.run_id == run_id, RunSnapshot.snapshot_id == snapshot_id))

    def save_snapshot(self, run_id: str, snapshot_id: str, data: dict) -> None:
        safe_id(snapshot_id, label="snapshot_id")
        values = {"run_id": run_id, "snapshot_id": snapshot_id, "data": _jsonb_safe(data)}
        with self._tx(run_id) as s:
            self._ensure_run(s, run_id)
            s.execute(insert(RunSnapshot).values(**values).on_conflict_do_update(
                index_elements=[RunSnapshot.run_id, RunSnapshot.snapshot_id], set_={"data": values["data"], "saved_at": func.now()}))

    def snapshots_named(self, snapshot_id: str) -> list[dict]:
        """Every run's snapshot with this id, in run-id order (runs without a manifest included)."""
        with transaction(self.dsn) as s:
            rows = s.execute(select(RunSnapshot.run_id, RunSnapshot.data).where(RunSnapshot.snapshot_id == snapshot_id)).all()
        return [data for _, data in sorted(rows, key=lambda r: r[0])]

    def save_trace(self, run_id: str, company_key: str, trace: dict) -> None:
        values = {"run_id": run_id, "company_key": company_key, "trace": _jsonb_safe(trace)}
        with self._tx(run_id) as s:
            self._ensure_run(s, run_id)
            s.execute(insert(RunTrace).values(**values).on_conflict_do_update(
                index_elements=[RunTrace.run_id, RunTrace.company_key], set_={"trace": values["trace"], "saved_at": func.now()}))

    def read_trace(self, run_id: str, company_key: str) -> dict | None:
        with self._tx(run_id) as s:
            return s.scalar(select(RunTrace.trace).where(RunTrace.run_id == run_id, RunTrace.company_key == company_key))

    def read_traces(self, run_id: str) -> list[dict]:
        """All of a run's company traces, in company-key order."""
        with self._tx(run_id) as s:
            rows = s.execute(select(RunTrace.company_key, RunTrace.trace).where(RunTrace.run_id == run_id)).all()
        return [trace for _, trace in sorted(rows, key=lambda r: r[0])]

    def progress_counts(self, run_id: str) -> tuple[int, int, int]:
        """(completed, failed, review) of a run from its rows (spec job-engine-completion, decision 9): the items with a
        result row, the items with an error row that is no review stop and no result row, and the queued review
        items. Counting rows, not events, a re-run of a lost job or a crash between a row and its counter changes nothing."""
        key = RunError.error["key"].astext
        with self._tx(run_id) as s:
            done = select(RunResult.result_key).where(RunResult.run_id == run_id)
            completed = s.scalar(select(func.count(func.distinct(RunResult.result_key))).where(RunResult.run_id == run_id)) or 0
            failed = s.scalar(select(func.count(func.distinct(key))).where(
                RunError.run_id == run_id, key.is_not(None), func.coalesce(RunError.error["review"].astext, "false") != "true",
                key.not_in(done))) or 0
            review = s.scalar(select(func.count(func.distinct(ReviewItem.item_key))).where(ReviewItem.run_id == run_id)) or 0
        return completed, failed, review

    def done_keys(self, run_id: str, *, include_errors: bool = False) -> set[str]:
        return done_keys_from_rows(self.read_results(run_id), self.read_errors(run_id) if include_errors else ())

    # --- companies ------------------------------------------------------------

    def save_companies(self, run_id: str, companies: list[CompanyRef]) -> list[CompanyRef]:
        """Replaces the run's companies, resolving each ref without `entity_id` through the
        registry. An identity conflict is recorded as a run error and the ref left out.
        Returns the saved refs, each with `entity_id`."""
        saved: list[CompanyRef] = []
        with self._tx(run_id) as s:
            self._ensure_run(s, run_id)
            s.execute(update(Run).where(Run.run_id == run_id).values(companies_saved_at=func.now()))
            s.execute(delete(RunCompany).where(RunCompany.run_id == run_id))
            for c in companies:
                c = CompanyRef.model_validate(_jsonb_safe(c.model_dump(mode="json")))  # NUL-free before the registry sees it
                if c.entity_id is not None:  # an id merged away since the universe was exported names its survivor
                    c = c.model_copy(update={"entity_id": merged_into(s, c.entity_id) or c.entity_id})
                else:
                    resolved, conflicts = resolve_universe([c], s)
                    for conflict in conflicts:
                        s.execute(insert(RunError).values(run_id=run_id, error=conflict))
                    if not resolved:
                        continue
                    c = resolved[0]
                ref = c.model_dump(mode="json")
                # ponytail: two refs resolving to one company keep the first; key run_companies by ordinal if that matters
                inserted = s.execute(
                    insert(RunCompany)
                    .values(run_id=run_id, company_id=c.entity_id, ordinal=len(saved), ref=ref)
                    .on_conflict_do_nothing()
                    .returning(RunCompany.company_id)
                ).first()
                if inserted is not None:
                    saved.append(c)
        return saved

    def load_companies(self, run_id: str) -> list[CompanyRef] | None:
        """The companies a run was created over ([] when every one was an identity conflict), or
        None for a run that never saved any (older runs) and so cannot be resumed."""
        if not self.has_companies(run_id):
            return None
        with self._tx(run_id) as s:
            refs = s.scalars(select(RunCompany.ref).where(RunCompany.run_id == run_id).order_by(RunCompany.ordinal)).all()
        return [CompanyRef.model_validate(r) for r in refs]

    def has_companies(self, run_id: str) -> bool:
        with self._tx(run_id) as s:
            return s.scalar(select(Run.companies_saved_at).where(Run.run_id == run_id)) is not None

    # --- manifests ------------------------------------------------------------

    def save_manifest(self, manifest: RunManifest) -> None:
        manifest.updated_at = now_iso()
        values = manifest.model_dump(mode="json", exclude={"models"})  # `models` is read from params
        values.update(
            created_at=_ts(manifest.created_at),
            updated_at=_ts(manifest.updated_at),
            status=manifest.status,
            estimated_cost_usd=Decimal(repr(manifest.estimated_cost_usd)),  # repr: the float round-trips exactly
            batch_saved_usd=Decimal(repr(manifest.batch_saved_usd)),
        )
        stmt = insert(Run).values(**values)
        with self._tx(manifest.run_id) as s:
            s.execute(stmt.on_conflict_do_update(index_elements=[Run.run_id], set_={k: stmt.excluded[k] for k in values if k != "run_id"}))

    @staticmethod
    def _manifest(run: Run) -> RunManifest:
        return RunManifest(
            run_id=run.run_id, run_type=run.run_type, created_at=_iso(run.created_at), updated_at=_iso(run.updated_at),
            status=run.status.value, params=run.params or {}, company_count=run.company_count,
            completed_count=run.completed_count, failed_count=run.failed_count, review_count=run.review_count,
            input_tokens=run.input_tokens, output_tokens=run.output_tokens,
            cache_read_tokens=run.cache_read_tokens, cache_creation_tokens=run.cache_creation_tokens,
            estimated_cost_usd=float(run.estimated_cost_usd or 0), batch_saved_usd=float(run.batch_saved_usd or 0),
            batch_wait=run.batch_wait, model=run.model, verifier_model=run.verifier_model,
            error=run.error, cancel_requested=run.cancel_requested,
        )

    def load_manifest(self, run_id: str) -> RunManifest | None:
        with self._tx(run_id) as s:
            run = s.get(Run, run_id, populate_existing=True)
            return self._manifest(run) if run is not None and run.run_type else None

    def list_runs(self, run_type: str | None = None) -> list[RunManifest]:
        """Newest first by created_at."""
        query = select(Run).where(Run.run_type != "").order_by(Run.created_at.desc())
        query = query.where(Run.run_type == run_type) if run_type else query.where(Run.run_type.not_in(HIDDEN_RUN_TYPES))
        with transaction(self.dsn) as s:
            return [self._manifest(r) for r in s.scalars(query)]

    def list_runs_of(self, *run_types: str) -> list[RunManifest]:
        """The runs of these types in one statement, newest first."""
        query = select(Run).where(Run.run_type.in_(run_types)).order_by(Run.created_at.desc())
        with transaction(self.dsn) as s:
            return [self._manifest(r) for r in s.scalars(query)]

    def content_stamps(self, run_ids: list[str], tables: tuple = (RunResult, ReviewItem, ReviewDecision, ReviewCosign)) -> dict[str, tuple]:
        """A fingerprint per run that changes whenever a row is added to one of `tables` (results, review items, decisions, co-signs): a
        readers' cache key. It is read from the database, so it also shows what another process added.
        Rows are never deleted. Re-queueing an item replaces its payload without a new row, so a reader that needs the
        payload itself (not the item keys) must not rely on this."""
        stamps: dict[str, list] = {r: [] for r in run_ids}
        if not run_ids:
            return {}
        with transaction(self.dsn) as s:
            for table in tables:
                q = select(table.run_id, func.count(), func.max(table.id)).where(table.run_id.in_(run_ids)).group_by(table.run_id)
                for run_id, n, newest in s.execute(q):
                    stamps[run_id].append((table.__tablename__, n, newest))
        return {r: tuple(v) for r, v in stamps.items()}

    def decision_stamps(self, run_ids: list[str]) -> dict[str, tuple]:
        """`content_stamps` of the decisions and co-signs alone. Both are insert-only: reopening an item adds a row too."""
        return self.content_stamps(run_ids, (ReviewDecision, ReviewCosign))

    def find_launch_key(self, launch_key: str) -> str | None:
        """The run whose manifest `params["launch_key"]` is `launch_key` (a plan step's run), else None."""
        query = select(Run.run_id).where(Run.params["launch_key"].astext == launch_key).order_by(Run.created_at)
        with transaction(self.dsn) as s:
            return s.scalars(query).first()

    def runs_decided_by(self, user_id: str) -> list[str]:
        """The runs a person decided review items of, the one with their latest decision first."""
        query = (select(ReviewDecision.run_id).where(ReviewDecision.row["user_id"].astext == user_id, ReviewDecision.review_item_id.is_not(None))
                 .group_by(ReviewDecision.run_id).order_by(func.max(ReviewDecision.id).desc()))
        with transaction(self.dsn) as s:
            return list(s.scalars(query))

    def extraction_runs(self) -> list[RunManifest]:
        """Non-trial extraction runs, newest first."""
        return [m for m in self.list_runs("extraction") if not m.params.get("trial")]

    read_jsonl = staticmethod(read_jsonl)
    append_jsonl = staticmethod(append_jsonl)


@kept
def _companies_read(dsn: str, run_id: str) -> frozenset[str | None]:
    with transaction(dsn) as s:
        return frozenset(s.scalars(select(RunResult.result["company_id"].astext).where(RunResult.run_id == run_id).distinct()))


@kept
def _kept_review_rows(dsn: str, run_ids: list[str], results_for: frozenset[str], slim: bool) -> dict[str, ReviewRows]:
    """`RunStore.read_review_rows`."""
    out = {r: ReviewRows([], [], [], []) for r in run_ids}
    if not run_ids:
        return out
    payload = ReviewItem.payload
    if slim:
        flags = [(k, case((payload.has_key(k), literal_column("'true'::jsonb")))) for k in ("accepted", "field", "fields", "url")]
        payload = func.jsonb_strip_nulls(func.jsonb_build_object(
            "item_key", payload["item_key"], "kind", payload["kind"], "field_id", payload["field_id"], "entered_by", payload["entered_by"],
            "name", payload["name"], "input_name", payload["input_name"], *[x for f in flags for x in f],
        ))
    with transaction(dsn) as s:
        for run_id, value in s.execute(select(ReviewItem.run_id, payload).where(ReviewItem.run_id.in_(run_ids)).order_by(ReviewItem.id)):
            out[run_id].queue.append(value)
        if results_for:  # one statement for both, so the review list stays at a fixed number of statements
            row = RunResult.result
            cut = func.jsonb_strip_nulls(func.jsonb_build_object(
                "company_id", row["company_id"], "name", row["name"], "issuer_key", row["issuer_key"], "held_documents", row["held_documents"],
            ))
            results = select(RunResult.run_id, literal("results").label("kind"), cut, RunResult.id)
            restatements = select(RunLog.run_id, literal("restatements"), RunLog.body, RunLog.id).where(RunLog.stream == "restatements")
            schemas = select(RunInput.run_id, literal("schemas"), RunInput.body, literal(0)).where(RunInput.name == "schema")
            both = union_all(results.where(RunResult.run_id.in_(results_for)),
                             restatements.where(RunLog.run_id.in_(results_for)),
                             schemas.where(RunInput.run_id.in_(results_for))).subquery()
            for run_id, kind, value, _ in s.execute(select(both).order_by(both.c.kind, both.c.id)):
                getattr(out[run_id], kind).append(value)
    return out


def _conflict_target(row: dict, o: ObservationIn, company: CompanyRef | None) -> tuple[str, dict]:
    """The review key and base payload of a conflict on `o`'s field: an extraction field's own item key
    (so a value routed to review and its conflict are one item), else one keyed by company, field and period."""
    period = o.period_end.isoformat() if o.period_end else None
    base = {"company_id": row.get("company_id") or (company.company_id if company else None), "name": row.get("name"),
            "field_id": o.field_id, "period_end": period, "basis": o.basis}
    issuer = row.get("issuer_key")
    for f in row.get("fields") or []:
        if (isinstance(f, dict) and issuer and f.get("field_id") == o.field_id and f.get("period_end") == period
                and (f.get("basis") or "") == o.basis):
            return field_item_key(issuer, o.field_id, period_key(f)), {**base, "issuer_key": issuer, "field": f}
    return f"conflict:{o.company_id}:{o.field_id}:{period or 'unspecified'}:{o.basis}", base
