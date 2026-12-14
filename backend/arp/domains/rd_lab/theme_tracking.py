"""Theme tracking (spec theme-tracking, slice 1): how many of a week's texts match each tracked theme's activities.

A tracked catalog theme is measured by its taxonomy's highest ratified version: a text matches an activity by the
whole-word keyword rule (`arp.research.keywords`), so every match can be explained by one keyword. One document per ISO
week lives in `app_documents` (namespace `theme_tracking`, key = the week). The trend flag reuses the radar's constants.
Reads and writes sit in `track_week` and `track_after_scan`; everything else takes its data as arguments.
"""

from __future__ import annotations

import asyncio
import math
import re
from collections import Counter
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from statistics import mean, pstdev

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.domains.rd_lab.drivers import DriverTrend, TrackedDriver, tracked_drivers
from arp.domains.rd_lab.theme_catalog import load_records, sort_key
from arp.domains.rd_lab.theme_tracking_companies import Hit, Namer, assign_roles, link_companies, name_companies
from arp.emerging_themes.radar import BASELINE_SCANS, HISTORY_SCANS, SD_FLOOR, flag_for, source_entropy
from arp.emerging_themes.signal_store import SignalStore
from arp.platform.llm.base import LLMClient
from arp.research.keywords import activity_match, kw_match, kw_pattern
from arp.schemas.common import CompanyRef, now_iso
from arp.schemas.emerging_themes import SignalItem
from arp.schemas.taxonomy import Taxonomy
from arp.schemas.thematic import ActivityDefinition
from arp.storage.taxonomy_store import TaxonomyStore

NAMESPACE = "theme_tracking"
FLAG_ORDER = ("accelerating", "rising", "new", "steady", "cooling", "quiet")
THEME_EVIDENCE = 5
SNIPPET_MAX = 300
_SENTENCE_END = re.compile(r"(?<=[.!?]) |\r?\n")


class TrackingError(Exception):
    """A user error; `str(self)` is the line the CLI prints."""


@dataclass(frozen=True)
class TrackedTheme:
    candidate_id: str
    name: str
    taxonomy: Taxonomy  # the highest ratified version, the theme's definition


@dataclass(frozen=True)
class Trend:
    flag: str
    share: float  # at the latest period
    baseline_share: float
    burst: float
    mention_count: int


@dataclass(frozen=True)
class ThemeTrend:
    candidate_id: str
    name: str
    taxonomy_id: str | None
    trend: Trend
    company_count: int
    activities: list[dict]  # activity_id, name, flag, share, mention_count: the latest period's
    history: list[dict]  # period, mention_count, share: the shown periods


def week_bounds(period: str) -> tuple[datetime, datetime]:
    """Monday 00:00 UTC of the ISO week and of the next one."""
    if not re.fullmatch(r"[0-9]{4}-W[0-9]{2}", period):
        raise TrackingError("bad period")
    try:
        monday = date.fromisocalendar(int(period[:4]), int(period[6:]), 1)
    except ValueError:
        raise TrackingError("bad period") from None
    start = datetime(monday.year, monday.month, monday.day, tzinfo=UTC)
    return start, start + timedelta(days=7)


def period_before(period: str) -> str:
    iso = (week_bounds(period)[0] - timedelta(days=7)).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def tracked_themes(records: dict[str, dict], taxonomies: TaxonomyStore) -> list[TrackedTheme]:
    """The tracked candidates that have a ratified taxonomy version now, in candidate id order."""
    themes = []
    for cid in sorted(records):
        record = records[cid]
        taxonomy = taxonomies.latest_ratified(record["taxonomy_id"]) if record.get("tracked") else None
        if taxonomy is not None:
            themes.append(TrackedTheme(cid, record["name"], taxonomy))
    return themes


def _item_text(item: SignalItem) -> str:
    return f"{item.title}\n{item.text}"


