"""The co-movement numbers behind the theme trend, and the price sources (spec theme-comovement)."""

import sys
import types
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from arp.research import comovement as comove_mod
from arp.research.price_data import CsvPriceSource, YFinancePriceSource

END = "2026-10-30"
COLS = ["ACWI", "HOME1", "HOME2", "A1", "A2", "A3", "A4", "B1", "B2"]


def _fixture_columns():
    rng = np.random.default_rng(0)
    m, h1, h2 = (rng.normal(0.0, 0.02, 159) for _ in range(3))
    t = rng.normal(0.0, 0.03, 159)
    a = [rng.normal(0.0, 0.02, 159) for _ in range(4)]
    b = [rng.normal(0.0, 0.03, 159) for _ in range(2)]
    rets = {"ACWI": m, "HOME1": h1, "HOME2": h2}
    rets |= {f"A{i + 1}": m + h1 + t + n for i, n in enumerate(a)}
    rets |= {f"B{i + 1}": m + h2 + n for i, n in enumerate(b)}
    prices = {k: np.concatenate([[100.0], 100.0 * np.cumprod(1 + r)]) for k, r in rets.items()}
    dates = [(date(2026, 10, 30) - timedelta(weeks=159 - i)).isoformat() for i in range(160)]
    return dates, prices, m


def _write_prices(path, blank=None, drop=()):
    dates, prices, _ = _fixture_columns()
    cols = [c for c in COLS if c not in drop]
    lines = ["date," + ",".join(cols)]
    for i, d in enumerate(dates):
        cells = ["" if blank and c in blank and i < blank[c] else repr(float(prices[c][i])) for c in cols]
        lines.append(d + "," + ",".join(cells))
    path.write_text("\n".join(lines) + "\n")
    return path


SYMBOLS = {"a1": ("A1", "HOME1"), "a2": ("A2", "HOME1"), "a3": ("A3", "HOME1"), "a4": ("A4", "HOME1"),
           "b1": ("B1", "HOME2"), "b2": ("B2", "HOME2")}


def _write_symbols(path, rows=None):
    rows = list(SYMBOLS.items()) if rows is None else rows
    path.write_text("company_id,symbol,home_index\n" + "".join(f"{c},{s},{h}\n" for c, (s, h) in rows))
    return path


# --- the happy path (AC-1 .. AC-13, AC-33, AC-40, AC-41) ---


# --- inputs ---



# --- the symbols file ---

@pytest.mark.parametrize("rows,message", [
    ({"b1": ("B1", "A1")}, "Control A1 is also a stock in the run."),
    ({"a1": ("ACWI", "HOME1")}, "Control ACWI is also a stock in the run."),
    ({"a3": ("A3", "")}, "Stock a3 has no home_index."),
])
def test_ac22_ac23_ac27_symbol_refusals(tmp_path, rows, message):
    sym = _write_symbols(tmp_path / "s.csv", list({**SYMBOLS, **rows}.items()))
    with pytest.raises(comove_mod.ComoveRefused, match=f"^{message}$"):
        comove_mod._read_symbols(sym, set(SYMBOLS))


def test_ac26_ac28_bad_columns_and_a_duplicate_row(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "bad.csv").write_text("company_id,ticker\na1,A1\n")
    _write_symbols(tmp_path / "sym.csv", [*SYMBOLS.items(), ("a3", SYMBOLS["a3"])])
    for file, message in (("bad.csv", "bad.csv: needs columns company_id, symbol, home_index."),
                          ("sym.csv", "sym.csv: company_id a3 appears twice.")):
        with pytest.raises(comove_mod.ComoveRefused) as e:
            comove_mod._read_symbols(file, set(SYMBOLS))
        assert e.value.args[0] == message


def test_unknown_ids_are_ignored_before_checks(tmp_path):
    sym = _write_symbols(tmp_path / "s.csv", [*SYMBOLS.items(), ("zz", ("A1", "")), ("zz", ("ACWI", "A2"))])
    assert comove_mod._read_symbols(sym, set(SYMBOLS)) == SYMBOLS


def test_ac11_ac12_basket_tests():
    _, prices, m = _fixture_columns()
    rets = {c: p[1:] / p[:-1] - 1 for c, p in prices.items()}
    rows = np.array([comove_mod._residualise(rets[c], m, rets[h])[-156:] for c, h in (SYMBOLS[k] for k in ("a1", "a2", "a3", "b1"))])
    theme = comove_mod._basket_tests(rows)
    assert theme["mean_resid_corr"] > theme["null_p95"] and theme["p_value"] == pytest.approx(1 / 501)
    assert theme["complete_weeks"] == 156 and theme["mp_lambda_plus"] == pytest.approx(1.3459, abs=1e-4)
    assert theme["factors_above_noise"] == 1 and theme["eigenvalues"] == sorted(theme["eigenvalues"], reverse=True)


