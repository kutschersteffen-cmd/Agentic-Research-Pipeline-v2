"""Theme Lab workspace save and load (spec F4-19; TW1..TW5): the real ThemeWorkspaceStore on Postgres, two taxonomies,
saved from the state the page loaded (with one field changed) or from the page's defaults, and saved with a stale version.
The F4 audit lost an uploaded authority source this way in the page; the rules below hold for the store's side of it."""

from __future__ import annotations

import itertools

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule, run_state_machine_as_test

from arp.domains.rd_lab.workspace_store import ThemeWorkspaceStore, ThemeWorkspaceUpdate, WorkspaceConflictError

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/rd_lab/workspace_store.py",)
SYNC = "6c38c77"

TAXONOMIES = ("tax_a", "tax_b")
_machines = itertools.count()  # each example gets taxonomies of its own: the tables are not emptied between examples
FIELDS = ("authority_sources", "thesis_text", "schema_config", "scope_overrides", "depth", "mnpi_doc_ids")
CHANGES = st.fixed_dictionaries({}, optional={
    "authority_sources": st.lists(st.fixed_dictionaries({"title": st.sampled_from(["IEA review", "upload.txt", "EU act"])}), max_size=3),
    "thesis_text": st.sampled_from(["", "hydrogen", "grid storage"]),
    "schema_config": st.dictionaries(st.sampled_from(["a", "b"]), st.integers(0, 3), max_size=2),
    "scope_overrides": st.dictionaries(st.sampled_from(["x", "y"]), st.sampled_from(["in", "out"]), max_size=2),
    "depth": st.integers(1, 3),
    "mnpi_doc_ids": st.lists(st.sampled_from(["d1", "d2"]), max_size=2, unique=True),
})


class WorkspaceMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        self.store = ThemeWorkspaceStore.from_dsn(dsn)
        n = next(_machines)
        self.ids = {t: f"{t}_{n}" for t in TAXONOMIES}
        self.last_version = dict.fromkeys(TAXONOMIES, 0)
        self.saved: dict[str, dict] = {}  # the fields of the last save, per taxonomy

    def get(self, taxonomy: str):
        return self.store.get(self.ids[taxonomy])

    def save(self, taxonomy: str, update, *, updated_by: str):
        return self.store.save(self.ids[taxonomy], update, updated_by=updated_by)

    def fields_of(self, taxonomy: str) -> dict:
        return self.get(taxonomy).model_dump(include=set(FIELDS))

    @initialize()
    def nothing_saved(self):
        assert all(self.get(t).version == 0 for t in TAXONOMIES)

    @rule(taxonomy=st.sampled_from(TAXONOMIES), change=CHANGES)
    def save_from_loaded(self, taxonomy, change):
        """The page that loaded the workspace saves it back with some fields changed: nothing else may change (TW5)."""
        loaded = self.get(taxonomy)
        others = {t: self.get(t).model_dump(mode="json") for t in TAXONOMIES if t != taxonomy}
        sent = {**loaded.model_dump(exclude={"taxonomy_id", "version", "updated_by", "updated_at"}), **change}
        saved = self.save(taxonomy, ThemeWorkspaceUpdate(expected_version=loaded.version, **sent), updated_by="analyst1")
        again = self.fields_of(taxonomy)
        assert again == {k: saved.model_dump()[k] for k in FIELDS} or "TW1" in KNOWN_BROKEN, f"TW1: {taxonomy} loads {again}, saved {saved}"
        expected = {**self.fields_of_dict(loaded), **change}
        assert again == expected or "TW5" in KNOWN_BROKEN, f"TW5: saving {list(change)} changed other fields: {again} is not {expected}"
        assert saved.version == loaded.version + 1 or "TW3" in KNOWN_BROKEN, f"TW3: version {loaded.version} -> {saved.version}"
        for t, before in others.items():
            assert self.get(t).model_dump(mode="json") == before or "TW4" in KNOWN_BROKEN, f"TW4: saving {taxonomy} changed {t}"
        self.saved[taxonomy] = again

    @rule(taxonomy=st.sampled_from(TAXONOMIES), change=CHANGES)
    def save_from_defaults(self, taxonomy, change):
        """A page that never loaded the stored state saves its defaults: the store keeps what it is sent, and loads it back."""
        current = self.get(taxonomy)
        self.save(taxonomy, ThemeWorkspaceUpdate(expected_version=current.version, **change), updated_by="analyst1")
        sent = ThemeWorkspaceUpdate(expected_version=0, **change)
        assert self.fields_of(taxonomy) == self.fields_of_dict(sent) or "TW1" in KNOWN_BROKEN, f"TW1: {taxonomy} does not load what it saved"
        self.saved[taxonomy] = self.fields_of(taxonomy)

    @rule(taxonomy=st.sampled_from(TAXONOMIES), change=CHANGES, behind=st.integers(1, 2))
    def save_with_stale_version(self, taxonomy, change, behind):
        current = self.get(taxonomy)
        stale = current.version + behind if behind % 2 else max(current.version - 1, 0) if current.version else current.version + behind
        before = self.get(taxonomy).model_dump(mode="json")
        refused = False
        try:
            self.save(taxonomy, ThemeWorkspaceUpdate(expected_version=stale, **change), updated_by="analyst2")
        except WorkspaceConflictError:
            refused = True
        assert refused or "TW2" in KNOWN_BROKEN, f"TW2: a save expecting version {stale} was accepted at version {current.version}"
        assert refused or stale == current.version or "TW2" in KNOWN_BROKEN
        if refused:
            assert self.get(taxonomy).model_dump(mode="json") == before or "TW2" in KNOWN_BROKEN, "TW2: a refused save changed the workspace"

    @staticmethod
    def fields_of_dict(workspace) -> dict:
        return workspace.model_dump(include=set(FIELDS))

    @invariant()
    def tw3_version_never_goes_down(self):
        for t in TAXONOMIES:
            now = self.get(t).version
            assert now >= self.last_version[t] or "TW3" in KNOWN_BROKEN, f"TW3: {t} went from version {self.last_version[t]} to {now}"
            self.last_version[t] = now

    @invariant()
    def tw1_a_reload_shows_the_last_save(self):
        for t, fields in self.saved.items():
            assert self.fields_of(t) == fields or "TW1" in KNOWN_BROKEN, f"TW1: {t} reloads {self.fields_of(t)}, last saved {fields}"


def test_theme_workspace(pg):
    run_state_machine_as_test(lambda: WorkspaceMachine(pg), settings=settings.get_profile("state-models"))
