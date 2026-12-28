"""Which NACE code a company links through (spec 2026-11-02-nace-exiobase-link-design, Acceptance)."""

from arp.research.value_chain.links import company_nace
from arp.schemas.common import CompanyRef


def test_company_nace_routes():
    def ref(**kw):
        return CompanyRef(company_id="x", name="X", **kw)

    assert company_nace(ref(nace_code="35.12", nace_rev="2.1")) == ("nace21", "35.12", "2.1")
    assert company_nace(ref(nace_code="27.11", isic_code="2710")) == ("nace2", "27.11", "2")
    assert company_nace(ref(isic_code="2710")) == ("isic4", "2710", "2")
    assert company_nace(ref(isic_code="C27")) is None  # an old ICIO code: no NACE route (AC-33)
    assert company_nace(ref(isic_code="07")) == ("isic4", "07", "2")  # a 2-digit ISIC division (AC-32)
    assert company_nace(ref(gics_code="20104010")) is None
