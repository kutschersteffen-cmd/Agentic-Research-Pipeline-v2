"""How similar two categories are, in two meanings: companies word them alike, or name both more often than chance would give."""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel

_ROUNDS = 60


class Similarity(BaseModel):
    """Categories stand in the order of `KEYS`."""

    pairs: list[list[int]]  # row i holds the similarity to the categories 0 to i-1, times 100
    positions: list[tuple[float, float]]  # 0 to 1; close means similar
    merges: list[tuple[int, int, float]]  # which two groups join next, at which height; groups count on from the categories (as in scipy)


class CoNaming(Similarity):
    both: list[list[int]]  # companies that name both
    by_chance: list[list[int]]  # how many would if risks did not go together


def by_wording(vectors: np.ndarray, first_category: np.ndarray, count: int) -> Similarity:
    """`first_category` of each statement, -1 when it has none."""
    centres = _unit(np.array([vectors[first_category == c].sum(axis=0) for c in range(count)]))
    own = _unit(centres - centres.mean(axis=0))  # what is said about every risk says nothing about one
    return _similarity(own @ own.T, own)


def by_naming(names: np.ndarray) -> CoNaming:
    """`names`: companies x categories, 1 when the company names the category."""
    chance = _chance(names)
    surprise = (names - chance) / np.sqrt((chance * (1 - chance)).clip(0.01))
    with np.errstate(invalid="ignore", divide="ignore"):
        alike = np.nan_to_num(np.corrcoef(surprise.T))
    found = _similarity(alike, _unit(alike))
    return CoNaming(**dict(found), both=_lower(names.T @ names), by_chance=_lower(chance.T @ chance))


def _chance(names: np.ndarray) -> np.ndarray:
    """The chance that a company names a category, from how long its list is and how common the category is (a Rasch model)."""
    def log_odds(sums: np.ndarray, of: int) -> np.ndarray:
        return np.log((sums + 0.5) / (of - sums + 0.5))

    per_company, per_category = names.sum(axis=1), names.sum(axis=0)
    company, category = log_odds(per_company, names.shape[1]), log_odds(per_category, names.shape[0])

    def chances() -> np.ndarray:
        return 1 / (1 + np.exp(-(company[:, None] + category[None] - company.mean()).clip(-30, 30)))

    for _ in range(_ROUNDS):
        now = chances()
        company = company + 0.7 * (per_company - now.sum(axis=1)) / (now * (1 - now)).sum(axis=1).clip(0.3)
        now = chances()
        category = category + 0.7 * (per_category - now.sum(axis=0)) / (now * (1 - now)).sum(axis=0).clip(0.3)
    return chances()


def _similarity(alike: np.ndarray, points: np.ndarray) -> Similarity:
    from scipy.cluster.hierarchy import linkage

    merges = [(int(a), int(b), round(float(h), 3)) for a, b, h, _ in linkage(points, "ward", optimal_ordering=True)]
    return Similarity(pairs=_lower(alike * 100), positions=positions(1 - alike, 7), merges=merges)


def positions(distance: np.ndarray, neighbours: int) -> list[tuple[float, float]]:
    """Points in a plane, close when the distance is small."""
    from sklearn.manifold import TSNE

    count = len(distance)
    if count < 4:
        return [(i / max(1, count - 1), 0.5) for i in range(count)]
    distance = np.clip((distance + distance.T) / 2, 0, None)
    np.fill_diagonal(distance, 0)
    found = TSNE(2, metric="precomputed", init="random", perplexity=min(neighbours, (count - 1) / 3), random_state=3, max_iter=2000).fit_transform(distance)
    low, high = np.percentile(found, [1, 99], axis=0)  # a few outliers would press all others together
    placed = ((found - low) / np.maximum(high - low, 1e-9) * 0.94 + 0.03).clip(0, 1)
    return [(round(float(x), 3), round(float(y), 3)) for x, y in placed]


def company_positions(names: np.ndarray) -> list[tuple[float, float]]:
    """Companies that name the same risks stand close; a rare risk counts more than one everybody names."""
    rarity = np.log(len(names) / np.maximum(names.sum(axis=0), 1))
    points = _unit(names * rarity)
    return positions(1 - points @ points.T, 25)


def _unit(rows: np.ndarray) -> np.ndarray:
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-9)


def _lower(square: np.ndarray) -> list[list[int]]:
    return [[int(round(v)) for v in row[:i]] for i, row in enumerate(square.tolist())]
