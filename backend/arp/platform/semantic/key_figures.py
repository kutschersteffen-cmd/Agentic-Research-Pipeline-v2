"""The key figures ARP works out from stored company figures (spec key-figures): one fixed formula each, so a margin or a return never depends
on what a model takes it to be. A formula names stored figures and other key figures; `average(x)` is the mean of the balance at the end and
at the start of the fiscal year. `key_figure_values` does the calculation."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from functools import cache

# What the formulas call the stored figures, and the name every source stores them under.
STORED = {
    "revenue": "Revenue", "gross_profit": "Gross profit", "operating_income": "Operating income", "depreciation": "Depreciation and amortization",
    "net_income": "Net income", "income_tax": "Income tax", "income_before_tax": "Income before tax", "interest_expense": "Interest expense",
    "rnd": "R&D", "capex": "Capex", "free_cash_flow": "Free cash flow", "dividends": "Dividends paid", "equity": "Equity",
    "total_assets": "Total assets", "current_assets": "Current assets", "current_liabilities": "Current liabilities",
    "total_debt": "Total debt", "net_debt": "Net debt",
}  # fmt: skip


@dataclass(frozen=True)
class KeyFigure:
    id: str
    name: str
    formula: str  # a key figure inside a formula counts as a fraction, not in percent
    unit: str  # "%", "x" (how many times), or "" for an amount in the currency of its inputs
    says: str
    synonyms: tuple[str, ...] = ()
    small_divisor: bool = False  # the divisor may be a tiny part of total assets, as a small interest expense is
    only_if: tuple[str, float, float] | None = None  # an input and the range outside which the figure has no meaning


KEY_FIGURES: tuple[KeyFigure, ...] = (
    KeyFigure("gross_margin", "Gross margin", "gross_profit / revenue", "%", "What is left of revenue after the cost of goods sold", ("Bruttomarge", "gross profit margin")),
    KeyFigure("ebitda", "EBITDA", "operating_income + depreciation", "", "Operating income before depreciation and amortization, not adjusted for one-offs"),
    KeyFigure("ebitda_margin", "EBITDA margin", "ebitda / revenue", "%", "EBITDA as a share of revenue", ("EBITDA-Marge",)),
    KeyFigure("ebit_margin", "EBIT margin", "operating_income / revenue", "%", "Operating income as a share of revenue",
              ("operating margin", "operating profit margin", "operating income margin", "EBIT-Marge", "operative Marge")),
    KeyFigure("net_margin", "Net margin", "net_income / revenue", "%", "Net income as a share of revenue",
              ("net profit margin", "net income margin", "profit margin", "Nettomarge", "Nettogewinnmarge", "Umsatzrendite")),
    KeyFigure("fcf_margin", "Free cash flow margin", "free_cash_flow / revenue", "%", "Free cash flow as a share of revenue", ("FCF margin", "Free-Cashflow-Marge")),
    KeyFigure("rnd_ratio", "R&D ratio", "rnd / revenue", "%", "R&D expense as a share of revenue", ("R&D intensity", "R&D to revenue", "Forschungsquote", "F&E-Quote")),
    KeyFigure("capex_ratio", "Capex ratio", "capex / revenue", "%", "Capital expenditure as a share of revenue",
              ("capex intensity", "capital intensity", "capex to revenue", "Investitionsquote")),
    KeyFigure("tax_rate", "Effective tax rate", "income_tax / income_before_tax", "%", "Income tax as a share of income before tax",
              ("tax rate", "effektiver Steuersatz", "effektive Steuerquote", "Steuerquote")),
    KeyFigure("roe", "Return on equity", "net_income / average(equity)", "%", "Net income on the shareholders' average equity", ("ROE", "Eigenkapitalrendite")),
    KeyFigure("roa", "Return on assets", "net_income / average(total_assets)", "%", "Net income on average total assets", ("ROA", "Gesamtkapitalrendite")),
    KeyFigure("roic", "Return on invested capital", "operating_income * (1 - tax_rate) / average(equity + total_debt)", "%",
              "Operating income after tax on average equity plus total debt", ("ROIC", "Kapitalrendite"), only_if=("tax_rate", 0, 0.5)),
    KeyFigure("debt_to_equity", "Debt to equity", "total_debt / equity", "%", "Total debt as a share of equity", ("debt equity ratio", "D/E ratio", "Verschuldungsgrad")),
    KeyFigure("equity_ratio", "Equity ratio", "equity / total_assets", "%", "Equity as a share of total assets", ("Eigenkapitalquote",)),
    KeyFigure("leverage", "Net debt to EBITDA", "net_debt / ebitda", "x", "Years of EBITDA that would repay the net debt; below zero is net cash",
              ("leverage", "leverage ratio", "net leverage", "net debt/EBITDA", "Nettoverschuldungsgrad", "dynamischer Verschuldungsgrad")),
    KeyFigure("interest_cover", "Interest cover", "operating_income / interest_expense", "x", "How many times operating income pays the interest expense",
              ("interest coverage", "interest coverage ratio", "Zinsdeckung", "Zinsdeckungsgrad"), small_divisor=True),
    KeyFigure("current_ratio", "Current ratio", "current_assets / current_liabilities", "x", "Current assets for each unit of current liabilities",
              ("Liquidität 3. Grades",)),
    KeyFigure("cash_conversion", "Cash conversion", "free_cash_flow / net_income", "%", "Free cash flow as a share of net income",
              ("cash conversion rate", "cash conversion ratio", "free cash flow conversion", "FCF conversion")),
    KeyFigure("payout_ratio", "Payout ratio", "dividends / net_income", "%", "Dividends paid as a share of net income",
              ("dividend payout ratio", "Ausschüttungsquote")),
    KeyFigure("asset_turnover", "Asset turnover", "revenue / average(total_assets)", "x", "Revenue for each unit of average total assets", ("Kapitalumschlag",)),
)  # fmt: skip
BY_ID = {k.id: k for k in KEY_FIGURES}
AVERAGE = "average"


@cache
def tree(formula: str) -> ast.expr:
    return ast.parse(formula, mode="eval").body


def inputs(figure: KeyFigure) -> list[str]:
    """What the formula names, in its order: keys of STORED and ids of other key figures."""
    names = sorted((n for n in ast.walk(tree(figure.formula)) if isinstance(n, ast.Name) and n.id != AVERAGE), key=lambda n: n.col_offset)
    return list(dict.fromkeys(n.id for n in names))


def stored_inputs(figure: KeyFigure) -> list[str]:
    """The keys of STORED behind a key figure, also through the key figures it is built on, and total assets, which its divisor is held against."""
    assets = [] if figure.small_divisor or "/" not in figure.formula else ["total_assets"]
    return list(dict.fromkeys([*(s for n in inputs(figure) for s in ([n] if n in STORED else stored_inputs(BY_ID[n]))), *assets]))


def name_of(key: str) -> str:
    return STORED.get(key) or BY_ID[key].name


def formula_lines(figure: KeyFigure) -> list[str]:
    """`EBITDA margin = EBITDA / Revenue`, then the formula of each key figure in it: `EBITDA = Operating income + …`."""
    said = re.sub(r"[a-z_]{2,}", lambda m: m[0] if m[0] == AVERAGE else name_of(m[0]), figure.formula)
    return [f"{figure.name} = {said.replace('*', '×')}", *(line for n in inputs(figure) if n in BY_ID for line in formula_lines(BY_ID[n]))]
