"""What work across many companies reads at once: one section of every stored annual report, and each company's last reported year."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from datetime import date
from typing import NamedTuple

from sqlalchemy import text

from arp.db.session import transaction
from arp.domains.data_hub.sec_figures import Metric as SecMetric
from arp.domains.data_hub.sec_sections import SectionName

_SEC_FIGURE = "prov:sec_company_facts:"
_SAME_SECTOR = {"Tech": "Information Technology"}  # two names for one sector in the imported data


class ReportSection(NamedTuple):
    company_id: str
    name: str
    sector: str  # empty when unknown
    sec_number: str
    url: str
    text: str


def report_sections(dsn: str, section: SectionName | None) -> list[ReportSection]:
    """By company name; without a section only which companies have a report, with neither address nor text. Only the
    asked section is read: the reports together are over 200 MB, and even the address needs the whole report unpacked."""
    query = text("""
        SELECT c.id::text, c.name, coalesce(nullif(c.sector, 'Unknown'), ''), d.doc_key,
               CASE WHEN :section <> '' THEN d.payload #>> '{filing,url}' END,
               CASE WHEN :section <> '' THEN
                 jsonb_path_query_first(d.payload, '$.sections[*] ? (@.name == $name).text', jsonb_build_object('name', cast(:section as text))) #>> '{}'
               END
        FROM app_documents d
        JOIN company_identifiers i ON i.scheme = 'CIK' AND ltrim(i.value, '0') = d.doc_key AND i.valid_to IS NULL
        JOIN companies c ON c.id = i.company_id
        WHERE d.namespace = 'sec_annual_report'
        ORDER BY c.name, c.id""")
    with transaction(dsn) as session:
        rows = session.execute(query, {"section": section or ""}).all()
    return [ReportSection(company, name, _SAME_SECTOR.get(sector, sector), number, url or "", found or "")
            for company, name, sector, number, url, found in rows]


def sections_saying(dsn: str, words: str, section: SectionName | None = None) -> list[ReportSection]:
    """Every stored section, or every one called `section`, in which the pattern `words` stands, whatever the case; per company the
    management's discussion first. The database searches, so only what is found is read."""
    query = text("""
        SELECT c.id::text, c.name, coalesce(nullif(c.sector, 'Unknown'), ''), d.doc_key, d.payload #>> '{filing,url}', s ->> 'text'
        FROM app_documents d
        JOIN company_identifiers i ON i.scheme = 'CIK' AND ltrim(i.value, '0') = d.doc_key AND i.valid_to IS NULL
        JOIN companies c ON c.id = i.company_id
        CROSS JOIN LATERAL jsonb_array_elements(d.payload -> 'sections') s
        WHERE d.namespace = 'sec_annual_report' AND (:section = '' OR s ->> 'name' = :section) AND s ->> 'text' ~* :words
        ORDER BY c.name, c.id, s ->> 'name' <> 'management_discussion'""")
    with transaction(dsn) as session:
        rows = session.execute(query, {"section": section or "", "words": words}).all()
    return [ReportSection(company, name, _SAME_SECTOR.get(sector, sector), number, url or "", found) for company, name, sector, number, url, found in rows]


def last_reported_year(dsn: str, metrics: Collection[SecMetric]) -> dict[str, dict[str, float]]:
    """Per company the `metrics` of its newest year with a revenue, in USD m as SEC has them, plus `year`. A metric the company does not
    report for that year is left out."""
    query = text("""
        SELECT company_id::text, split_part(field_id, ':', 3), extract(year FROM period_end)::int, period_end, canonical_value::float
        FROM company_facts
        WHERE field_id = ANY(:fields) AND valid_to IS NULL AND canonical_unit = 'USD million' AND canonical_value IS NOT NULL
        ORDER BY company_id, period_end DESC""")
    values: dict[str, dict[date, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
    with transaction(dsn) as session:
        for company, metric, year, day, value in session.execute(query, {"fields": [f"{_SEC_FIGURE}{m}" for m in {"revenue", *metrics}]}):
            values[company][day] |= {metric: value, "year": year}
    newest = {company: next((v for v in years.values() if "revenue" in v), None) for company, years in values.items()}
    return {company: found for company, found in newest.items() if found}
