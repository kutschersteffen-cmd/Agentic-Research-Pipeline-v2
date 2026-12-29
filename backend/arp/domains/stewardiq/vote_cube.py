"""The fact file of the Voting Analytics screen and the repeat cases (spec voting-dashboards, amendment A4 and slice G).

The browser computes every chart and filter from the fact file. It holds all votes once, folded to meetings and kinds of
items: a kind is everything a chart can count by, and a meeting lists how many items of each kind it had.

Making both takes about 12 s for 170,000 items. So they are also stored in Postgres: a load of votes makes them at its end, and
a restarted server only reads them."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import Row, select
from sqlalchemy.orm import Session

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import VoteMeetingFundModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_funds, vote_index, vote_labels, vote_stats
from arp.domains.stewardiq.vds_load import SOURCE as HOUSE_SOURCE
from arp.domains.stewardiq.vote_labels import Labels
from arp.stewardship import voting_kinds

# The code that makes the file: what an older version stored is made again.
_CODE = hashlib.sha256(
    b"".join(path.read_bytes() for path in [*sorted(Path(__file__).parent.glob("v*.py")), Path(voting_kinds.__file__)])
).hexdigest()[:32]

_issue = lru_cache(maxsize=100_000)(vote_labels.issue)


class _Positions:
    """Gives each new key the next position in a list."""

    def __init__(self) -> None:
        self.of: dict[Hashable, int] = {}

    def __getitem__(self, key: Hashable) -> int:
        return self.of.setdefault(key, len(self.of))


def _company_key(row: Row) -> str:
    return row.isin or row.company


def _companies(rows: Sequence[Row]) -> list[dict[str, Any]]:
    """One entry per ISIN (or name without one), named as at its newest own meeting; `rows` are newest first."""
    found: dict[str, list[Row]] = defaultdict(list)
    for row in rows:
        found[_company_key(row)].append(row)
    out = []
    for own_or_all in found.values():
        newest = next((r for r in own_or_all if r.source == HOUSE_SOURCE), own_or_all[0])
        names = list(dict.fromkeys([newest.company, *(r.company for r in own_or_all)]))
        out.append({"name": newest.company, "names": names, "isin": newest.isin, "sector": newest.sector})
    return out


def _kind(row: Row, labels: Labels) -> tuple:
    return (
        tuple(row.categories), row.vote, row.proponent, labels.pillar, labels.topic, labels.area,
        tuple(g.id for g in labels.guidelines), row.against, row.reason,
    )  # fmt: skip


KIND_FIELDS = ("category", "vote", "proponent", "pillar", "topic", "area", "guidelines", "against", "reason")


def _cube(session: Session, rows: Sequence[Row], labels: dict[str, Labels]) -> dict[str, Any]:
    funds = [{k: f[k] for k in ("fund_id", "name", "legal_entity")} for f in vote_funds.funds(session)]
    fund_at = {f["fund_id"]: n for n, f in enumerate(funds)}
    held: dict[str, list[int]] = defaultdict(list)
    for meeting_id, fund_id in session.execute(select(VoteMeetingFundModel.meeting_id, VoteMeetingFundModel.fund_id)):
        held[meeting_id].append(fund_at[fund_id])

    company_at, kind_at = _Positions(), _Positions()
    meeting: dict[str, Row] = {}
    counts: dict[str, Counter[int]] = defaultdict(Counter)
    for row in rows:  # in the order of `_companies`
        company_at[_company_key(row)]
        meeting.setdefault(row.meeting_id, row)
        counts[row.meeting_id][kind_at[_kind(row, labels[row.item_id])]] += 1
    return {
        "funds": funds,
        "companies": _companies(rows),
        "kinds": [dict(zip(KIND_FIELDS, kind, strict=True)) for kind in kind_at.of],
        "meetings": [
            [m.source, m.date and m.date.isoformat(), company_at[_company_key(m)], m.country, m.region, m.meeting_type,
             sorted(held[key]), [n for pair in counts[key].items() for n in pair]]
            for key, m in meeting.items()
        ],
    }  # fmt: skip


def _repeats(rows: Sequence[Row], labels: dict[str, Labels]) -> dict[str, Any]:
    """The items of our own votes that were voted against at two or more meetings of a company, and how often an item voted
    against was voted against again at its next meeting. Meetings of one company on one day count as one."""
    history: dict[tuple[str, str], dict[date, list[Row]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row.source == HOUSE_SOURCE and row.date:
            history[_company_key(row), _issue(row.description)][row.date].append(row)
    again = back = 0
    items = []
    for (_, item), by_day in history.items():
        meetings = [{"date": day, "against": any(r.against for r in by_day[day])} for day in sorted(by_day)]
        for this, following in zip(meetings, meetings[1:], strict=False):
            again += this["against"] and following["against"]
            back += this["against"] and not following["against"]
        if sum(m["against"] for m in meetings) >= 2:
            newest = by_day[meetings[-1]["date"]][0]
            found = labels[newest.item_id]
            items.append({
                "company": newest.company, "isin": newest.isin, "item": item, "category": newest.categories,
                "pillar": found.pillar, "area": found.area, "meetings": meetings,
            })  # fmt: skip
    items.sort(key=lambda i: (-sum(m["against"] for m in i["meetings"]), i["company"], i["item"]))
    return {"again": again, "back": back, "items": items}


@dataclass(frozen=True)
class ScreenData:
    cube: bytes  # JSON, as the route sends it
    etag: str
    repeats: dict[str, Any]


def _build(session: Session, stamp: str) -> ScreenData:
    rows = sorted(vote_stats.facts(session), key=lambda r: (r.date or date.min, r.meeting_id, r.item_id), reverse=True)
    labels = vote_index.labels(session)
    cube = json.dumps({"stamp": stamp, **_cube(session, rows, labels)}, ensure_ascii=False, separators=(",", ":")).encode()
    return ScreenData(cube, f'"{hashlib.sha256(cube).hexdigest()[:32]}"', _repeats(rows, labels))


def _stored(dsn: str, stamp: str) -> ScreenData:
    repo, made_of = JsonDocumentRepo(dsn, "vote_screen"), f"{stamp}/{_CODE}"
    found = repo.get("latest")
    if found and found["made_of"] == made_of:
        return ScreenData(found["cube"].encode(), found["etag"], found["repeats"])
    with transaction(dsn) as session:
        data = _build(session, stamp)
    if _stamp(dsn) != stamp:  # votes changed meanwhile: `data` does not belong to this stamp
        return data
    repo.put("latest", {
        "made_of": made_of, "cube": data.cube.decode(), "etag": data.etag, "repeats": json.loads(json.dumps(data.repeats, default=date.isoformat)),
    })  # fmt: skip
    return data


_kept: vote_index.Kept[ScreenData] = vote_index.Kept()


def _stamp(dsn: str) -> str:
    with transaction(dsn) as session:
        return vote_index.stamp(session)


def screen_data(dsn: str) -> ScreenData:
    """Kept in memory, else read from Postgres, else made of the stored votes and stored. Takes one connection at a time, and
    none while it waits for another request that makes the file; else a crowd of waiting requests would use up the pool."""
    return _kept.get(lambda: _stamp(dsn), lambda stamp: _stored(dsn, stamp))
