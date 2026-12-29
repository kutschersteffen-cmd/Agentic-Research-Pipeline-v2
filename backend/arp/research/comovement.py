"""Co-movement of a basket of stocks from weekly returns, once ACWI and each home index are removed: the numbers of
the theme trend. Every number is computed here in numpy; no model call."""

from __future__ import annotations

import csv
import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from arp.research.price_data import PriceDataSource

ACWI = "ACWI"
DRAWS = 500
_BASKET_NUMBERS = ("mean_resid_corr", "null_mean", "null_p95", "p_value", "complete_weeks", "eigenvalues",
                   "mp_lambda_plus", "factors_above_noise")
_COLUMNS = ("company_id", "symbol", "home_index")


class ComoveRefused(Exception):
    """The input cannot be used; `args[0]` is the message for the user."""


def _residualise(r: np.ndarray, m: np.ndarray, h: np.ndarray) -> np.ndarray:
    """Residual of OLS r ~ [1, m, h] on weeks where all three exist; NaN elsewhere."""
    ok = np.isfinite(r) & np.isfinite(m) & np.isfinite(h)
    e = np.full_like(r, np.nan)
    if ok.sum() > 3:
        x = np.column_stack([np.ones(ok.sum()), m[ok], h[ok]])
        coef, *_ = np.linalg.lstsq(x, r[ok], rcond=None)
        e[ok] = r[ok] - x @ coef
    return e


def _mean_corr(rows: np.ndarray) -> float | None:
    """Mean Pearson correlation over all row pairs, each pair on its shared weeks (as `_corr`, vectorised)."""
    m = np.isfinite(rows).astype(float)
    z = np.where(m > 0, rows, 0.0)
    n = m @ m.T
    with np.errstate(invalid="ignore", divide="ignore"):
        sx = z @ m.T  # sx[i, j]: sum of row i over weeks shared with row j
        cov = z @ z.T - sx * sx.T / n
        var = (z * z) @ m.T - sx * sx / n
        r = cov / np.sqrt(var * var.T)
    pair = np.triu(np.ones_like(n, dtype=bool), 1) & (n >= 3) & (np.minimum(var, var.T) > 1e-12 * n)
    vals = r[pair]
    return float(vals.mean()) if vals.size else None


def _shuffle(rows: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Each row's observed values permuted among that row's observed weeks; gaps stay put."""
    out = rows.copy()
    for row in out:
        obs = np.isfinite(row)
        row[obs] = rng.permutation(row[obs])
    return out


def _eigen(rows: np.ndarray) -> tuple[int, list[float] | None, float | None, int | None]:
    """(complete_weeks, top-5 eigenvalues, Marchenko-Pastur lambda+, count above it); None when T < 2N."""
    complete = np.isfinite(rows).all(axis=0)
    t, n = int(complete.sum()), len(rows)
    if t < 2 * n:
        return t, None, None, None
    corr = np.corrcoef(rows[:, complete])
    if not np.isfinite(corr).all():  # a member with a constant residual on the complete weeks
        return t, None, None, None
    eig = sorted(np.linalg.eigvalsh(corr).tolist(), reverse=True)
    mp = (1 + math.sqrt(n / t)) ** 2
    return t, eig[:5], mp, sum(v > mp for v in eig)


def _basket_tests(rows: np.ndarray) -> dict:
    observed = _mean_corr(rows)
    rng = np.random.default_rng(0)
    draws = [d for _ in range(DRAWS) if (d := _mean_corr(_shuffle(rows, rng))) is not None]
    t, eig, mp, above = _eigen(rows)
    nulls = observed is None or not draws
    out = {
        "mean_resid_corr": observed,
        "null_mean": None if nulls else float(np.mean(draws)),
        "null_p95": None if nulls else float(np.percentile(draws, 95)),
        "p_value": None if nulls else (1 + sum(d >= observed for d in draws)) / (len(draws) + 1),
        "complete_weeks": t, "eigenvalues": eig, "mp_lambda_plus": mp, "factors_above_noise": above,
    }
    assert tuple(out) == _BASKET_NUMBERS
    return out


def _read_symbols(path: str | Path, described: set[str]) -> dict[str, tuple[str, str]]:
    with Path(path).open(newline="") as fh:
        reader = csv.DictReader(fh)
        if not set(_COLUMNS) <= set(reader.fieldnames or []):
            raise ComoveRefused(f"{path}: needs columns company_id, symbol, home_index.")
        rows = [{k: (r.get(k) or "").strip() for k in _COLUMNS} for r in reader]
    kept: dict[str, tuple[str, str]] = {}
    for r in sorted((r for r in rows if r["company_id"] in described and r["symbol"]), key=lambda r: r["company_id"]):
        if r["company_id"] in kept:
            raise ComoveRefused(f"{path}: company_id {r['company_id']} appears twice.")
        kept[r["company_id"]] = (r["symbol"], r["home_index"])
    for cid, (_, home) in kept.items():
        if not home:
            raise ComoveRefused(f"Stock {cid} has no home_index.")
    stock_symbols = {s for s, _ in kept.values()}
    for _, (symbol, home) in kept.items():
        if symbol == ACWI:
            raise ComoveRefused(f"Control {ACWI} is also a stock in the run.")
        if home in stock_symbols:
            raise ComoveRefused(f"Control {home} is also a stock in the run.")
    return kept


def _window(prices: PriceDataSource, tickers: list[str], end: str, weeks: int) -> tuple[dict[str, np.ndarray], str]:
    start = (date.fromisoformat(end) - timedelta(weeks=weeks + 1)).isoformat()  # one spare row for a mid-week end
    panel = prices.get_weekly_returns(tickers, start, end)
    keep = [i for i, d in enumerate(panel.period_ends) if d <= end][-weeks:]
    keep = [i for i in keep if i > 0]  # index 0 has no prior week to return from
    out = {t: np.array([panel.returns.get(t, [None] * len(panel.period_ends))[i] for i in keep], dtype=float)
           for t in tickers}
    return out, panel.source
