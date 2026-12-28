"""The categories a company's risk statements are sorted into: seven areas, with 54 categories below them (spec company-risks).

The areas follow Dolphin and others, "Risk factor taxonomy for US annual reports" (arXiv 2601.15247, CC BY 4.0), reworded. The categories
were written for ARP. Each one is tied to the line of the valuation it acts on. `words` is a pattern on the heading of a statement: it teaches
the mapping (mapping.py) and never decides alone."""

from __future__ import annotations

import re
from typing import Literal, NamedTuple

Line = Literal["price", "volume", "costs", "capex", "wacc", "tax_rate", "none"]  # none: moves no cash by itself

AREAS = (
    "Strategy and competition",
    "Operations",
    "Finance and markets",
    "Technology and data",
    "Law and rules",
    "World and environment",
    "Governance and shareholders",
)


class Category(NamedTuple):
    key: str
    name: str
    area: str
    line: Line
    about: str
    words: re.Pattern[str]
    weak: bool  # its words are so general that any other category whose words match goes first
    measures: tuple[str, ...]  # the kinds of measures.py that make sense against it


def _category(key: str, name: str, area: int, line: Line, about: str, words: str, *, weak: bool = False, exact_case: bool = False,
              measures: tuple[str, ...] = ()) -> Category:
    return Category(key, name, AREAS[area], line, about, re.compile(words, 0 if exact_case else re.IGNORECASE), weak, measures)


