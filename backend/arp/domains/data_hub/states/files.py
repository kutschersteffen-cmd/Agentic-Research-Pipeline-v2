"""A file checked before it counts (spec `data-hub`, decision 10): its rows, or every problem in it with a way to fix it.
Nothing is stored here. `loads.py` puts the checked loads into the new state."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date
from typing import get_args

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.core.months import month_end
from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.db.postgres_models import PortfolioModel
from arp.domains.data_hub.states import esg_files, master_files, views
from arp.domains.data_hub.states.columns import REMEMBERED, Sheet, headers_key, recognise, template_of
from arp.domains.data_hub.states.held import KIND_OF_FEED, Snapshot, finder_for, securities_in, snapshot_of, snapshots_in_use
from arp.domains.data_hub.states.isin_fixes import isin_fixes
from arp.domains.data_hub.states.store import Invalid, Load, day, documents, new_id
from arp.holdings.file_source import file_ref, mapped_row, read_sheet
from arp.holdings.intake import RESERVED_IDS
from arp.holdings.validate import CASH_PREFIX, RowError, iso_date, validate
from arp.schemas.common import now_iso
from arp.schemas.portfolio import AssetClass
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

MOST_CHANGES = 20
_ADDED_UP = ("weight", "quantity", "market_value", "value_eur", "shares")
_CHOOSE = {"holdings": "Choose a portfolio.", "index": "Choose an index."}


@dataclass
class Upload:
    data: bytes
    file_name: str
    feed: views.FileFeed
    source_id: str | None = None
    as_of: str | None = None
    columns: dict[str, str | None] | None = None  # a person's choice: field by header


@dataclass
class Checked:
    columns: list[views.SheetColumn]
    needs_columns: bool = False
    errors: list[views.LoadError] = field(default_factory=list)
    loads: list[Load] = field(default_factory=list)
    master: views.MasterCheck | None = None


def check_upload(session: Session, upload: Upload, state_loads: list[Load], today: date) -> Checked:
    """`state_loads`: what the new state holds already; its Security Master file and slots count."""
    _refuse_bad_date(upload)
    try:
        template = template_of(upload.feed, upload.source_id or "default")
        rows = read_sheet(upload.data, upload.file_name, template)
    except ValueError as exc:  # unreadable bytes, another file type, an unknown ESG provider
        raise Invalid(f"The file cannot be read: {exc}") from None
    if not rows:
        raise Invalid("The file has no rows.")
    key = headers_key(upload.feed, list(rows[0][1]))
    remembered = documents(session, REMEMBERED).get(key) or {}
    sheet = recognise(upload.feed, rows, template, remembered, upload.columns or {})
    if sheet.missing and upload.columns is None:
        return Checked(sheet.columns, needs_columns=True)
    if sheet.missing:
        return Checked(sheet.columns, errors=[_as_load_error(RowError(None, f, "missing required column"), {}) for f in sheet.missing])
    checked = _CHECKS[upload.feed](session, upload, sheet, state_loads, today)
    checked.columns = sheet.columns
    for load in checked.loads:
        load.file_ref = file_ref(upload.data)
    return checked


def _refuse_bad_date(upload: Upload) -> None:
    if upload.feed in KIND_OF_FEED and not iso_date(upload.as_of):
        raise Invalid("Choose a date (YYYY-MM-DD).")
    if upload.feed == "esg" and not (iso_date(upload.as_of) or iso_date(f"{upload.as_of}-01")):
        raise Invalid("Choose a month (YYYY-MM).")


# --- holdings and index weights ---


def _check_positions(session: Session, upload: Upload, sheet: Sheet, state_loads: list[Load], today: date) -> Checked:
    raw = [mapped_row(n, rec, sheet.mapping) for n, rec in sheet.rows]
    waiting = {load.source_id: load.name for load in state_loads if load.feed == upload.feed}
    names = {**waiting, **_holder_names(session, upload.feed)}
    parts, errors = _split(raw, upload, names)
    loads = []
    for holder_id, rows in parts.items():
        kind = KIND_OF_FEED[upload.feed]
        checked = validate(rows, kind=kind, as_of=upload.as_of or "", decimal=sheet.mapping.decimal, weight_unit=sheet.mapping.weight_unit, today=today, cash_rows=True)
        name = names.get(holder_id, holder_id)
        errors += [replace(e, message=f"{name}: {e.message}") if e.row is None and len(parts) > 1 else e for e in checked.errors]
        loads.append(_positions_load(upload, holder_id, name, [_position(r, row) for r, row in zip(rows, checked.rows, strict=False)]))
    if errors:
        return Checked([], errors=_explained(session, errors, raw, state_loads))
    _compare_parts(session, loads, state_loads)
    return Checked([], loads=loads)


def _holder_names(session: Session, feed: views.FileFeed) -> dict[str, str]:
    if feed == "holdings":
        return {portfolio_id: name for portfolio_id, name in session.execute(select(PortfolioModel.portfolio_id, PortfolioModel.name))}
    holders = PostgresPortfolioStore(session.connection()).list_holders()  # type: ignore[arg-type]  # a connection works as the DSN
    return {h.holder_id: h.name or h.holder_id for h in holders if h.kind == "index"}


def _split(raw: list[dict], upload: Upload, names: dict[str, str]) -> tuple[dict[str, list[dict]], list[RowError]]:
    """The rows by portfolio or index: the file's own column says which, else the one chosen."""
    column = "portfolio" if upload.feed == "holdings" else "index"
    ids = {name.casefold(): holder_id for holder_id, name in names.items()}
    if not any(column in row for row in raw):
        if not upload.source_id:
            raise Invalid(_CHOOSE[upload.feed])
        return {_chosen_id(upload.source_id, names, ids): raw}, []
    parts, errors = defaultdict(list), []
    for row in raw:
        given = str(row.get(column) or "").strip()
        try:
            parts[given if given in names else ids.get(given.casefold()) or _usable_id(given)].append(row)
        except Invalid:
            errors.append(RowError(row["_row"], column, f"unknown {column}" if given else "required"))
    return parts, errors


