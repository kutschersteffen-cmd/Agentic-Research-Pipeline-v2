"""Groups the statements of one category by how they are worded, each group shown by its most typical heading."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

_ENOUGH_STATEMENTS = 60
_FEWEST_COMPANIES = 6
_THE_SAME = 0.8  # two groups whose centres are this alike say the same thing


def group(vectors: np.ndarray, companies: Sequence[str]) -> np.ndarray:
    """The number of the group of each statement, the group with the most companies first."""
    found = _split(vectors, np.asarray(companies)) if len(vectors) >= _ENOUGH_STATEMENTS else np.zeros(len(vectors), int)
    sizes = {g: len(set(np.asarray(companies)[found == g])) for g in set(found.tolist())}
    order = {g: i for i, g in enumerate(sorted(sizes, key=lambda g: -sizes[g]))}
    return np.array([order[g] for g in found.tolist()], int)


def most_typical(vectors: np.ndarray, headings: Sequence[str]) -> int:
    """The statement closest to the middle of its group; one with a readable heading when there is one."""
    order = np.argsort(-(vectors @ vectors.mean(axis=0)))
    return int(next((i for i in order if 35 <= len(headings[i]) <= 150 and headings[i][:1].isupper()), order[0]))


def _split(vectors: np.ndarray, companies: np.ndarray) -> np.ndarray:
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score

    best_score, best = 0.0, np.zeros(len(vectors), int)
    for count in range(2, 7):
        found = KMeans(count, n_init=4, random_state=0).fit(vectors).labels_
        if min(len(set(companies[found == g])) for g in range(count)) < _FEWEST_COMPANIES:
            continue
        score = silhouette_score(vectors, found, sample_size=min(900, len(vectors)), random_state=0)
        if score > best_score + 0.004:
            best_score, best = score, found
    return _merge_alike(vectors, best)


def _merge_alike(vectors: np.ndarray, groups: np.ndarray) -> np.ndarray:
    groups = groups.copy()
    while len(names := sorted(set(groups.tolist()))) > 1:
        centres = np.array([vectors[groups == g].mean(axis=0) for g in names])
        centres /= np.maximum(np.linalg.norm(centres, axis=1, keepdims=True), 1e-9)
        alike = centres @ centres.T
        np.fill_diagonal(alike, 0)
        a, b = np.unravel_index(alike.argmax(), alike.shape)
        if alike[a, b] < _THE_SAME:
            break
        groups[groups == names[b]] = names[a]
    return groups
