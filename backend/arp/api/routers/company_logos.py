"""The logos of the companies a screen shows (spec company-logos)."""

from __future__ import annotations

from base64 import b64encode
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field

from arp.db.session import transaction
from arp.domains.data_hub.public import logos

router = APIRouter(prefix="/api/company-logos", tags=["companies"])


class CompanyLogosQuery(BaseModel):
    companies: Annotated[list[str], Field(min_length=1, max_length=100, description="Registry ids, older company keys or ISINs.")]


class CompanyLogo(BaseModel):
    image: str = Field(description="A data: address, because an <img> address cannot carry the sign-in header.")
    wide: bool


class CompanyLogos(BaseModel):
    logos: dict[str, CompanyLogo]


@router.post("/query")
def query_company_logos(query: CompanyLogosQuery) -> CompanyLogos:
    """The logo of each company, under the ref it was asked for with. A company without a logo is not in the answer."""
    with transaction() as session:
        found = logos.logos_of(session, query.companies)
        return CompanyLogos(logos={
            ref: CompanyLogo(image=f"data:image/webp;base64,{b64encode(logo.image).decode()}", wide=logo.wide) for ref, logo in found.items()})
