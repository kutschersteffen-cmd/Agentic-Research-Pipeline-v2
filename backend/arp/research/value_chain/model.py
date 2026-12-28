from __future__ import annotations

import csv
import functools
import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np

from arp.core.nace import sector_name

# Read-only queries on a build from `arp io build-full`; spec Appendix B:
# docs/superpowers/specs/2026-10-24-value-chain-explorer-design.md. float64 throughout, nothing rounded.

NOT_BUILT = "value chain not built: run arp io build-full and set ARP_VALUE_CHAIN_DIR"
ROW_LABELS = {
    "WA": "RoW Asia-Pacific", "WE": "RoW Europe", "WF": "RoW Africa", "WL": "RoW Americas", "WM": "RoW Middle East",
}


class NotBuilt(Exception):
    def __init__(self) -> None:
        super().__init__(NOT_BUILT)


class UnknownNode(KeyError):
    def __init__(self, node_id: str) -> None:
        super().__init__(f"unknown node '{node_id}'")

    def __str__(self) -> str:
        return self.args[0]


@dataclass(frozen=True)
class Node:
    node_id: str
    region: str
    region_label: str
    sector: str
    output_meur: float
    goods: bool
    ghg_t_per_meur: float | None
    energy_tj_per_meur: float | None
    jobs_per_meur: float | None
    va_share: float | None


@dataclass(frozen=True)
class Link:
    node: Node
    direct: float
    total: float


def region_label(code: str) -> str:
    return ROW_LABELS.get(code, code)


def _opt(cell: str) -> float | None:
    return float(cell) if cell else None


def _read_nodes(path: Path) -> list[Node]:
    with path.open(newline="") as f:
        return [
            Node(
                r["node_id"], r["region"], region_label(r["region"]), sector_name(r["sector"]),
                float(r["output_meur"]), r["goods"] == "true", _opt(r["ghg_t_per_meur"]),
                _opt(r["energy_tj_per_meur"]), _opt(r["jobs_per_meur"]), _opt(r["va_share"]),
            )
            for r in csv.DictReader(f)
        ]


class ValueChain:
    def __init__(self, directory: Path, manifest: dict) -> None:
        self.manifest = manifest
        self._nodes = _read_nodes(directory / "nodes.csv")
        self._index = {n.node_id: i for i, n in enumerate(self._nodes)}
        self._a, self._l, self._g = (np.load(directory / f"{m}.npy") for m in "ALG")
        self._x = np.array([n.output_meur for n in self._nodes])
        self._live = self._x > 0
        # position of each node in node-id string order: the tie-break of every ranked list
        self._rank = np.empty(len(self._nodes), dtype=np.int64)
        self._rank[sorted(range(len(self._nodes)), key=lambda i: self._nodes[i].node_id)] = np.arange(len(self._nodes))

    def _k(self, node_id: str) -> int:
        k = self._index.get(node_id)
        if k is None or not self._live[k]:
            raise UnknownNode(node_id)
        return k

    def _ranked(self, values: np.ndarray, candidates: np.ndarray) -> np.ndarray:
        """Candidate indices by value descending, ties by node id ascending."""
        return candidates[np.lexsort((self._rank[candidates], -values[candidates]))]

    def node(self, node_id: str) -> Node:
        return self._nodes[self._k(node_id)]

    def links(
        self, node_id: str, side: Literal["suppliers", "customers"], order: Literal["total", "direct"] = "total",
        limit: int = 10, exclude_own: bool = False,
    ) -> list[Link]:
        k = self._k(node_id)
        if side == "suppliers":
            direct, total = self._a[:, k], self._l[:, k].copy()
        else:
            direct, total = self._a[k, :] * self._x / self._x[k], self._g[k, :].copy()
        total[k] -= 1
        measure = total if order == "total" else direct
        keep = self._live & (measure > 0)
        if exclude_own:
            keep[k] = False
        top = self._ranked(measure, np.flatnonzero(keep))[:limit]
        return [Link(self._nodes[i], float(direct[i]), float(total[i])) for i in top]


_load_lock = threading.Lock()  # lru_cache lets concurrent misses each load the 1.5 GB matrices


@functools.lru_cache(maxsize=1)
def _load(directory: str, manifest_text: str) -> ValueChain:
    return ValueChain(Path(directory), json.loads(manifest_text))


def load_value_chain(directory: Path | None) -> ValueChain:
    """Cached on the manifest text, so a rebuild (new built_at or label) reloads."""
    manifest = Path(directory) / "manifest.json" if directory else None
    if manifest is None or not manifest.is_file():
        raise NotBuilt
    with _load_lock:
        return _load(str(directory), manifest.read_text())