def _snippet(text: str, keyword: str) -> str:
    """The sentence holding the keyword's first occurrence: it ends after `.`, `!` or `?` and a space, or at a line break."""
    hit = kw_pattern(keyword).search(text)
    start = max((m.end() for m in _SENTENCE_END.finditer(text) if m.end() <= hit.start()), default=0)
    end = min((m.start() for m in _SENTENCE_END.finditer(text) if m.start() >= hit.end()), default=len(text))
    return text[start:end].strip()[:SNIPPET_MAX]


def _evidence(item: SignalItem, text: str, matched: list[ActivityDefinition]) -> dict:
    """What the first matching activity and its first matching seed keyword say about the text."""
    activity = matched[0]
    keyword = next(k for k in activity.seed_keywords if kw_match(k, text))
    return {
        "content_hash": item.content_hash, "title": item.title, "url": item.url, "published_at": item.published_at,
        "activity_id": activity.activity_id, "keyword": keyword, "snippet": _snippet(text, keyword),
    }


def _newest_first(hits: list[Hit]) -> list[Hit]:
    """Newest `published_at` first, undated last; ties by content hash (a reverse sort keeps equal items in order)."""
    return sorted(sorted(hits, key=lambda h: h[0].content_hash), key=lambda h: h[0].published_at or "", reverse=True)


def _theme_entry(theme: TrackedTheme, texts: list[tuple[SignalItem, str]], namer: Namer) -> dict:
    activities = theme.taxonomy.theme.activities
    hits = _newest_first([(item, text, matched) for item, text in texts if (matched := [a for a in activities if activity_match(a, text)])])
    total = len(texts)
    per_activity = Counter(a.activity_id for _, _, matched in hits for a in matched)
    return {
        "candidate_id": theme.candidate_id, "name": theme.name, "taxonomy_id": theme.taxonomy.taxonomy_id,
        "taxonomy_version": theme.taxonomy.version, "mention_count": len(hits), "share": len(hits) / total,
        "source_counts": dict(Counter(item.source_type.value for item, _, _ in hits)),
        "activities": [
            {"activity_id": a.activity_id, "name": a.name, "mention_count": per_activity[a.activity_id],
             "share": per_activity[a.activity_id] / total}
            for a in activities
        ],
        "evidence": [_evidence(*hit) for hit in hits[:THEME_EVIDENCE]],
        "companies": name_companies(hits, namer, lambda hit: _evidence(*hit)),
    }


def _driver_entry(driver: TrackedDriver, texts: list[tuple[SignalItem, str]]) -> dict:
    """What the week's texts say about a driver: the texts holding one of its keywords as whole words."""
    hits = _newest_first([(item, text, []) for item, text in texts if any(kw_match(k, text) for k in driver.keywords)])
    evidence = []
    for item, text, _ in hits[:THEME_EVIDENCE]:
        keyword = next(k for k in driver.keywords if kw_match(k, text))
        evidence.append({
            "content_hash": item.content_hash, "title": item.title, "url": item.url, "published_at": item.published_at,
            "keyword": keyword, "snippet": _snippet(text, keyword),
        })
    return {
        "mention_count": len(hits), "share": len(hits) / len(texts),
        "source_counts": dict(Counter(item.source_type.value for item, _, _ in hits)), "evidence": evidence,
    }


def build_week(
    period: str, themes: list[TrackedTheme], items: list[SignalItem], companies: Sequence[CompanyRef] = (),
    drivers: Sequence[TrackedDriver] = (),
) -> dict:
    """The week's document; `companies` is the universe the texts are searched for names of (none: no company entries)."""
    texts = [(item, _item_text(item)) for item in items]
    namer = Namer(companies)
    return {
        "period": period, "tracked_at": now_iso(), "total_mentions": len(items),
        "themes": [_theme_entry(theme, texts, namer) for theme in themes],
        "drivers": {d.driver_id: _driver_entry(d, texts) for d in drivers},
    }


async def track_week(
    dsn: str, taxonomies: TaxonomyStore, signals: SignalStore, period: str,
    companies: Sequence[CompanyRef] = (), llm: LLMClient | None = None, max_role_calls: int = 0,
) -> dict:
    """Measures the tracked themes on the week's texts and stores the document, replacing an earlier one."""
    return await store_week(dsn, tracked_themes(load_records(dsn), taxonomies), signals, period, companies, llm, max_role_calls)


