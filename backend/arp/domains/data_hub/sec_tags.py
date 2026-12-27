"""The key figures ARP reads from SEC company facts, and the tags filers state them under (specs sec-company-data and sec-us-companies)."""

from __future__ import annotations

from typing import Literal, get_args

from arp.ingestion.xbrl import CAPEX_TAGS, RND_TAGS
from arp.ingestion.xbrl_revenue import REVENUE_RULE_TAGS

Metric = Literal[
    "revenue", "gross_profit", "sga", "rnd", "depreciation", "operating_income", "income_tax", "net_income", "eps_diluted", "diluted_shares",
    "operating_cash_flow", "capex", "free_cash_flow", "investing_cash_flow", "financing_cash_flow", "dividends", "buybacks", "stock_compensation",
    "total_assets", "current_assets", "cash", "goodwill", "total_liabilities", "current_liabilities", "long_term_debt", "equity",
]  # fmt: skip
METRICS: tuple[Metric, ...] = get_args(Metric)
BALANCES = ("total_assets", "current_assets", "cash", "goodwill", "total_liabilities", "current_liabilities", "long_term_debt", "equity")  # at a date
FREE_CASH_FLOW_INPUTS = ["operating_cash_flow", "capex"]
OTHER_UNITS: dict[Metric, str] = {"eps_diluted": "{currency}/shares", "diluted_shares": "shares"}  # every other figure is in the currency
MINORITIES = "NetIncomeLossAttributableToNoncontrollingInterest"  # their share, part of ProfitLoss (Freeport: 1.9 of 4.2 bn)
SIDES = {"us-gaap": "LiabilitiesAndStockholdersEquity", "ifrs-full": "EquityAndLiabilities"}  # must equal total assets

# Revenue from contracts leaves out other income: where one of these is larger it is only a part (Barclays' fees, argenx' services).
IFRS_CONTRACTS = "RevenueFromContractsWithCustomers"
IFRS_OTHER_INCOME = ("RevenueFromSaleOfGoods", "InterestRevenueCalculatedUsingEffectiveInterestMethod")
# The first tag with a value wins; revenue has its own rule.
TAGS: dict[str, dict[str, tuple[str, ...]]] = {
    "us-gaap": {
        "revenue": REVENUE_RULE_TAGS,
        "gross_profit": ("GrossProfit",),
        "sga": ("SellingGeneralAndAdministrativeExpense",),
        "rnd": tuple(RND_TAGS),
        "depreciation": ("DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization"),
        "operating_income": ("OperatingIncomeLoss",),
        "income_tax": ("IncomeTaxExpenseBenefit",),
        # without NetIncomeLoss: ProfitLoss less MINORITIES; the common shareholders' tag is after preferred dividends (Occidental)
        "net_income": ("NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"),
        "eps_diluted": ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"),
        "diluted_shares": ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfShareOutstandingBasicAndDiluted"),
        "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
        "capex": tuple(CAPEX_TAGS),
        "investing_cash_flow": ("NetCashProvidedByUsedInInvestingActivities", "NetCashProvidedByUsedInInvestingActivitiesContinuingOperations"),
        "financing_cash_flow": ("NetCashProvidedByUsedInFinancingActivities", "NetCashProvidedByUsedInFinancingActivitiesContinuingOperations"),
        "dividends": ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock"),
        "buybacks": ("PaymentsForRepurchaseOfCommonStock",),
        "stock_compensation": ("ShareBasedCompensation",),
        "total_assets": ("Assets",),
        "current_assets": ("AssetsCurrent",),
        "cash": ("CashAndCashEquivalentsAtCarryingValue",),
        "goodwill": ("Goodwill",),
        "total_liabilities": ("Liabilities",),
        "current_liabilities": ("LiabilitiesCurrent",),
        "long_term_debt": ("LongTermDebtNoncurrent",),
        "equity": ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
    },
    "ifrs-full": {
        "revenue": ("Revenue", IFRS_CONTRACTS, *IFRS_OTHER_INCOME),
        "gross_profit": ("GrossProfit",),
        "sga": ("SellingGeneralAndAdministrativeExpense",),
        "rnd": ("ResearchAndDevelopmentExpense",),
        "depreciation": ("AdjustmentsForDepreciationAndAmortisationExpense", "DepreciationAndAmortisationExpense"),
        "operating_income": ("ProfitLossFromOperatingActivities",),
        "income_tax": ("IncomeTaxExpenseContinuingOperations",),
        "net_income": ("ProfitLossAttributableToOwnersOfParent", "ProfitLoss"),
        "eps_diluted": ("DilutedEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"),
        "diluted_shares": ("AdjustedWeightedAverageShares",),
        "operating_cash_flow": ("CashFlowsFromUsedInOperatingActivities",),
        "capex": ("PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",),
        "investing_cash_flow": ("CashFlowsFromUsedInInvestingActivities",),
        "financing_cash_flow": ("CashFlowsFromUsedInFinancingActivities",),
        "dividends": ("DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities", "DividendsPaidClassifiedAsFinancingActivities"),
        "buybacks": ("PaymentsToAcquireOrRedeemEntitysShares",),
        "stock_compensation": ("AdjustmentsForSharebasedPayments",),
        "total_assets": ("Assets",),
        "current_assets": ("CurrentAssets",),
        "cash": ("CashAndCashEquivalents",),
        "goodwill": ("Goodwill",),
        "total_liabilities": ("Liabilities",),
        "current_liabilities": ("CurrentLiabilities",),
        "long_term_debt": ("LongtermBorrowings", "NoncurrentPortionOfNoncurrentBorrowings"),
        "equity": ("EquityAttributableToOwnersOfParent", "Equity"),
    },
}
