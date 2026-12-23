from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from arp.core.atomic_io import read_text_utf8
from arp.core.errors import NotConfigured
from arp.core.safe_path import safe_id
from arp.db.json_document_repo import JsonDocumentRepo
from arp.schemas.common import now_iso
from arp.schemas.taxonomy import DerivationMethod, Taxonomy, TaxonomyStatus
from arp.schemas.thematic import OLD_FORMAT_MESSAGE, ThemeDefinition
from arp.storage.locks import KeyedLock

# How many times new_version re-reads and re-bumps when the version it
# picked was claimed by another *process* between the read and the write
# (within this process the KeyedLock already serializes them). Bounded so
# a pathological writer can't spin here forever.
_VERSION_BUMP_ATTEMPTS = 5


class TaxonomyVersionConflict(NotConfigured):
    """A version file this store meant to create already existed -- see
    TaxonomyStore.new_version. Surfaces as a 503 via api/main.py's
    RuntimeError handler: the caller's edit was not saved and retrying is
    the right response."""


class VersionExists(ValueError):
    """The version that a new one should follow is not the latest."""


class TaxonomyStore:
    """Persistence for the taxonomy library in Postgres `app_documents`, enforcing version immutability via
    `put_if_absent` / `ON CONFLICT DO NOTHING`."""

    def __init__(self, dsn: str) -> None:
        dsn = (dsn or "").strip()
        if not dsn:
            raise ValueError("TaxonomyStore requires a dsn")
        self._versions_repo = JsonDocumentRepo(dsn, "taxonomy_versions")
        self._latest_repo = JsonDocumentRepo(dsn, "taxonomy_latest")
        self._locks = KeyedLock()

    @contextmanager
    def lock(self, taxonomy_id: str) -> Iterator[None]:
        """Serializes a read-modify-write cycle against one taxonomy."""
        with self._locks.acquire(taxonomy_id):
            yield

    @staticmethod
    def _version_key(taxonomy_id: str, version: int) -> str:
        return f"{safe_id(taxonomy_id, label='taxonomy_id')}:v{version}"

    def _write_new_version(self, taxonomy: Taxonomy) -> None:
        """Writes a version record that must not exist yet, then advances the pointer. This order matters: a crash
        between the two leaves a complete version record that `get(taxonomy_id, version)` can still read and a
        pointer that merely lags, whereas the reverse order would point at a record that isn't there."""
        inserted = self._versions_repo.put_if_absent(
            self._version_key(taxonomy.taxonomy_id, taxonomy.version),
            taxonomy.model_dump(mode="json"),
        )
        if not inserted:
            raise FileExistsError(f"Taxonomy version already exists: {taxonomy.taxonomy_id} v{taxonomy.version}")
        self._latest_repo.update(
            safe_id(taxonomy.taxonomy_id, label="taxonomy_id"),
            lambda cur: {"latest_version": max(int((cur or {}).get("latest_version", 0)), taxonomy.version)},
        )

    def create(
        self,
        name: str,
        theme: ThemeDefinition,
        derivation_method: DerivationMethod,
        source_notes: str = "",
    ) -> Taxonomy:
        taxonomy = Taxonomy(name=name, version=1, theme=theme, derivation_method=derivation_method, source_notes=source_notes)
        with self.lock(taxonomy.taxonomy_id):
            self._write_new_version(taxonomy)
        return taxonomy

    def new_version(
        self,
        taxonomy_id: str,
        theme: ThemeDefinition,
        derivation_method: DerivationMethod | None,
        source_notes: str = "",
        after: int | None = None,
    ) -> Taxonomy:
        """Appends a new version based on whatever is currently latest.
        `derivation_method=None` keeps the latest version's method (read under the same lock).
        `after` refuses with `VersionExists` when that version is not the latest any more.

        The whole read-current-then-write-next cycle is locked, so two
        concurrent edits produce v2 and v3 rather than both writing v2 and
        one edit vanishing. The retry loop covers the cross-process case
        the in-process lock can't: the exclusive create fails, and
        we re-read and bump again instead of clobbering the other writer.
        """
        with self.lock(taxonomy_id):
            for _ in range(_VERSION_BUMP_ATTEMPTS):
                current = self.get(taxonomy_id)
                if current is None:
                    raise ValueError(f"Unknown taxonomy_id: {taxonomy_id}")
                if after is not None and current.version != after:
                    raise VersionExists(f"{taxonomy_id} v{after} has a newer version already")
                updated = Taxonomy(
                    taxonomy_id=taxonomy_id,
                    name=current.name,
                    version=current.version + 1,
                    theme=theme,
                    derivation_method=derivation_method or current.derivation_method,
                    source_notes=source_notes,
                    based_on_version=current.version,
                )
                try:
                    self._write_new_version(updated)
                except FileExistsError:
                    continue
                return updated
        raise TaxonomyVersionConflict(
            f"Could not claim a new version for taxonomy {taxonomy_id} after {_VERSION_BUMP_ATTEMPTS} attempts -- "
            "another writer is creating versions concurrently. The edit was not saved; retry it."
        )

    def get(self, taxonomy_id: str, version: int | None = None) -> Taxonomy | None:
        tid = safe_id(taxonomy_id, label="taxonomy_id")
        if version is None:
            pointer = self._latest_repo.get(tid)
            if pointer is None:
                return None
            version = int(pointer["latest_version"])
        payload = self._versions_repo.get(self._version_key(tid, version))
        return Taxonomy.model_validate(payload) if payload is not None else None

    def list_versions(self, taxonomy_id: str) -> list[Taxonomy]:
        prefix = f"{safe_id(taxonomy_id, label='taxonomy_id')}:v"
        versions = []
        for key, payload in self._versions_repo.list_items():
            if not key.startswith(prefix):
                continue
            try:
                versions.append(Taxonomy.model_validate(payload))
            except ValueError as exc:
                if OLD_FORMAT_MESSAGE in str(exc):
                    raise
                continue
        return sorted(versions, key=lambda t: t.version)

    def latest_ratified(self, taxonomy_id: str) -> Taxonomy | None:
        """The highest ratified version of a taxonomy, or None."""
        ratified = [t for t in self.list_versions(taxonomy_id) if t.status == TaxonomyStatus.RATIFIED]
        return ratified[-1] if ratified else None

    def list_all(self) -> list[Taxonomy]:
        """The latest version of every taxonomy in the library."""
        latest: list[Taxonomy] = []
        for tid in self._latest_repo.list_keys():
            taxonomy = self.get(tid)
            if taxonomy is not None:
                latest.append(taxonomy)
        return latest

    def all_versions(self) -> list[Taxonomy]:
        """Every readable version of every taxonomy, in one read."""
        versions = []
        for _, payload in self._versions_repo.list_items():
            try:
                versions.append(Taxonomy.model_validate(payload))
            except ValueError as exc:
                if OLD_FORMAT_MESSAGE in str(exc):
                    raise
        return sorted(versions, key=lambda t: (t.taxonomy_id, t.version))

    def replace_draft(self, taxonomy_id: str, version: int, name: str, theme: ThemeDefinition) -> Taxonomy:
        """Rewrites a draft version in place (the Theme Builder edits one draft until it is approved). A ratified version never changes."""

        def updater(stored: dict | None) -> dict:
            if stored is None:
                raise ValueError(f"Unknown taxonomy_id/version: {taxonomy_id} v{version}")
            draft = Taxonomy.model_validate(stored)
            if draft.status == TaxonomyStatus.RATIFIED:
                raise ValueError(f"{taxonomy_id} v{version} is ratified and cannot change")
            return draft.model_copy(update={"name": name, "theme": theme}).model_dump(mode="json")

        with self.lock(taxonomy_id):
            return Taxonomy.model_validate(self._versions_repo.update(self._version_key(taxonomy_id, version), updater))

    def ratify(self, taxonomy_id: str, version: int, ratified_by: str) -> Taxonomy:
        """Marks a specific version as ratified in place -- this is a status
        change on an already-existing, already-immutable version record,
        not a new edit, so it doesn't create a new version.
        """
        with self.lock(taxonomy_id):
            taxonomy = self.get(taxonomy_id, version)
            if taxonomy is None:
                raise ValueError(f"Unknown taxonomy_id/version: {taxonomy_id} v{version}")
            ratified = taxonomy.model_copy(
                update={"status": TaxonomyStatus.RATIFIED, "ratified_by": ratified_by, "ratified_at": now_iso()}
            )
            # Besides `replace_draft`, the one write that replaces an existing version record.
            self._versions_repo.put(self._version_key(taxonomy_id, version), ratified.model_dump(mode="json"))
        return ratified


