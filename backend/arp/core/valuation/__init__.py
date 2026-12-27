"""Company value from cash flows, and what an effect on one cash flow line does to it (spec valuation-foundation).

Pure calculation: the figures come in with the request, nothing is read or stored. `request` holds the inputs and refuses
what cannot be valued, `lines` turns figures and effects into yearly cash flows, `discounting` turns those into a value,
`company_value` puts the answer together. Rates are percentages from 0 to 100, as everywhere in ARP."""

from arp.core.valuation.company_value import ValueCompanyResponse, value_company
from arp.core.valuation.request import CapitalCost, CashFlowEffect, CompanyFigures, ValueCompanyRequest

__all__ = ["CapitalCost", "CashFlowEffect", "CompanyFigures", "ValueCompanyRequest", "ValueCompanyResponse", "value_company"]
