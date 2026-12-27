"""Total revenue of a company from its SEC company facts. Filers tag it differently, and the contract-revenue tag that most of
them use is only a part of the total for others (leases, commodity sales, insurance premiums, interest), so the total is
chosen from all revenue tags of one period. When the tags contradict each other the answer is None, never a guess."""

from __future__ import annotations

from arp.ingestion.xbrl import XbrlFactSource
from arp.ingestion.xbrl_models import XbrlFact

TOTAL = "Revenues"
REGULATED = "RegulatedAndUnregulatedOperatingRevenue"  # what utilities use for their total
NET_OF_INTEREST = "RevenuesNetOfInterestExpense"  # what banks and brokers head their income statement with
CONTRACT = ("RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax")
REVENUE_TOTAL_TAGS = (NET_OF_INTEREST, TOTAL, REGULATED, *CONTRACT)
# Income that contract revenue leaves out. One of them above the contract revenue shows that it is not the total.
_OTHER_INCOME_TAGS = ("InterestIncomeExpenseNet", "PremiumsEarnedNet", "OperatingLeaseLeaseIncome")
# Pairs of the income statement that add up to total revenue.
_SUMS = (("CostsAndExpenses", "OperatingIncomeLoss"), ("OperatingExpenses", "OperatingIncomeLoss"),
         ("CostOfRevenue", "GrossProfit"), ("CostOfGoodsAndServicesSold", "GrossProfit"))
# Every tag `total_tag` looks at.
REVENUE_RULE_TAGS = tuple(dict.fromkeys((*REVENUE_TOTAL_TAGS, *_OTHER_INCOME_TAGS, *(t for pair in _SUMS for t in pair))))


def total_tag(values: dict[str, float]) -> str | None:
    """The tag that holds total revenue, given the values of one period by tag; None when no tag does or two contradict."""
    revenue = {t: values[t] for t in REVENUE_TOTAL_TAGS if t in values}
    # Some filers put a detail (related-party revenue, one segment) under a revenue tag: less than half of another is a part.
    revenue = {t: v for t, v in revenue.items() if v * 2 >= max(revenue.values())}
    if NET_OF_INTEREST in revenue:
        return NET_OF_INTEREST
    contract = min((t for t in CONTRACT if t in revenue), key=revenue.__getitem__, default=None)  # without excise taxes
    total = max((t for t in (TOTAL, REGULATED) if t in revenue), key=revenue.__getitem__, default=None)
    if total is None:
        partial = contract and any(values.get(t, 0) > revenue[contract] for t in _OTHER_INCOME_TAGS)
        return None if partial else contract
    if values.get("InterestIncomeExpenseNet", 0) > revenue[total]:  # a bank's fees under `Revenues` (Zions)
        return None
    if contract and revenue[total] < revenue[contract] * 0.98:
        confirmed = [t for t in (total, contract) if _adds_up(revenue[t], values)]
        return confirmed[0] if len(confirmed) == 1 else None
    return total


def _adds_up(revenue: float, values: dict[str, float]) -> bool:
    """Whether the filer's own income statement adds up to this revenue: costs + operating income, or cost of sales + gross profit."""
    return any(a in values and b in values and abs(values[a] + values[b] - revenue) <= abs(revenue) * 0.001 for a, b in _SUMS)


def annual_revenue(facts_json: dict, fiscal_year: int) -> XbrlFact | None:
    """Total revenue of the full year that ends in `fiscal_year`, from the annual reports."""
    facts = {t: f for t in REVENUE_RULE_TAGS if (f := XbrlFactSource.fact_for_tags(facts_json, [t], fiscal_year=fiscal_year))}
    return facts.get(total_tag({t: f.value for t, f in facts.items()}) or "")


def quarter_revenue(facts_json: dict, quarter_end: str) -> tuple[float, float | None] | None:
    """(total revenue of the three months ending `quarter_end`, the same three months a year earlier)."""
    pairs = {t: p for t in REVENUE_RULE_TAGS if (p := XbrlFactSource.quarter_facts(facts_json, [t], quarter_end=quarter_end))}
    return pairs.get(total_tag({t: now for t, (now, _) in pairs.items()}) or "")