def read_taxonomy_files(root: Path, taxonomy_id: str, version: int | None = None) -> Taxonomy | None:
    """A taxonomy from a folder of version files (`<root>/<taxonomy_id>/v<n>.json` and `latest.json`), the layout of a
    golden set's own `taxonomies/` folder and of `--taxonomies-dir`. Read only: nothing here writes a file."""
    folder = root / safe_id(taxonomy_id, label="taxonomy_id")
    if version is None:
        pointer = folder / "latest.json"
        if not pointer.exists():
            return None
        version = json.loads(read_text_utf8(pointer))["latest_version"]
    path = folder / f"v{version}.json"
    return Taxonomy.model_validate_json(read_text_utf8(path)) if path.exists() else None


def ensure_taxonomy_usable_for_run(taxonomy: Taxonomy, require_ratified: bool) -> None:
    """The human curation gate (Step 0d): when require_ratified is set,
    refuses to let a run start from a taxonomy still in DRAFT status.

    Off by default (require_ratified=False) so anyone iterating on a draft
    taxonomy keeps today's workflow; a deployment that wants a hard gate
    turns it on via ARP_REQUIRE_RATIFIED_TAXONOMY. A pure function rather
    than inline router logic so the gate itself is unit-testable without
    spinning up the FastAPI app.
    """
    if not require_ratified:
        return
    if taxonomy.status != TaxonomyStatus.RATIFIED:
        raise ValueError(
            f"Taxonomy {taxonomy.taxonomy_id} v{taxonomy.version} is still {taxonomy.status.value}; ratify it "
            "first (POST /api/taxonomies/{taxonomy_id}/ratify) or disable ARP_REQUIRE_RATIFIED_TAXONOMY."
        )
