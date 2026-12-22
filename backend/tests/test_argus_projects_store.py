"""The table `projects` and its store (spec argus-projects, slice 1: AC-1, AC-2, AC-4..6, AC-25, AC-26)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from arp.argus.profiles import ProfileOverrides
from arp.db.companies import ensure_universe_company
from arp.db.engine import get_engine
from arp.db.session import transaction
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import ProjectPatch, ProjectSettings, ReviewRules
from arp.schemas.datapoints import SchemaRef


def _company(name: str) -> str:
    with transaction() as session:
        return str(ensure_universe_company(session, name.lower(), name=name))


def test_four_projects_in_order_with_empty_setup(pg):  # AC-1, AC-2
    listed = store.list_projects()
    assert [(p.project_id, p.name, p.rev) for p in listed] == [
        ("proxy-usa", "Proxy USA", 1), ("esg", "ESG", 1), ("green-bonds", "Green Bonds", 1), ("themes", "Themes", 1)]
    esg = store.get_project("esg")
    assert esg.universe == [] and esg.document_kinds == ["annual_report", "sustainability_report"] and esg.schema_ref is None and esg.source_schema_ref is None
    assert esg.review == ReviewRules(sample_pct=0, always_review_fields=[])
    assert esg.settings.model_dump() == ProfileOverrides().model_dump()


def test_unknown_project_is_not_found(pg):  # AC-3
    with pytest.raises(store.NotFound):
        store.get_project("nope")


def test_universe_and_kinds_do_not_raise_rev_but_settings_do(pg):  # AC-4, AC-5, AC-6
    a, b = _company("Alpha"), _company("Beta")
    p = store.update_project("esg", "u", patch=ProjectPatch(universe=[a, b, a], document_kinds=["10-K", "DEF-14A"]))
    assert (p.universe, p.document_kinds, p.rev) == ([a, b], ["10-K", "DEF-14A"], 1)
    p = store.update_project("esg", "u", patch=ProjectPatch(settings=ProjectSettings(cost_limit_usd=10)))
    assert (p.settings.cost_limit_usd, p.rev) == (10, 2)
    p = store.update_project("esg", "u", patch=ProjectPatch(settings=ProjectSettings(mode="max")))
    assert (p.settings.mode, p.settings.cost_limit_usd, p.rev) == ("max", None, 3)
    p = store.update_project("esg", "u", patch=ProjectPatch(settings=ProjectSettings(mode="max")))
    assert p.rev == 3


def test_unknown_or_malformed_company_ids_are_refused_and_nothing_changes(pg):  # AC-8
    for bad in ("00000000-0000-0000-0000-000000000001", "not-a-uuid"):
        with pytest.raises(store.Invalid):
            store.update_project("esg", "u", patch=ProjectPatch(universe=[bad]))
    assert store.get_project("esg").universe == []


def test_rev_rises_once_per_change_of_schema_or_review(pg):  # AC-25
    ref = SchemaRef(schema_id="esg__s", version=1)
    p = store.update_project("esg", "u", schema_ref=ref, source_schema_ref=SchemaRef(schema_id="s", version=3))
    assert (p.rev, p.schema_ref, p.source_schema_ref.version) == (2, ref, 3)
    assert store.update_project("esg", "u", schema_ref=ref).rev == 2
    rules = ReviewRules(sample_pct=10, always_review_fields=["esg__f1"])
    assert store.update_project("esg", "u", review=rules).rev == 3
    assert store.update_project("esg", "u", review=rules).rev == 3
    assert store.update_project("esg", "u", patch=ProjectPatch(name="ESG team")).rev == 3


def test_require_sees_the_locked_row_and_can_refuse(pg):
    def refuse(project):
        raise store.Conflict("no")

    with pytest.raises(store.Conflict):
        store.update_project("esg", "u", review=ReviewRules(sample_pct=5), require=refuse)
    assert store.get_project("esg").rev == 1


def test_a_second_upgrade_keeps_four_rows(pg):  # AC-26
    from arp.db.migrations import current_revision, head_revision, upgrade_head

    store.list_projects()
    upgrade_head(pg)
    with get_engine(pg).connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM projects")).scalar() == 4
    assert current_revision(pg) == head_revision()  # head_revision raises when there is more than one head
