"""A project's add-on schemas (spec argus-projects-extras, decision 1): up to three more copies of released schemas next to
the main one. An add-on has its own rules and versions and never changes the project's `rev`; a removed entry stays in the
list so its number is not used again."""

from __future__ import annotations

from collections.abc import Collection

from arp.domains.argus.projects import rules, store
from arp.domains.argus.projects.model import Addon, Project
from arp.domains.argus.projects.schema_copy import build_copy, register_copy
from arp.domains.argus.projects.store import Conflict, Invalid, NotFound
from arp.schemas.datapoints import SchemaRef

MAX_ADDONS = 5
NO_SCHEMA = "Copy a schema first."


def _next_number(stored: list[dict]) -> int:
    """One above the highest number ever used, a removed add-on's included."""
    return max((int(a["addon_id"][1:]) for a in stored), default=0) + 1


def _check_new(project: Project, label: str, replaces: Collection[str] = ()) -> None:
    if project.schema_ref is None:
        raise Conflict(NO_SCHEMA)
    kept = [a for a in project.addons if a.addon_id not in replaces]
    if len(kept) >= MAX_ADDONS:
        raise Conflict(f"A project can have at most {MAX_ADDONS} add-on schemas.")
    if any(a.label.casefold() == label.casefold() for a in kept):
        raise Invalid("This project already has an add-on with that label.")


def add_addon(project_id: str, label: str, source_ref: SchemaRef, by: str, *, replaces: Collection[str] = ()) -> Project:
    """Registers and releases the copy, then lists it. The copy's number is read first; a second add at the same time
    finds the number taken under the row lock and gets the 409. The loser's released copy stays in the registry, unused:
    accepted, because two adds at the same moment are rare and an unused schema harms no run. The add-ons in `replaces`
    leave in the same write."""
    project = store.get_project(project_id)
    _check_new(project, label, replaces)
    number = _next_number(store.stored_addons(project_id))
    addon_id = f"a{number}"
    released = register_copy(
        source_ref, lambda source: build_copy(project_id, project.name, source, addon_id=addon_id, label=label), by)
    entry = Addon(
        addon_id=addon_id, label=label, source_schema_ref=source_ref,
        schema_ref=SchemaRef(schema_id=released.schema_id, version=released.version)).model_dump(mode="json")

    def add(stored: list[dict]) -> list[dict]:
        if _next_number(stored) != number:
            raise Conflict("Another add-on was added at the same time. Try again.")
        for old in replaces:
            stored = _replace(stored, old, removed=True)
        return [*stored, entry]

    return store.update_project(project_id, by, addons=add, require=lambda current: _check_new(current, label, replaces))


def _live(project: Project, addon_id: str) -> Addon:
    addon = project.addon(addon_id)
    if addon is None:
        raise NotFound(f"Add-on {addon_id} not found.")
    return addon


def _replace(stored: list[dict], addon_id: str, **changes) -> list[dict]:
    return [{**a, **changes} if a["addon_id"] == addon_id and not a.get("removed") else a for a in stored]


def save_addon_rules(project_id: str, addon_id: str, by: str, body: rules.RulesBody) -> Project:
    """The rules save for an add-on's schema: its next version, released, audits carried over. Nothing changed: the
    project is returned as it is."""
    project = store.get_project(project_id)
    base = _live(project, addon_id).schema_ref
    ref = rules.release_rules(base, body, by)
    if ref is None:
        return project

    def still_based_on_base(current: Project) -> None:
        if _live(current, addon_id).schema_ref != base:
            raise Conflict("The add-on's schema changed. Reload and save again.")

    return store.update_project(
        project_id, by, addons=lambda stored: _replace(stored, addon_id, schema_ref=ref.model_dump(mode="json")),
        require=still_based_on_base)


def remove_addon(project_id: str, addon_id: str, by: str) -> Project:
    """Marks the entry removed. The registry keeps the schema and its runs."""
    _live(store.get_project(project_id), addon_id)
    return store.update_project(
        project_id, by, addons=lambda stored: _replace(stored, addon_id, removed=True),
        require=lambda current: _live(current, addon_id))
