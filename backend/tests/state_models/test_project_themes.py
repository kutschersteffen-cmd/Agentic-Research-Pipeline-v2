"""Themes of the project Themes (spec argus-project-screens, decision 24) on Postgres: Theme Lab sends versions of two themes,
people take or drop them, remove them on Setup, and save a Setup page they opened earlier.
T1: at most one taken version per theme, and the project's companies are those of the taken themes."""

from __future__ import annotations

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.db.companies import ensure_universe_company
from arp.db.session import transaction
from arp.domains.argus.projects import store, themes
from arp.domains.argus.projects.model import SetupPatch, Source
from arp.domains.argus.projects.setup import save_setup
from arp.domains.argus.projects.store import Conflict, Invalid, NotFound

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/argus/projects/themes.py",)
SYNC = "35c71770"

PROJECT = "themes"
THEMES = ("grid:1", "grid:2", "hydrogen:1")  # few, so that a second version is often taken after the first
IDS = st.sampled_from(THEMES)


class ThemesMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str, companies: dict[str, str]) -> None:
        super().__init__()
        with create_engine(dsn).begin() as conn:  # every sequence starts from the four fresh rows
            conn.execute(text("TRUNCATE projects"))
        self.companies = companies
        self.opened: list[Source] = []
        self.waiting: set[str] = set()
        self.taken: dict[str, str] = {}  # taxonomy -> the version taken

    @rule(theme=IDS)
    def send(self, theme):
        themes.receive_theme(PROJECT, Source(kind="theme", id=theme, label=theme, company_ids=[self.companies[theme]]), "u")
        taxonomy = theme.split(":")[0]
        if self.taken.get(taxonomy) != theme:
            self.waiting = {w for w in self.waiting if not w.startswith(f"{taxonomy}:")} | {theme}

    def _decide(self, action, theme: str) -> bool:
        """Whether the action went through; it must exactly for a theme that waits."""
        refusal = None if theme in self.waiting else Conflict if theme in self.taken.values() else NotFound
        if refusal is None:
            action(PROJECT, theme, "u")
            self.waiting.discard(theme)
            return True
        with pytest.raises(refusal):
            action(PROJECT, theme, "u")
        return False

    @rule(theme=IDS)
    def take(self, theme):
        if self._decide(themes.take_theme, theme):
            self.taken[theme.split(":")[0]] = theme

    @rule(theme=IDS)
    def drop(self, theme):
        self._decide(themes.drop_theme, theme)

    @rule()
    def open_setup(self):
        self.opened = store.get_project(PROJECT).setup.sources

    @rule()
    def save_setup_opened_earlier(self):
        """What the page did not list leaves; a version that left meanwhile does not come back."""
        try:
            save_setup(PROJECT, SetupPatch(sources=self.opened), "u")
        except Invalid:
            return
        listed = {s.id for s in self.opened}
        self.waiting &= listed
        self.taken = {k: v for k, v in self.taken.items() if v in listed}

    @invariant()
    def rules_hold(self):
        project = store.get_project(PROJECT)
        assert sorted(project.setup.themes_taken) == sorted(self.taken.values()), "T1: not exactly the version taken last of each theme"
        assert {s.id for s in project.setup.sources} == self.waiting | set(self.taken.values()), "T1: a replaced version is still a source"
        assert set(project.universe) == {self.companies[t] for t in self.taken.values()}, "T1: the companies are not those of the taken themes"


def test_project_themes(pg):
    with transaction() as session:
        companies = {t: str(ensure_universe_company(session, t.replace(":", "-"))) for t in THEMES}
    profile = settings(settings.get_profile("state-models"), max_examples=150)  # a version sent and taken after another one was
    run_state_machine_as_test(lambda: ThemesMachine(pg, companies), settings=profile)