# --- price sources (AC-35 .. AC-38) ---

def test_ac35_ac36_weekly_and_monthly_csv(tmp_path):
    path = _write_prices(tmp_path / "p.csv")
    _, _, m = _fixture_columns()
    src = CsvPriceSource(path)
    for panel in (src.get_weekly_returns(["ACWI"], "2023-01-01", END), src.get_monthly_returns(["ACWI"], "2023-01-01", END)):
        assert len(panel.period_ends) == 160 and panel.period_ends[-1] == END
        assert panel.returns["ACWI"][0] is None
        assert panel.returns["ACWI"][1] == pytest.approx(m[0], abs=1e-9)


def test_ac37_monthly_missing_column_still_raises(tmp_path):
    with pytest.raises(ValueError):
        CsvPriceSource(_write_prices(tmp_path / "p.csv")).get_monthly_returns(["NOPE"], "2023-01-01", END)


def test_weekly_missing_column_is_all_none(tmp_path):
    panel = CsvPriceSource(_write_prices(tmp_path / "p.csv")).get_weekly_returns(["NOPE"], "2026-10-01", END)
    assert panel.returns["NOPE"] == [None] * len(panel.period_ends)


def test_ac38_yfinance_weekly(monkeypatch):
    days = pd.bdate_range("2026-10-19", "2026-10-30")
    closes = [100.0 if d.isoformat()[:10] == "2026-10-23" else 110.0 if d.isoformat()[:10] == "2026-10-30" else 99.0
              for d in days]
    frame = pd.DataFrame({"Close": closes}, index=days)
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=lambda *a, **k: frame))
    panel = YFinancePriceSource().get_weekly_returns(["X"], "2026-10-19", END)
    assert panel.period_ends == ["2026-10-23", "2026-10-30"]
    assert panel.returns["X"][1] == pytest.approx(0.1, abs=1e-9)


# --- method pieces with known answers ---

def test_shuffle_keeps_gaps_in_place():
    e = np.array([[1.0, np.nan, 3.0, 4.0], [np.nan, 2.0, 5.0, 1.0]])
    out = comove_mod._shuffle(e, np.random.default_rng(0))
    assert np.array_equal(np.isnan(out), np.isnan(e))
    assert sorted(out[0][~np.isnan(out[0])]) == [1.0, 3.0, 4.0]


def test_eigenvalues_need_twice_as_many_weeks_as_members():
    rng = np.random.default_rng(1)
    short = comove_mod._eigen(rng.normal(size=(5, 9)))
    assert short == (9, None, None, None)
    weeks, eig, mp, above = comove_mod._eigen(rng.normal(size=(3, 10)))
    assert weeks == 10 and len(eig) == 3 and mp == pytest.approx((1 + np.sqrt(3 / 10)) ** 2)


def _pearson(a, b):
    both = np.isfinite(a) & np.isfinite(b)
    return np.corrcoef(a[both], b[both])[0, 1]


def test_mean_corr_matches_pairwise_pearson_with_gaps():
    rng = np.random.default_rng(3)
    rows = rng.normal(size=(5, 40))
    rows[rng.random(rows.shape) < 0.2] = np.nan
    pairs = [_pearson(rows[i], rows[j]) for i in range(5) for j in range(i + 1, 5)]
    assert comove_mod._mean_corr(rows) == pytest.approx(np.mean(pairs), abs=1e-12)


def test_window_has_all_weeks_for_a_midweek_end():
    """Factory review finding 1: a non-Friday --end must still give `weeks` returns."""
    from arp.research.price_data import PricePanel

    class _Fridays:
        def get_weekly_returns(self, tickers, start, end):
            d, ends = date(2020, 1, 3), []
            while d.isoformat() <= end:
                if d.isoformat() >= start:
                    ends.append(d.isoformat())
                d += timedelta(weeks=1)
            return PricePanel(period_ends=ends, returns={t: [None] + [0.01] * (len(ends) - 1) for t in tickers},
                              source="stub")

    for end in ("2026-10-30", "2026-10-28"):
        returns, _ = comove_mod._window(_Fridays(), ["ACWI"], end, 156)
        assert np.isfinite(returns["ACWI"]).sum() == 156, end