def _measure(dsn: str, themes: list[TrackedTheme], signals: SignalStore, period: str, companies: Sequence[CompanyRef]) -> dict:
    """The blocking part of tracking a week (reads, matching, database links); callers run it off the event loop."""
    start, end = week_bounds(period)
    if not themes:
        raise TrackingError("no tracked themes")
    items = signals.read_items(since=start, until=end)
    if not items:
        raise TrackingError(f"no texts in {period}")
    document = build_week(period, themes, items, companies, tracked_drivers(dsn))
    link_companies(dsn, document, companies)
    return document


async def store_week(
    dsn: str, themes: list[TrackedTheme], signals: SignalStore, period: str,
    companies: Sequence[CompanyRef] = (), llm: LLMClient | None = None, max_role_calls: int = 0,
) -> dict:
    document = await asyncio.to_thread(_measure, dsn, themes, signals, period, companies)
    definitions = {t.candidate_id: t.taxonomy.theme for t in themes}
    await assign_roles(document, definitions, companies, llm, max_role_calls)
    JsonDocumentRepo(dsn, NAMESPACE).put(period, document)
    return document


def run_line(document: dict) -> str:
    matched = sum(t["mention_count"] > 0 for t in document["themes"])
    line = f"tracked {document['period']}: {matched} of {len(document['themes'])} themes matched in {document['total_mentions']} texts"
    drivers = sum(d["mention_count"] > 0 for d in document["drivers"].values())
    return f"{line}, {drivers} drivers matched" if drivers else line


def _theme_groups(settings: Settings) -> list[list[str]]:
    """Extra radar queries from the tracked definitions (spec theme-catalog-adopt, slice 2): one group of terms per
    tracked theme in catalog list order. A group holds the first `theme_tracking_query_terms_per_activity` seed keywords
    of each activity, without the terms an earlier group kept (ignoring case), cut to `theme_tracking_max_terms_per_query`;
    empty groups are dropped and the first `theme_tracking_max_queries` stay."""
    per_activity = settings.theme_tracking_query_terms_per_activity
    if per_activity <= 0 or not settings.postgres_dsn:
        return []
    records = load_records(settings.postgres_dsn)
    taxonomies = TaxonomyStore(settings.taxonomies_dir, dsn=settings.postgres_dsn)
    by_id = {t.candidate_id: t for t in tracked_themes(records, taxonomies)}
    groups: list[list[str]] = []
    seen: set[str] = set()  # terms of the groups so far, after their cut
    for cid in sorted(by_id, key=lambda c: sort_key(records[c])):
        group: dict[str, str] = {}
        for activity in by_id[cid].taxonomy.theme.activities:
            for keyword in activity.seed_keywords[:per_activity]:
                if keyword.casefold() not in seen:
                    group.setdefault(keyword.casefold(), keyword)
        kept = list(group.items())[: settings.theme_tracking_max_terms_per_query]
        seen.update(key for key, _ in kept)
        if kept:
            groups.append([term for _, term in kept])
    return groups[: settings.theme_tracking_max_queries]


def driver_query_groups(settings: Settings, theme_groups: list[list[str]] | None = None) -> list[tuple[str, list[str]]]:
    """(driver id, terms) per counted driver by driver id (spec theme-drivers, slice 4): its keywords without the terms an
    earlier group kept, theme groups included (ignoring case), cut to `theme_tracking_max_terms_per_query`; empty
    groups are dropped."""
    if theme_groups is None:
        theme_groups = _theme_groups(settings)
    seen = {term.casefold() for group in theme_groups for term in group}
    groups = []
    for driver in tracked_drivers(settings.postgres_dsn):
        fresh: dict[str, str] = {}
        for keyword in driver.keywords:
            if keyword.casefold() not in seen:
                fresh.setdefault(keyword.casefold(), keyword)
        kept = list(fresh.items())[: settings.theme_tracking_max_terms_per_query]
        seen.update(key for key, _ in kept)
        if kept:
            groups.append((driver.driver_id, [term for _, term in kept]))
    return groups


