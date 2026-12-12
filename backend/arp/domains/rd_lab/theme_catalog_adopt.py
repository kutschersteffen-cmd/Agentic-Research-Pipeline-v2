"""Adopting reviewed theme definitions from files (spec theme-catalog-adopt): `arp theme-catalog adopt <folder> --by <name>`.

Each `*.json` file of the folder is a `ThemeDefinition`. Adopting one makes (or reuses) a taxonomy version holding it,
starts that version's theme graph, ratifies it when no graph proposal is open, links the catalog candidate of the same
name to the taxonomy and tracks it. Running it again with unchanged files writes nothing but a missing `tracked` mark.
"""

from __future__ import annotations

import contextlib
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from arp.db.fields import SchemaRegistry
from arp.domains.rd_lab.theme_catalog import CatalogError, Row, find_candidate, import_rows, load_records, track_candidate
from arp.domains.rd_lab.theme_graph import GraphExists, init_graph
from arp.domains.rd_lab.theme_graph_review import open_proposal_count
from arp.research.taxonomy_schema import build_taxonomy_schema
from arp.schemas.taxonomy import DerivationMethod, Taxonomy, TaxonomyStatus
from arp.schemas.thematic import ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

SOURCE = "arp-theme-definition"
ADOPTED, UNCHANGED, LEFT_DRAFT, SKIPPED = "adopted", "unchanged", "left draft", "skipped"
Echo = Callable[[str], None]


@dataclass
class Summary:
    files: int
    counts: Counter = field(default_factory=Counter)  # outcome -> number of files

    @property
    def skipped(self) -> int:
        return self.counts[SKIPPED]

    def line(self) -> str:
        c = self.counts
        return (f"adopt: {c[ADOPTED]} adopted, {c[UNCHANGED]} unchanged, {c[LEFT_DRAFT]} left draft, "
                f"{self.skipped} skipped of {self.files} files")


def read_definition(path: Path) -> ThemeDefinition:
    """The definition in `path`; raises `CatalogError(<reason>)` when it cannot be adopted (spec decision 1)."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise CatalogError(f"cannot read: {e}") from e
    try:
        theme = ThemeDefinition.model_validate_json(text)
    except ValidationError as e:
        first = e.errors()[0]
        raise CatalogError(f"not a theme definition: {'.'.join(map(str, first['loc'])) or '__root__'}: {first['msg']}") from e
    for activity in theme.activities:
        if not activity.human_approved:
            raise CatalogError(f"activity '{activity.name}' is not approved")
    for activity, raw in zip(theme.activities, json.loads(text).get("activities", []), strict=True):
        if not raw.get("activity_id"):  # a generated id would make every run look like a change
            raise CatalogError(f"activity '{activity.name}' has no activity_id")
    return theme


def _content(theme: ThemeDefinition) -> dict:
    return theme.model_dump(mode="json", exclude={"theme_id", "created_at"})


def pick_version(store: TaxonomyStore, taxonomy_id: str | None, theme: ThemeDefinition, notes: str) -> Taxonomy:
    """Spec decision 2: the latest ratified version or the latest draft when it holds this theme, else a new version."""
    if taxonomy_id is None:
        return store.create(theme.name, theme, DerivationMethod.MANUAL, notes)
    latest = store.get(taxonomy_id)
    if latest is None:
        raise CatalogError(f"unknown taxonomy {taxonomy_id}")
    drafts = [latest] if latest.status == TaxonomyStatus.DRAFT else []
    same = next((t for t in [store.latest_ratified(taxonomy_id), *drafts] if t and _content(t.theme) == _content(theme)), None)
    return same or store.new_version(taxonomy_id, theme, DerivationMethod.MANUAL, notes)


def ratify(dsn: str, store: TaxonomyStore, taxonomy: Taxonomy, by: str, warn: Echo) -> Taxonomy:
    """As `arp taxonomy ratify`: the version's schema is registered, and a failure there does not undo the ratify."""
    ratified = store.ratify(taxonomy.taxonomy_id, taxonomy.version, by)
    try:
        SchemaRegistry(dsn).save(build_taxonomy_schema(ratified))
    except Exception as e:  # noqa: BLE001
        warn(f"Could not register the schema: {e}")
    return ratified


def adopt_file(dsn: str, store: TaxonomyStore, path: Path, by: str, warn: Echo) -> tuple[str, str]:
    """Adopts one file; returns the outcome (`ADOPTED`, `UNCHANGED` or `LEFT_DRAFT`) and the line to print."""
    theme = read_definition(path)
    known = find_candidate(load_records(dsn), theme.name)
    taxonomy = pick_version(store, known["taxonomy_id"] if known else None, theme, f"adopted from {path.name}")
    outcome, open_items = UNCHANGED, 0
    if taxonomy.status == TaxonomyStatus.DRAFT:
        with contextlib.suppress(GraphExists):  # the draft is being reused
            init_graph(taxonomy, by)
        open_items = open_proposal_count(taxonomy)
        outcome = LEFT_DRAFT if open_items else ADOPTED
        if not open_items:
            taxonomy = ratify(dsn, store, taxonomy, by, warn)
    import_rows(dsn, [Row(theme.name, SOURCE, path.name, theme.description, taxonomy_id=taxonomy.taxonomy_id)])
    candidate = find_candidate(load_records(dsn), theme.name)
    candidate_id = candidate["candidate_id"]
    if not candidate.get("tracked") and store.latest_ratified(taxonomy.taxonomy_id):  # tracking again would rewrite the record
        track_candidate(dsn, store, candidate_id)
    where = f"{candidate_id} -> {taxonomy.taxonomy_id} v{taxonomy.version}"
    lines = {
        ADOPTED: f"{where} ({len(theme.activities)} activities, tracked)",
        UNCHANGED: f"{where} (tracked)",
        LEFT_DRAFT: f"{where}: {open_items} graph proposals open",
    }
    return outcome, f"{outcome} {lines[outcome]}"


def adopt_folder(dsn: str, store: TaxonomyStore, folder: str, by: str, echo: Echo, warn: Echo) -> Summary:
    """Adopts every `*.json` file of `folder` in file-name order, echoing one line per file; one file failing does not stop the rest."""
    paths = sorted(p for p in Path(folder).glob("*.json") if p.is_file())
    if not paths:
        raise CatalogError(f"no theme definitions in {folder}")
    summary = Summary(len(paths))
    for path in paths:
        try:
            outcome, line = adopt_file(dsn, store, path, by, warn)
        except CatalogError as e:
            outcome, line = SKIPPED, f"skipped {path.name}: {e}"
        echo(line)
        summary.counts[outcome] += 1
    return summary