def _chosen_id(chosen: str, names: dict[str, str], ids: dict[str, str]) -> str:
    """The id of the portfolio or index a person chose, or of a new one: made from its name, which goes into `names`."""
    if chosen in names or chosen.casefold() in ids:
        return chosen if chosen in names else ids[chosen.casefold()]
    holder_id = re.sub(r"[^A-Za-z0-9._-]+", "_", chosen).strip("._-")[:128]
    if not holder_id:
        raise Invalid("The name needs at least one letter from A to Z or a digit.")
    _usable_id(holder_id)
    if holder_id in names:
        raise Invalid(f"'{chosen}' is too close to '{names[holder_id]}', which ARP has already. Choose another name.")
    names[holder_id] = chosen
    return holder_id


def _usable_id(holder_id: str) -> str:
    """A portfolio ARP does not know yet gets the id the file gives it."""
    try:
        safe_id(holder_id)
    except UnsafeIdentifierError as exc:
        raise Invalid(str(exc)) from None
    if holder_id in RESERVED_IDS:
        raise Invalid(f"'{holder_id}' is an address of the Portfolios page; use another id.")
    return holder_id


def _position(raw: dict, row: dict) -> dict:
    """A checked row as a load keeps it: with its security, its class and its value in euro."""
    fx = row.get("fx_rate_to_eur") or (1.0 if row.get("currency") == "EUR" else None)
    value = row.get("market_value")
    asset_class = str(raw.get("asset_class") or "").strip().lower().replace(" ", "_")
    cash = row["isin"].startswith(CASH_PREFIX)
    return {
        **row, "security_id": row["isin"], "value_eur": value * fx if value is not None and fx is not None else None,
        "asset_class": "cash" if cash else asset_class if asset_class in get_args(AssetClass) else None,
        "name": f"Cash {row['isin'].removeprefix(CASH_PREFIX)}" if cash else row["name"],
    }  # fmt: skip


def _positions_load(upload: Upload, holder_id: str, name: str, rows: list[dict]) -> Load:
    positions: dict[str, dict] = {}
    for row in rows:
        if (first := positions.setdefault(row["security_id"], row)) is not row:  # only cash repeats
            for column in _ADDED_UP:
                if row.get(column) is not None:
                    first[column] = (first.get(column) or 0) + row[column]
    return draft(upload, holder_id, name, f"{upload.feed}:{holder_id}:{upload.as_of}", list(positions.values()), upload.as_of)


def _compare_parts(session: Session, loads: list[Load], state_loads: list[Load]) -> None:
    """Fills each load's part: what it adds up to, what has no company, and how it differs from the snapshot in use."""
    in_use = {(s.kind, s.holder_id): s for s in snapshots_in_use(session)}
    snapshots = [snapshot_of(load) for load in loads]
    finder = finder_for(session, snapshots, state_loads)
    for load, snapshot in zip(loads, snapshots, strict=True):
        before = in_use.get((snapshot.kind, snapshot.holder_id))
        has_value, weights = snapshot.kind == "portfolio", [line.weight_pct for line in snapshot.lines if line.weight_pct is not None]
        load.part = views.LoadPart(
            source_id=load.source_id, name=load.name, rows=load.row_count, value_eur=snapshot.value_eur if has_value else None,
            value_before=before.value_eur if before and has_value else None, sum_pct=round(sum(weights), 4) if weights else None,
            unmatched=sum(s.unmatched for s in securities_in([snapshot], finder)), same_slot=same_slot(load, state_loads), changes=_weight_changes(before, snapshot))


