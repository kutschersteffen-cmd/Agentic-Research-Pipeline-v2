"""docker-compose.yml: every directory the app creates at startup, and the ones it writes to later (desk uploads,
review quality and analytics, value-chain recipes, scorecards), is a volume that the backend and the worker share,
and the image creates its mount point (audit B4-04)."""

from pathlib import Path
from unittest import mock

import yaml

from arp.config import REPO_ROOT, Settings

COMPOSE = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text())
DOCKERFILE = (REPO_ROOT / "backend" / "Dockerfile").read_text()
# Written at runtime, not made at startup. Their field defaults are read, because the tests redirect some of them.
WRITTEN_LATER = ("desk_uploads_dir", "review_quality_dir", "review_analytics_dir", "value_chain_recipes_dir", "scorecards_dir")


def _mounts(service: str) -> dict[str, str]:
    """container path -> volume name, for the named volumes of a service."""
    pairs = (v.split(":")[:2] for v in COMPOSE["services"][service]["volumes"] if not v.startswith("."))
    return {path: name for name, path in pairs}


def _startup_dirs() -> set[str]:
    made: list[Path] = []
    with mock.patch.object(Path, "mkdir", lambda self, *a, **k: made.append(self)):
        Settings().ensure_dirs()
    written = [Settings.model_fields[n].default for n in WRITTEN_LATER]
    return {"/app/" + p.relative_to(REPO_ROOT).as_posix() for p in [*made, *written]}


def test_every_startup_dir_is_a_shared_volume():
    backend, worker = _mounts("backend"), _mounts("worker")
    assert backend == worker
    assert _startup_dirs() <= set(backend)


def test_volumes_are_declared_and_made_by_the_image():
    declared = set(COMPOSE["volumes"])
    mounts = _mounts("backend")
    assert set(mounts.values()) <= declared
    assert all(path in DOCKERFILE for path in mounts if path.startswith("/app/") and "/.cache" not in path)