def query_plan(settings: Settings) -> tuple[list[list[str]], list[tuple[str, list[str]]]]:
    """The theme groups, then the driver groups that still fit under `theme_tracking_max_queries`."""
    if settings.theme_tracking_query_terms_per_activity <= 0 or not settings.postgres_dsn:
        return [], []
    theme_groups = _theme_groups(settings)
    room = max(settings.theme_tracking_max_queries - len(theme_groups), 0)
    return theme_groups, driver_query_groups(settings, theme_groups)[:room]


def query_groups(settings: Settings) -> list[list[str]]:
    """The radar's extra queries: the theme groups followed by the driver groups' terms."""
    theme_groups, driver_groups = query_plan(settings)
    return [*theme_groups, *(terms for _, terms in driver_groups)]


async def track_after_scan(
    settings: Settings, signal_store: SignalStore, period: str, companies: Sequence[CompanyRef] = (), llm: LLMClient | None = None,
) -> None:
    """The live step after a full radar run: tracks the run's week and the one before, with the run's companies; a week
    without texts is skipped."""
    if not settings.theme_tracking_enabled:
        return
    dsn = require_dsn(settings)
    taxonomies = TaxonomyStore(settings.taxonomies_dir, dsn=settings.postgres_dsn)
    themes = tracked_themes(load_records(dsn), taxonomies)
    for week in (period, period_before(period)):
        with suppress(TrackingError):
            await store_week(dsn, themes, signal_store, week, companies, llm, settings.theme_tracking_max_role_calls)


def load_documents(dsn: str) -> dict[str, dict]:
    """The stored weeks, oldest first."""
    return dict(JsonDocumentRepo(dsn, NAMESPACE).list_items())


def trend_of(series: list[tuple[int, float]], entropy: float) -> Trend:
    """The trend at the last period of `series` ((mention_count, share) per stored period, oldest first), computed like
    the radar's flag."""
    count, share = series[-1]
    baseline = [s for _, s in series[-1 - BASELINE_SCANS : -1]]
    mu = mean(baseline) if baseline else 0.0
    z = (share - mu) / max(pstdev(baseline), SD_FLOOR) if baseline else 0.0
    burst = max(0.0, z) * (1 + entropy) * math.log(1 + count)
    first_seen = next((i for i, (c, _) in enumerate(series) if c > 0), None)
    if all(c == 0 for c, _ in series[-HISTORY_SCANS:]):
        flag = "quiet"
    else:
        flag = flag_for(burst, z, is_new=first_seen == len(series) - 1)
    return Trend(flag, round(share, 4), round(mu, 4), round(burst, 4), count)


def _series(entries: list[dict | None]) -> list[tuple[int, float]]:
    """(mention_count, share) per period; a period whose document lacks the theme or activity counts as (0, 0.0)."""
    return [(e["mention_count"], e["share"]) if e else (0, 0.0) for e in entries]


def _entry(document: dict | None, candidate_id: str) -> dict | None:
    """The theme's entry in a week's document."""
    return next((t for t in document["themes"] if t["candidate_id"] == candidate_id), None) if document else None


def _activity_views(by_week: list[dict | None]) -> list[dict]:
    """The latest period's activities with the trend flag each has over all stored periods."""
    latest = by_week[-1]
    views = []
    for activity in latest["activities"] if latest else []:
        weekly = [next((a for a in e["activities"] if a["activity_id"] == activity["activity_id"]), None) if e else None for e in by_week]
        trend = trend_of(_series(weekly), 0.0)
        views.append({"activity_id": activity["activity_id"], "name": activity["name"], "flag": trend.flag, "share": trend.share,
                      "mention_count": trend.mention_count})
    return views


