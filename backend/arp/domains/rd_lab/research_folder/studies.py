"""Searches studies in OpenAlex (free, CC0). It gives titles and abstracts, not the full text."""

from __future__ import annotations

import json
import re

import httpx
from pydantic import BaseModel

from arp import standins
from arp.config import Settings

URL = "https://api.openalex.org/works"
RESULTS_PER_SEARCH = 15
_SOCIAL_SCIENCES = "2"  # OpenAlex files economics and finance here; without it "copper" mostly finds chemistry
_FIELDS = "id,doi,display_name,publication_year,authorships,abstract_inverted_index,cited_by_count"


class StudySearchFailed(RuntimeError):
    pass


class Study(BaseModel):
    title: str
    authors: str
    year: int | None
    url: str
    abstract: str
    cited_by: int


async def search_studies(settings: Settings, searches: list[str]) -> list[Study]:
    """Every study found, once each, in the order of the searches. One request after the other, so the limit per second is never near."""
    if (folder := standins.active_dir()) is not None:
        return [Study.model_validate(s) for s in json.loads((folder / "studies.json").read_text(encoding="utf-8"))]
    headers = {"Authorization": f"Bearer {settings.openalex_api_key}"} if settings.openalex_api_key else {}
    found: dict[str, Study] = {}
    async with httpx.AsyncClient(timeout=30, headers=headers) as client:
        for search in searches:
            for study in await _search(client, search):
                found.setdefault(study.title.casefold(), study)  # a preprint and its article are one study
    return list(found.values())


async def _search(client: httpx.AsyncClient, search: str) -> list[Study]:
    words = " ".join(re.findall(r"[\w-]+", search))  # a comma or a colon would end the filter
    params = {"filter": f"title_and_abstract.search:{words},has_abstract:true,is_retracted:false,primary_topic.domain.id:{_SOCIAL_SCIENCES}",
              "select": _FIELDS, "per_page": str(RESULTS_PER_SEARCH)}  # fmt: skip
    try:
        answer = await client.get(URL, params=params)
        if answer.status_code == 429:
            raise StudySearchFailed("The study database OpenAlex takes no more searches now. Try again tomorrow, or set ARP_OPENALEX_API_KEY.")
        answer.raise_for_status()
        return [_study(work) for work in answer.json()["results"] if work.get("display_name")]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise StudySearchFailed(f"The study database OpenAlex did not answer the search '{words}' ({type(exc).__name__}).") from exc


def _study(work: dict) -> Study:
    names = [a["author"]["display_name"] for a in work.get("authorships") or [] if (a.get("author") or {}).get("display_name")]
    placed = sorted((place, word) for word, places in (work.get("abstract_inverted_index") or {}).items() for place in places)
    return Study(title=work["display_name"][:200], authors=", ".join(names)[:500], year=work.get("publication_year"),
                 url=work.get("doi") or work["id"], abstract=" ".join(word for _, word in placed), cited_by=work.get("cited_by_count") or 0)