def _weight_changes(before: Snapshot | None, now: Snapshot) -> list[views.WeightChange]:
    if before is None:
        return []
    old, new = before.weights_by_key(), now.weights_by_key()
    names = {line.key: line.name for line in [*now.lines, *before.lines]}
    names |= {line.key: line.name for line in now.lines if line.name != line.security_id}  # a file without names shows those in use
    changed = sorted((s for s in names if abs(new.get(s, 0) - old.get(s, 0)) > 0.005), key=lambda s: -abs(new.get(s, 0) - old.get(s, 0)))
    return [views.WeightChange(name=names[s], before_pct=old.get(s), now_pct=new.get(s)) for s in changed[:MOST_CHANGES]]


# --- Security Master and ESG values ---


def _check_master(session: Session, upload: Upload, sheet: Sheet, state_loads: list[Load], today: date) -> Checked:
    raw = [mapped_row(n, rec, sheet.mapping) for n, rec in sheet.rows]
    issuers, errors = master_files.issuers_of(raw)
    if errors:
        return Checked([], errors=_explained(session, errors, raw, state_loads))
    load = draft(upload, "file", "Security Master", "security_master", issuers, None)
    load.part = _plain_part(load, state_loads)
    return Checked([], loads=[load], master=master_files.compare(session, issuers, snapshots_in_use(session), today))


def _check_esg(session: Session, upload: Upload, sheet: Sheet, state_loads: list[Load], today: date) -> Checked:
    month, provider = (upload.as_of or "")[:7], upload.source_id or "default"
    raw = [mapped_row(n, rec, sheet.mapping) for n, rec in sheet.rows]
    issuers = {row["issuer_id"]: row["name"] for load in state_loads if load.feed == "security_master" for row in load.rows}
    rows, errors = esg_files.check(session, raw, month, sheet.mapping.decimal, set(issuers))
    if month > today.isoformat()[:7]:
        errors.append(RowError(None, None, "as-of date is in the future"))
    if errors:
        return Checked([], errors=_explained(session, errors, raw, state_loads))
    load = draft(upload, provider, "ESG data" if provider == "default" else f"ESG data ({provider})", f"esg:{provider}:{month}", rows, month_end(month))
    load.part, load.jumps = _plain_part(load, state_loads), esg_files.jumps(session, rows, issuers)
    return Checked([], loads=[load])


def _plain_part(load: Load, state_loads: list[Load]) -> views.LoadPart:
    return views.LoadPart(source_id=load.source_id, name=load.name, rows=load.row_count, value_eur=None, value_before=None, sum_pct=None,
                          unmatched=0, same_slot=same_slot(load, state_loads), changes=[])  # fmt: skip


_CHECKS = {"holdings": _check_positions, "index": _check_positions, "security_master": _check_master, "esg": _check_esg}


# --- shared ---


def draft(upload: Upload, source_id: str, name: str, slot: str, rows: list[dict], as_of: str | None) -> Load:
    return Load(load_id=new_id(), state_id=None, feed=upload.feed, source_id=source_id, name=name, as_of=as_of, slot=slot,
                file_name=upload.file_name or None, row_count=len(rows), loaded_by=None, loaded_at=now_iso(), rows=rows)  # fmt: skip


def same_slot(load: Load, state_loads: list[Load]) -> views.SameSlot | None:
    there = next((other for other in state_loads if other.slot == load.slot), None)
    return views.SameSlot(by=there.loaded_by, at=there.loaded_at, rows=there.row_count) if there else None


def slot_taken(load: Load) -> str:
    if load.feed == "security_master":
        return "The new state already has a Security Master file."
    what = {"holdings": "holdings", "index": "index weights", "esg": "ESG values"}.get(load.feed, "data")
    return f"{load.name} already has {what} for {day(load.as_of or '')}."


def _explained(session: Session, errors: list[RowError], raw: list[dict], state_loads: list[Load]) -> list[views.LoadError]:
    """The errors with the value each one is about and, where ARP knows one, a way to fix it."""
    rows = {row["_row"]: row for row in raw}
    wrong = {str(rows[e.row].get("isin")).strip().upper() for e in errors if e.column == "isin" and "check digit" in e.message}
    fixes = isin_fixes(session, wrong, state_loads) if wrong else {}
    unique = dict.fromkeys(errors)
    return [_as_load_error(e, rows.get(e.row, {}), fixes) for e in unique]


def _as_load_error(error: RowError, row: dict, fixes: dict[str, str] | None = None) -> views.LoadError:
    value = row.get(error.column) if error.column else None
    given = None if value in (None, "") else str(value)
    fix = "Add the two quantities or delete one row." if error.message == "duplicate position" else (fixes or {}).get((given or "").strip().upper())
    return views.LoadError(row=error.row, column=error.column, value=given, message=error.message, fix=fix)