def theme_trends(records: dict[str, dict], documents: dict[str, dict]) -> list[ThemeTrend]:
    """The trend of every candidate tracked now, in API order: flag, then burst (highest first), then candidate id."""
    weeks = list(documents)
    if not weeks:
        return []
    rows = []
    for cid in sorted(records):
        if not records[cid].get("tracked"):
            continue
        entries = [_entry(documents[week], cid) for week in weeks]
        latest = entries[-1]
        trend = trend_of(_series(entries), source_entropy(latest["source_counts"]) if latest else 0.0)
        history = [{"period": w, "mention_count": c, "share": round(sh, 4)} for w, (c, sh) in zip(weeks, _series(entries), strict=True)]
        rows.append(ThemeTrend(
            cid, records[cid]["name"], records[cid]["taxonomy_id"], trend, len(latest["companies"]) if latest else 0,
            _activity_views(entries), history[-HISTORY_SCANS:],
        ))
    return sorted(rows, key=lambda r: (FLAG_ORDER.index(r.trend.flag), -r.trend.burst, r.candidate_id))


def driver_trends(documents: dict[str, dict]) -> dict[str, DriverTrend]:
    """The trend of every driver some stored week counted, over all stored weeks, a week
    without the driver counting as 0."""
    weeks = list(documents)
    ids = sorted({driver_id for d in documents.values() for driver_id in d.get("drivers", {})})
    trends = {}
    for driver_id in ids:
        entries = [documents[w].get("drivers", {}).get(driver_id) for w in weeks]
        series = _series(entries)
        trend = trend_of(series, source_entropy(entries[-1]["source_counts"]) if entries[-1] else 0.0)
        history = [{"period": w, "mention_count": c, "share": round(sh, 4)} for w, (c, sh) in zip(weeks, series, strict=True)]
        trends[driver_id] = DriverTrend(flag=trend.flag, share=trend.share, history=history[-HISTORY_SCANS:])
    return trends


def theme_detail(records: dict[str, dict], documents: dict[str, dict], candidate_id: str) -> dict:
    """One tracked theme with the companies and evidence of the latest week it matched in; `TrackingError` when it is
    not tracked or has matched in no stored week."""
    row = next((r for r in theme_trends(records, documents) if r.candidate_id == candidate_id), None)
    matched = ((w, e) for w, d in reversed(documents.items()) if (e := _entry(d, candidate_id)) and e["mention_count"] > 0)
    period, entry = next(matched, (None, None))
    if row is None or entry is None:
        raise TrackingError("Theme not tracked")
    return {"candidate_id": candidate_id, "name": row.name, "flag": row.trend.flag, "period": period, "activities": row.activities,
            "companies": entry["companies"], "evidence": entry["evidence"]}


def ledger_themes(records: dict[str, dict], documents: dict[str, dict], company_uuid: str) -> list[dict]:
    """Per tracked theme, the latest week whose document names this company, with the company's entry (flag order, then name)."""
    lines = []
    for row in theme_trends(records, documents):
        for period, document in reversed(documents.items()):
            entry = _entry(document, row.candidate_id)
            company = next((c for c in entry["companies"] if c["company_uuid"] == company_uuid), None) if entry else None
            if company:
                lines.append({
                    "candidate_id": row.candidate_id, "name": row.name, "flag": row.trend.flag, "period": period,
                    "mention_count": company["mention_count"], "role": company["role"], "role_rationale": company["role_rationale"],
                    "in_company_search": company["in_company_search"], "evidence": company["evidence"],
                })
                break
    return sorted(lines, key=lambda line: (FLAG_ORDER.index(line["flag"]), line["name"]))


def tracking_lines(records: dict[str, dict], documents: dict[str, dict]) -> list[str]:
    """One line per tracked theme, then the count of themes and weeks."""
    if not documents:
        raise TrackingError("no tracking")
    rows = theme_trends(records, documents)
    lines = [
        f"{r.trend.flag}  {r.trend.share * 100:.1f}%  {r.name}  ({r.trend.mention_count} texts, {r.company_count} companies)"
        for r in rows
    ]
    return [*lines, f"{len(rows)} themes over {len(documents)} weeks"]
