"""theme-drivers slice 4: drivers counted in the week documents, their trend, radar query groups and `arp
theme-tracking terms` (rows AC-37 to AC-40, AC-41, AC-42, AC-42b, AC-47). Real Postgres; themes as in `test_theme_tracking_pg`."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from arp.api.main import app
from arp.cli.theme_tracking import theme_tracking_app
from arp.config import Settings
from arp.db.postgres_models import DriverLinkModel, DriverModel
from arp.db.session import transaction
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.theme_tracking import driver_query_groups
from arp.emerging_themes.signal_store import SignalStore
from tests import test_theme_tracking_pg as base

WEEK, mention, week_document = base.WEEK, base.mention, base.week_document
world, taxonomies = base.world, base.taxonomies  # the themes and week of the theme-tracking tests, as fixtures here

KEYWORD = "carbon border adjustment"
NOW = datetime(2026, 12, 1, tzinfo=UTC)


def add_driver(*, keywords: list[str] | None = None, approved: bool = True, driver_id: str = "drv_cbam") -> None:
    with transaction() as s:
        s.add(DriverModel(
            driver_id=driver_id, kind="regulation", title=driver_id, jurisdiction="EU", stage="in_effect",
            source={"url": "https://x.test", "quote": "q", "location": "l"}, keywords=[KEYWORD] if keywords is None else keywords,
            created_by="u", created_at=NOW,
        ))
        s.flush()
        s.add(DriverLinkModel(
            link_id=f"lnk_{driver_id}", driver_id=driver_id, target="code", scheme="HS2022", code="7208.10", direction="negative",
            mechanism="cost", band="strong", rationale="r", evidence={}, status="approved" if approved else "proposed",
            proposed_by="a", proposed_at=NOW, reviewed_by="b" if approved else None, reviewed_at=NOW if approved else None,
        ))


def add_texts(pg: str) -> None:
    """Two of the week's texts (in W) hold the keyword, with different dates; the world's five others do not."""
    SignalStore(pg).add_items([
        mention(11, f"EU starts {KEYWORD.title()}", "Importers pay."),
        mention(12, "Steel levy", f"The {KEYWORD} hits imports."),
    ])
    SignalStore(pg).add_items([mention(13, "Other", "Nothing")])


def run(call):
    return call(theme_tracking_app, "run", "--period", WEEK)


def test_a_driver_with_keywords_and_an_approved_link_is_counted_ac37(world):
    call, _, pg = world
    add_driver()
    add_texts(pg)
    code, (line,) = run(call)
    entry = week_document(pg)["drivers"]["drv_cbam"]
    assert code == 0 and line.endswith(", 1 drivers matched")
    assert entry["mention_count"] == 2 and entry["share"] == 2 / 8
    assert len(entry["evidence"]) == 2 and {e["keyword"] for e in entry["evidence"]} == {KEYWORD}
    assert entry["source_counts"] == {"news": 2}


def test_a_driver_without_an_approved_link_is_not_counted_ac38(world):
    call, _, pg = world
    add_driver(approved=False)
    add_texts(pg)
    code, (line,) = run(call)
    assert code == 0 and week_document(pg)["drivers"] == {} and "drivers matched" not in line


def test_a_driver_no_text_matches_has_zero_mentions_ac38b(world):
    call, _, pg = world
    add_driver()
    _, (line,) = run(call)
    assert week_document(pg)["drivers"]["drv_cbam"]["mention_count"] == 0 and "drivers matched" not in line


def test_no_driver_leaves_the_week_as_before_ac47(world):
    call, _, pg = world
    _, (line,) = run(call)
    assert week_document(pg)["drivers"] == {} and "drivers" not in line


def test_the_api_gives_a_driver_its_trend_ac39(world):
    call, _, pg = world
    add_driver()
    add_texts(pg)
    client = TestClient(app)
    assert client.get("/api/drivers/drv_cbam").json()["trend"] is None
    run(call)
    expected = {"period": WEEK, "mention_count": 2, "share": 0.25}
    for body in (client.get("/api/drivers/drv_cbam").json(), client.get("/api/drivers").json()[0]):
        assert body["trend"]["flag"] == "new" and body["trend"]["history"] == [expected]


def test_a_week_without_the_driver_counts_as_zero(pg):
    docs = {"2026-W48": {"drivers": {"drv_a": {"mention_count": 3, "share": 0.3, "source_counts": {"gdelt": 3}}}}, "2026-W49": {}}
    trend = rd_lab.driver_trends(docs)["drv_a"]
    assert [(p.period, p.mention_count, p.share) for p in trend.history] == [("2026-W48", 3, 0.3), ("2026-W49", 0, 0.0)]
    assert trend.share == 0.0


def test_terms_list_the_driver_after_the_themes_ac40(world, monkeypatch):
    call, _, pg = world
    add_driver()
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    lines = call(theme_tracking_app, "terms")[1]
    assert lines == ["electrolyser OR electrolyzer OR green hydrogen", "solar module", f"driver drv_cbam: {KEYWORD}", "queries: 3, terms: 5"]


def test_query_groups_follow_the_themes_ac41(world):
    _, _, pg = world
    add_driver()
    settings = Settings(postgres_dsn=pg)
    assert rd_lab.tracked_query_groups(settings)[-1] == [KEYWORD]
    assert len(rd_lab.tracked_query_groups(settings)) == 3


def test_no_driver_group_without_room_ac42(world):
    _, _, pg = world
    add_driver()
    assert rd_lab.tracked_query_groups(Settings(postgres_dsn=pg, theme_tracking_max_queries=2))[-1] == ["solar module"]
    assert rd_lab.tracked_query_groups(Settings(postgres_dsn=pg, theme_tracking_query_terms_per_activity=0)) == []


def test_a_term_a_theme_group_kept_is_left_out_ignoring_case_ac42b(world):
    _, _, pg = world
    add_driver(keywords=["Solar Module"])
    add_driver(keywords=[KEYWORD, KEYWORD.upper(), "cbam"], driver_id="drv_two")
    groups = driver_query_groups(Settings(postgres_dsn=pg))
    assert groups == [("drv_two", [KEYWORD, "cbam"])]