CATEGORIES: tuple[Category, ...] = (
    _category(
        "compete", "Competition", 0, "price", "Rivals, price pressure, new entrants, consolidation, loss of exclusivity",
        r"compet|pricing pressure|market share",
        weak=True, measures=("New products and research",),
    ),
    _category(
        "tech", "New technology and products", 0, "volume", "New technology replaces the offer, or new products fail",
        r"technolog\w+ (change|advance|develop|innovation)|innovat|new products|obsole|keep pace|new technolog|new product",
        weak=True, measures=("New products and research",),
    ),
    _category(
        "demand", "Weaker demand", 0, "volume", "Customers buy less or want something else; cycles of an industry",
        r"\bdemand\b|consumer (preference|spending|behavio)|end market|cyclical|seasonal|advertis|tastes|acceptance of|adoption of",
        weak=True,
    ),
    _category(
        "customers", "Dependence on few customers", 0, "volume", "A large share of sales comes from few customers",
        r"(limited|small) number of (\w+ )?(customer|client)|(loss of|significant|major|key|largest|large) (\w+ )?(customer|client)|"
        r"customer concentration|concentration of (our )?(customer|sales|revenue)",
        measures=("New products and research",),
    ),
    _category(
        "contracts", "Large contracts and public customers", 0, "volume", "Government contracts, fixed prices, backlog, contracts that end",
        r"government contract|option years|contracting|contracts? (with|to) (the )?(U\.S\. )?government|government (customers|entit|"
        r"agencies as)|fixed[- ]price|backlog|public sector|long[- ]term (contract|service|agreement)|contracts may be (cancel|terminat)|"
        r"terminat\w+ .{0,30}(contracts?|leases?)\b",
        weak=True,
    ),
    _category(
        "brand", "Brand and reputation", 0, "volume", "Bad press, damage to the brand",
        r"reputation|\bbrands?\b|publicity",
        weak=True,
    ),
    _category(
        "ip", "Patents and trade secrets", 0, "price", "Own rights not protected, or rights of others infringed",
        r"intellectual property|patent|trade secret|trademark|proprietary right|open[- ]source",
    ),
    _category(
        "ma", "Acquisitions, disposals, partnerships", 0, "capex", "Deals that fail, cost more or bring less than planned",
        r"acquisitions?\b|merger|divest|joint venture|integrat\w+|strategic (transaction|alliance|investment)|business combination|"
        r"spin-?off|separation",
    ),
    _category(
        "strategy", "Growth and restructuring", 0, "volume", "Plans for growth, savings or change do not work",
        r"strateg(y|ies)\b|restructur|manage (our )?growth|growth (rate|strateg|opportunit)|cost (saving|reduction)|transformation|expand",
        weak=True, measures=("Cost programme",),
    ),
    _category(
        "supply", "Suppliers and supply chain", 1, "volume", "Parts or goods missing, single suppliers, transport",
        r"suppl(y|ies|iers?)\b.{0,60}(chain|disrupt|interrupt|shortage|sole|single|limited|fail|depend|constraint)|supply chain|(depend|"
        r"rel[yi]\w*|sole|single|limited|shortage).{0,60}(supplier|component|contract manufactur)|shortage|(supply|supplies|interruption|"
        r"reduction|shortage|availab\w+).{0,60}(raw material|component|good)|distribution (network|cent)|logistic",
        measures=("Hedging", "More than one supplier or place", "Stocks and long-term contracts",),
    ),
    _category(
        "materials", "Inflation, materials and energy", 1, "costs", "Prices of materials, energy and wages in general",
        r"(cost|price|pricing)\w*.{0,40}raw material|raw material.{0,30}(cost|price)|commodit|inflation|(cost|price)s? of (fuel|energy|"
        r"steel|copper|components|natural gas|oil|power)|(fuel|energy|oil|gas|power|feedstock|input|metal) (cost|price)",
        measures=("Hedging", "More than one supplier or place", "Stocks and long-term contracts", "Higher prices",),
    ),
    _category(
        "production", "Plants, accidents and breakdowns", 1, "volume", "Operation of plants, networks and sites; safety",
        r"manufacturing (operation|facilit|process|yield|problem|disruption)|operational hazard|hazards|accident|explosion|safety of|"
        r"unsafe|equipment (failure|breakdown)|(operation|maintenance) of .{0,50}(facilit|plant|pipeline|network|mine|airport|satellite)|"
        r"nuclear (plant|facilit|generat|power)|disruption.{0,30}(facilit|plants?\b|production|manufactur)|business (interruption|"
        r"continuity)|underground",
        weak=True,
    ),
    _category(
        "resources", "Reserves in the ground", 1, "volume", "Oil, gas or ore reserves smaller or costlier than estimated",
        r"(mineral|oil|gas|proved|ore|coal) (and natural gas |and gas )?(reserve|resource)|reserve estimates|exploration",
    ),
    _category(
        "projects", "Large projects and spending", 1, "capex", "Construction late, over budget or not approved",
        r"construction|capital (expenditure|project|spending|investment)|large projects|project (delay|cost|execut)|construct|redevelop|"
        r"develop\w* (project|propert)",
    ),
    _category(
        "product", "Product faults and recalls", 1, "costs", "Defects, liability for products, recalls",
        r"product liab|warrant(y|ies)\b|recall|product (defect|safety|quality)|defects|(errors|bugs|vulnerabilit\w+) in our|"
        r"quality (problem|issue)",
        measures=("Insurance", "Rules, training and checks",),
    ),
    _category(
        "thirdparty", "Partners and service providers", 1, "costs", "Franchisees, distributors, outsourcing, licences from others",
        r"third[- ]part|outsourc|service provider|vendors?|franchisee|distributors|resellers|subcontract|collaborat|strategic partner|"
        r"independent agents",
        weak=True,
    ),
    _category(
        "staff", "Finding and keeping staff", 1, "costs", "Key people, skills, culture",
        r"(attract|retain|recruit|hire|loss of).{0,80}(personnel|employee|talent|officer|manage|staff|people|workforce|executive)|"
        r"key (personnel|employees|management)|skilled|corporate culture|company culture|succession",
        measures=("Pay and development of staff",),
    ),
    _category(
        "labour", "Strikes and labour cost", 1, "costs", "Unions, wages, shortage of workers",
        r"\bunion|strike|work stoppage|collective bargain|labou?r (disput|relation|cost|shortage|disrupt|market|unrest)|minimum wage",
        measures=("Pay and development of staff",),
    ),
    _category(
        "fraud", "Fraud and misconduct", 1, "costs", "By employees, customers or others",
        r"fraud|misconduct|embezzl|theft|improper (act|conduct)|illegal act|employee error",
    ),
    _category(
        "insurance", "Gaps in insurance", 1, "costs", "Losses that are not insured or not fully",
        r"insurance coverage|(our|adequate|sufficient|maintain|property) .{0,20}insurance|uninsured|insurance (may|might|does|will) not|"
        r"self-insur",
        weak=True, measures=("Insurance",),
    ),
    _category(
        "fx", "Exchange rates", 2, "price", "Sales and costs in other currencies",
        r"currenc|exchange rate|foreign exchange",
        measures=("Hedging",),
    ),
    _category(
        "interest", "Interest rates", 2, "wacc", "Higher or lower rates, margins of lenders",
        r"interest rate|yield curve|SOFR|LIBOR",
        measures=("Hedging",),
    ),
    _category(
        "debt", "Debt and credit rating", 2, "wacc", "High debt, covenants, downgrades",
        r"indebted|\bdebt\b|covenant|credit facilit|leverage|credit rating|downgrade|convertible notes|indenture",
        measures=("Capital and credit lines",),
    ),
    _category(
        "liquidity", "Access to capital", 2, "wacc", "Money not available when needed; cash held in subsidiaries",
        r"liquidity|access to (the )?(capital|funding|credit)|additional (capital|financing|funds)|capital markets|"
        r"raise (additional )?(capital|funds)|holding company|dividends? from (our )?subsidiar|deposits",
        measures=("Capital and credit lines",),
    ),
    _category(
        "creditloss", "Customers and partners that do not pay", 2, "costs", "Default of customers, borrowers, tenants, banks",
        r"credit loss|counterpart|credit risk|default|loan loss|delinquen|allowance for|bankruptcy|insolvency|nonpayment|bad debt",
        measures=("Insurance",),
    ),
    _category(
        "invest", "Losses on investments", 2, "none", "Own portfolio, trading, hedges",
        r"investment portfolio|trading (loss|activit)|investment (losses|securities|performance)|value of our investments|hedg|derivative|"
        r"equity market|fair value",
    ),
    _category(
        "claims", "Insurance claims and reserves", 2, "costs", "Insurers: claims higher than assumed",
        r"loss reserve|polic(y|ies).{0,20}(issued|we issue)|emerging (claim|issues)|claims? (and|experience|cost|frequency|severity|"
        r"adjust)|reinsur|policyholder|underwriting|mortality|actuar|catastrophe loss|medical cost",
    ),
    _category(
        "property", "Rents and property values", 2, "price", "Owners of real estate: tenants, rents, values",
        r"\btenants?\b|\brents?\b|\bleas(es?|ing)\b|occupancy|real estate (values?|assets?|market|invest)|property values?|vacan",
    ),
    _category(
        "pension", "Pensions", 2, "costs", "Pension plans that need more money",
        r"pension|postretirement|benefit plan",
    ),
    _category(
        "goodwill", "Write-downs", 2, "none", "Goodwill and assets written down; moves no cash",
        r"goodwill|impairment|write[- ]?(down|off)",
    ),
    _category(
        "cyber", "Cyber attacks and data loss", 3, "costs", "Attacks, breaches, stolen data",
        r"cyber|security (breach|incident)|data breach|hack|information security|unauthori[sz]ed access",
        measures=("Insurance", "Rules, training and checks", "Technical protection and backup",),
    ),
    _category(
        "outage", "Failure of IT systems", 3, "volume", "Systems, cloud or networks down",
        r"(information technology|\bIT\b|computer|software|network|platform|system)s?.{0,50}(fail|interrupt|disrupt|outage|malfunction|"
        r"defect)|(fail|interrupt|disrupt|outage).{0,60}(information technology|\bIT\b|systems|platform|network)|(information technology|"
        r"IT) (system|infrastructure)|cloud (provider|service|infrastructure)|data cent(er|re)s?",
        measures=("Insurance", "Technical protection and backup",),
    ),
    _category(
        "privacy", "Data protection", 3, "costs", "Rules on personal data",
        r"privacy|data protection|personal (data|information)",
        measures=("Rules, training and checks", "Technical protection and backup",),
    ),
    _category(
        "ai", "Artificial intelligence", 3, "costs", "Use, faults and rules of AI",
        r"artificial intelligence|\bAI\b|machine learning",
        exact_case=True, measures=("Rules, training and checks",),
    ),
    _category(
        "rules", "Laws and permits in general", 4, "costs", "New laws, licences, compliance",
        r"regulat|\blaws?\b|legislat|permit|licen[sc]es?\b|complian",
        weak=True,
    ),
    _category(
        "finrules", "Rules for banks and insurers", 4, "costs", "Capital, supervision, card fees, 1940 Act",
        r"capital (requirement|adequacy|ratio)|supervis|Basel|Dodd-Frank|Federal Reserve|FDIC|bank(ing)? regulat|broker-dealer|"
        r"Investment Company Act|interchange|insurance regulat|risk-based capital|CFPB|stress test|resolution plan",
    ),
    _category(
        "rates", "Regulated prices", 4, "price", "Utilities and others whose prices an authority sets",
        r"rate case|\brates? (that|we|which|charged|relief|recovery|regulation|increase|structure|setting)|recover (our |its |their |all |"
        r"the )?(costs|investment)|cost recovery|allowed return|maximum rates|rate base|FERC|utility commission|rate-?setting|"
        r"regulat\w+ (price|tariff)",
    ),
    _category(
        "health", "Drug approval and prices", 4, "volume", "Trials, approval, reimbursement",
        r"clinical|FDA|regulatory approval|reimbursement|drug|payors?|medicare|medicaid|healthcare law",
    ),
    _category(
        "tax", "Taxes", 4, "tax_rate", "Tax rates, audits, special tax status",
        r"\btax|\bREIT\b|net operating loss",
    ),
    _category(
        "litigation", "Lawsuits", 4, "costs", "Claims in court, investigations",
        r"litigation|lawsuit|legal proceeding|class action|legal claim|lawsuits|investigations|legal claims",
        measures=("Insurance",),
    ),
    _category(
        "corruption", "Corruption and sanctions", 4, "costs", "Bribery, sanctions, money laundering",
        r"corrupt|brib|sanction|money laundering",
        measures=("Rules, training and checks",),
    ),
    _category(
        "tariffs", "Tariffs and trade rules", 4, "costs", "Tariffs on goods, export controls, customs",
        r"\btariffs?\b|trade (polic|war|restrict|barrier|dispute|action|tension|disrupt|protection|agreement)|export (control|restrict)|"
        r"import (control|restrict|dut)|customs|importing",
        measures=("More than one supplier or place", "Stocks and long-term contracts", "Higher prices", "Cost programme",),
    ),
    _category(
        "envlaw", "Environmental law and clean-up", 4, "costs", "Pollution, waste, clean-up",
        r"environmental|hazardous|contaminat|pollut|PFAS",
        measures=("Rules, training and checks", "Lower emissions and adaptation",),
    ),
    _category(
        "economy", "Economic downturn", 5, "volume", "Recession, weak markets, uncertainty",
        r"economic (condition|downturn|slowdown|uncertain|cycle|crisis|environment)|recession|macroeconomic|economy|market conditions|"
        r"financial crisis",
        weak=True,
    ),
    _category(
        "geopolitics", "War and politics", 5, "volume", "War, terror, unrest, shutdowns",
        r"geopolit|\bwars?\b|terroris|political|military|armed conflict|hostilit|Ukraine|Middle East|government shutdown",
    ),
    _category(
        "abroad", "Business abroad", 5, "volume", "Several risks of foreign countries at once",
        r"international (operation|business|sales|expan|market)|global operation|foreign operation|outside (of )?the (U\.S|United States)|"
        r"operat\w+ (globally|internationally)|other countries|non-U\.S",
        weak=True,
    ),
    _category(
        "china", "China", 5, "volume", "Rules on foreign listing, VIEs, control by the state",
        r"\bPRC\b|chin(a|ese)|VIEs?\b|hong kong|chinese mainland|CSRC|renminbi|HFCAA|PCAOB|mainland",
        exact_case=True,
    ),
    _category(
        "disaster", "Natural disasters and weather", 5, "volume", "Storm, flood, fire, earthquake",
        r"natural disaster|weather|catastroph|hurricane|wildfire|earthquake|flood|drought",
        measures=("Insurance", "Technical protection and backup",),
    ),
    _category(
        "climate", "Climate change and climate policy", 5, "costs", "Physical damage, carbon prices, transition",
        r"climate|greenhouse|carbon|emission|low[- ]carbon|energy transition",
        measures=("Lower emissions and adaptation",),
    ),
    _category(
        "pandemic", "Pandemics", 5, "volume", "Outbreaks of disease",
        r"pandemic|epidemic|covid|public health",
    ),
    _category(
        "controls", "Controls and accounting", 6, "none", "Errors in reports, weak controls, cost of being listed",
        r"internal control|accounting (standard|principle|estimat|polic)|financial report|estimates|material weakness|public company|"
        r"auditor|(our|use of|on|the) models\b",
        weak=True,
    ),
    _category(
        "control", "Owners, activists, takeovers", 6, "none", "Large holders, voting rights, charter, conflicts of interest",
        r"takeover|change (in|of) control|controlled company|controlling (share|stock)|bylaws|certificate of incorporation|activis|"
        r"voting (power|control|rights)|dual[- ]class|conflicts? of interest|exclusive forum|significant (share|stock)holder|(discourage|"
        r"delay|prevent).{0,40}acqui",
    ),
    _category(
        "share", "Share price and dividends", 6, "none", "Price swings, dilution, buybacks, dividends",
        r"(price|market|value|trading|sales?|issuance|holders?) (of|for) (our|the)?.{0,30}(stock|shares|ADSs?|securities|units)|"
        r"stock price|share price|dividend|repurchase|\bADSs?\b|dilut|securities (or industry )?analyst",
    ),
    _category(
        "esg", "ESG expectations", 6, "costs", "Goals and reports on sustainability, demands of investors",
        r"\bESG\b|sustainab|social and governance|corporate responsib",
        exact_case=True, measures=("Rules, training and checks",),
    ),
)
KEYS = tuple(c.key for c in CATEGORIES)
BY_KEY = {c.key: c for c in CATEGORIES}

# Statements that name no cause: headings, summaries, swings in results.
NO_CAUSE = re.compile(
    r"^(other|general|additional|summary).{0,20}risk|fluctuat\w+ .{0,20}(operating )?results|operating results|any of (these|"
    r"the foregoing)|forward-looking|not (be )?able to (sustain|achieve|maintain) profitab|factors (that|described)"
    , re.IGNORECASE)
# Many reports warn of it, but it is a result and no cause: ARP offers it as a category and leaves the choice to a person.
LOSSES_WORDS = re.compile(
    r"(history of|incurred|continue to incur).{0,40}loss|(remain|become|maintain|sustain|achieve).{0,30}profitab|"
    r"(quarterly|operating|financial) (operating )?results.{0,60}(fluctuat|vary)|fluctuat\w+.{0,40}(operating|quarterly|financial) results", re.IGNORECASE)
LOSSES = Category("losses", "Losses and swings in results", AREAS[2], "none", "Results may swing or losses may go on; a result, not a cause", LOSSES_WORDS, True, ())
