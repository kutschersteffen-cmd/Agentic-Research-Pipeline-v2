"""Spec engagement-desk, slice 3: the figures of a year, the target path and own dashboards."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.desk.figures import days_of, step_on
from arp.domains.stewardiq.desk.target_path import target_on
from tests.test_company_stewardship import _insert
from tests.test_engagement_list import ANALYST, ISIN_X, ISIN_Y, VIEWER, Y0, _add, _contact, _held, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _company, _engagement, _sql, client, db, needs_pg  # noqa: F401

DESK = "/api/engagement/desk"
STALE = "Someone else changed this. Reload and try again."
YEAR = 2025  # a past year, so every month has its point
WIDGET = {"title": "By theme", "kind": "by_theme", "size": 2, "table": False, "chart": "ranking"}


@pytest.fixture
def call(desk, client):  # noqa: F811
    """Calls below the desk as `monitor1` unless another user is named; gives the answer, checked for its status."""

    def run(method: str, path: str, status: int = 200, user=None, **body):
        headers = user or {"Authorization": "Bearer t_monitor1"}
        r = client.request(method, f"{DESK}{path}", headers=headers, **({"json": body} if body else {}))
        assert r.status_code == status, r.text
        return r.json() if r.content else None

    return run


def _emits(dsn: str, company: str, tonnes: float) -> None:
    """The held company emits `tonnes` with an enterprise value of one million, so its financed emissions follow its value."""
    _sql(dsn, "UPDATE securities SET company_id = company_uuid::text WHERE company_uuid = :u", u=company)
    for field, value in {"climate_scope1_tco2e": tonnes, "climate_scope2_tco2e": 0, "climate_evic_eur_m": 1}.items():
        _insert(dsn, "portfolio_observations", company_id=company, field_id=field, observed_at="2024-01-01", source="extracted", payload=(
            f'{{"company_id": "{company}", "field_id": "{field}", "field_name": "{field}", "value": {value}, '
            '"observed_at": "2024-01-01", "source": "extracted"}'))


@pytest.fixture
def held(db, x, y):  # noqa: F811
    """X has a quarter of the financed emissions, Y the rest; Z is held and has no emission value."""
    z = _company(db, "Company Z", isin="DE000TEST0003")
    for company, value in ((x, 1_000_000), (y, 3_000_000), (z, 1_000_000)):
        _held(db, company, value, "2024-12-31")
    _emits(db, x, 10)
    _emits(db, y, 10)
    _engagement(db, "e1", f"isin_{ISIN_X}", None, theme="climate", status="open", milestone_stage="dialogue_opened")
    return x


def _covered(page: dict) -> dict[str, float | None]:
    return {p["date"][5:]: p["covered_pct"] for p in page["emissions"]["points"]}


@needs_pg
def test_an_answer_on_transition_covers_the_companys_emissions(db, call, held):  # noqa: F811  # AC-53, 59
    assert set(_covered(call("GET", f"/figures/{YEAR}")).values()) == {0.0}
    _contact(db, "a1", "e1", "call", f"{YEAR}-02-10")
    page = call("GET", f"/figures/{YEAR}")
    covered = _covered(page)
    assert (len(covered), covered["01-31"], covered["02-28"], covered["12-31"]) == (12, 0.0, 25.0, 25.0)
    emissions = page["emissions"]
    assert [(c["name"], c["share_pct"], c["since"]) for c in emissions["companies"]] == [
        ("Company Y", 75.0, None), ("Company X", 25.0, f"{YEAR}-02-10")]
    assert [emissions[k] for k in ("as_of", "coverage_pct", "total_t", "without_value")] == ["2024-12-31", 80.0, 40.0, 1]
    (engagement,) = page["engagements"]
    assert [engagement[k] for k in ("engagement_id", "company", "theme_id", "answered_on", "step", "result")] == [
        "e1", "Company X", "transition", f"{YEAR}-02-10", "Acknowledged", "no_goal"]
    assert set(_covered(call("GET", f"/figures/{YEAR + 1}")).values()) == {0.0}  # each year starts anew


@needs_pg
def test_open_engagements_without_an_answer_are_counted_for_this_year(db, call, held):  # noqa: F811  # AC-48, AC-91 of nine-medium-ux-findings
    this = datetime.now(UTC).year
    assert (call("GET", f"/figures/{this}")["open"], call("GET", f"/figures/{YEAR}")["open"]) == (1, 0)  # a past year has none
    _contact(db, "a1", "e1", "call", f"{this}-01-02")
    assert call("GET", f"/figures/{this}")["open"] == 0
    _sql(db, "UPDATE stw_engagements SET status = 'closed' WHERE engagement_id = 'e1'")
    _sql(db, "DELETE FROM stw_activities WHERE activity_id = 'a1'")
    assert call("GET", f"/figures/{this}")["open"] == 0  # closed, and never answered


@needs_pg
@pytest.mark.parametrize(("theme", "kind", "counts"), [("climate", "letter", False), ("governance", "call", True), ("climate", "other", False)])
def test_what_covers_no_emissions(db, call, held, theme, kind, counts):  # noqa: F811  # AC-54, 55
    _sql(db, "UPDATE stw_engagements SET theme = :t WHERE engagement_id = 'e1'", t=theme)
    _contact(db, "a1", "e1", kind, f"{YEAR}-02-10")
    page = call("GET", f"/figures/{YEAR}")
    assert set(_covered(page).values()) == {0.0}
    assert (len(page["engagements"]), page["contacts"][kind], sum(page["contacts"].values())) == (int(counts), 1, 1)


@needs_pg
def test_without_holdings(db, call, held):  # noqa: F811  # AC-60, decision 5
    assert call("GET", f"/figures/{YEAR}", user=ANALYST)["emissions"] is None
    before = call("GET", "/figures/2023")["emissions"]
    assert ({p["covered_pct"] for p in before["points"]}, before["as_of"], before["total_t"]) == ({None}, None, None)
    future = call("GET", f"/figures/{Y0 + 1}")
    assert (future["emissions"]["points"], future["emissions"]["as_of"], future["target"]) == ([], None, [5, 20, 45, 50])


@needs_pg
def test_the_list_and_the_contacts_of_the_year(db, desk, call, x):  # noqa: F811
    _add(desk, x, ["transition", "ai"])
    _engagement(db, "e1", f"isin_{ISIN_X}", None, theme="climate", status="open", milestone_stage="contacted")
    _sql(db, "UPDATE stw_engagements SET source = 'war_room_demo'")
    for i in (1, 2):
        _contact(db, f"a{i}", "e1", "meeting", f"{Y0}-01-01", '{"shared_id": "s"}')
    page = call("GET", f"/figures/{Y0}")
    (company,) = page["list"]
    assert [company[k] for k in ("company_uuid", "themes", "state", "engaged_on")] == [x, ["transition", "ai"], "engaged", f"{Y0}-01-01"]
    assert (page["contacts"]["meeting"], page["simulated"]) == (1, True)


@needs_pg
def test_a_past_year_shows_what_was_reached_then(db, call, held):  # noqa: F811
    _contact(db, "a1", "e1", "call", f"{YEAR}-02-10")
    _insert(db, "stw_objectives", objective_id="o1", engagement_id="e1", description="G", started_at=f"{YEAR}-01-01", status="open")
    for i, (stage, day) in enumerate((("contacted", f"{YEAR}-01-10"), ("commitment_made", f"{YEAR + 1}-01-05"))):
        _insert(db, "stw_transitions", transition_id=f"t{i}", engagement_id="e1", kind="milestone", stage=stage, changed_at=day)
    _sql(db, "UPDATE stw_engagements SET milestone_stage = 'commitment_made' WHERE engagement_id = 'e1'")
    (then,) = call("GET", f"/figures/{YEAR}")["engagements"]
    assert (then["step"], then["result"]) == ("Contacted", "still_open")


def test_the_step_of_a_day():
    moved = [{"stage": "contacted", "changed_at": "2025-03-01"}, {"stage": "commitment_made", "changed_at": "2025-06-01"}]
    assert [step_on(day, "Promised", moved, []) for day in ("2025-02-01", "2025-03-01", "2025-06-01")] == ["Goal set", "Contacted", "Promised"]
    assert step_on("2025-02-01", "Delivered", [], []) == "Delivered"


def test_a_promise_not_kept_leaves_no_step_behind():
    moved = [{"stage": s, "changed_at": d} for s, d in (  # the step back stands under the day of the call
        ("dialogue_opened", "2025-06-01"), ("dialogue_opened", "2025-06-01"), ("commitment_made", "2025-07-01"), ("commitment_made", "2026-02-01"))]
    broken, second = {"status": "missed", "made_at": "2025-07-01"}, {"status": "pending", "made_at": "2026-02-01"}
    assert step_on("2025-12-31", "Acknowledged", moved[:3], [broken]) == "Acknowledged"
    assert [step_on(day, "Promised", moved, [broken, second]) for day in ("2025-12-31", "2026-12-31")] == ["Acknowledged", "Promised"]


def test_the_days_of_a_year():
    now = date(2026, 3, 10)
    assert days_of(2026, now) == ["2026-01-31", "2026-02-28", "2026-03-10"]
    assert days_of(2026, date(2026, 2, 28)) == ["2026-01-31", "2026-02-28"]
    assert (len(days_of(2024, now)), days_of(2024, now)[1], days_of(2027, now)) == (12, "2024-02-29", [])


def test_the_target_is_flat_and_then_a_straight_line():  # AC-56
    days = ["01-01", "02-28", "03-31", "05-15", "06-30", "09-30", "12-31"]
    assert [target_on([5, 20, 45, 50], date.fromisoformat(f"2026-{d}")) for d in days] == [5, 5, 5, 12.4, 20, 45, 50]


@needs_pg
def test_the_target_path_can_be_changed(db, call):  # noqa: F811  # AC-57, 58, 123
    assert call("GET", "/figures/2025", user=VIEWER)["target"] is None
    JsonDocumentRepo(db, "engagement_settings").put("settings", {"version": 7, "no_reply_days": 30})
    for wrong in ([5, 4, 45, 50], [5, 20, 45], [5, 20, 45, 101], [-1, 20, 45, 50]):
        call("PUT", "/figures/2027/target", 422, target=wrong, version=0)
    call("PUT", "/figures/2027/target", 403, VIEWER, target=[10, 20, 45, 50], version=0)
    call("PUT", "/figures/2027/target", target=[10, 20, 45, 50], version=0)
    page = call("GET", "/figures/2027")
    assert (page["target"], page["version"], call("GET", "/figures/2026")["target"]) == ([10, 20, 45, 50], 1, [5, 20, 45, 50])
    assert call("PUT", "/figures/2027/target", 409, target=[1, 2, 3, 4], version=0)["detail"] == STALE
    kept = JsonDocumentRepo(db, "engagement_settings").get("settings")
    assert (kept["version"], kept["no_reply_days"]) == (7, 30)


@needs_pg
def test_the_number_of_engagements_can_have_targets(db, call):  # noqa: F811  # spec engagement-votes-targets, AC-19, 27 to 30
    def path():
        return {k: call("GET", "/figures/2026")[k] for k in ("target", "version")}

    before = path()
    assert call("GET", "/figures/2026")["targets"] == {"version": 0, "total": None, "themes": {}}
    call("PUT", "/figures/2026/targets", 403, VIEWER, version=0, total=15)
    for wrong in ({"total": -1}, {"total": 1000}, {"total": 1.5}, {"themes": {"transition": 1000}}, {"themes": {"weather": 3}}):
        call("PUT", "/figures/2026/targets", 422, version=0, **wrong)
    body = {"version": 0, "total": 15, "themes": {"transition": 8, "ai": None}}
    stored = {"version": 1, "total": 15, "themes": {"transition": 8}}
    assert call("PUT", "/figures/2026/targets", **body) == stored
    assert call("PUT", "/figures/2026/targets", 409, **{**body, "total": 3})["detail"] == STALE
    assert path() == before
    call("PUT", "/figures/2026/target", target=[1, 2, 3, 4], version=0)
    settings = call("GET", "/settings")
    call("PUT", "/settings", **{**settings, "no_reply_days": 30})
    assert (call("GET", "/figures/2026")["targets"], call("GET", "/figures/2025")["targets"]["version"]) == (stored, 0)
    assert call("PUT", "/figures/2026/targets", version=1, total=None, themes={}) == {"version": 2, "total": None, "themes": {}}


@needs_pg
def test_own_dashboards(db, call):  # noqa: F811  # the backend of AC-62
    assert call("GET", "/dashboards") == []
    mine = call("POST", "/dashboards", 201, title="Mine", widgets=[WIDGET])
    assert call("GET", "/dashboards", user=VIEWER) == [{"id": mine["id"], "title": "Mine", "version": 1, "widgets": [WIDGET]}]
    changed = call("PUT", f"/dashboards/{mine['id']}", title="Ours", widgets=[], version=1)
    assert (changed["title"], changed["widgets"], changed["version"]) == ("Ours", [], 2)
    assert call("PUT", f"/dashboards/{mine['id']}", 409, title="Late", widgets=[], version=1)["detail"] == STALE
    call("PUT", "/dashboards/unknown", 404, title="T", widgets=[], version=1)
    call("POST", "/dashboards", 422, title="T", widgets=[{**WIDGET, "kind": "chart"}])
    call("POST", "/dashboards", 403, VIEWER, title="T", widgets=[])
    call("DELETE", f"/dashboards/{mine['id']}", 204)
    call("DELETE", f"/dashboards/{mine['id']}", 404)
    assert call("GET", "/dashboards") == []
