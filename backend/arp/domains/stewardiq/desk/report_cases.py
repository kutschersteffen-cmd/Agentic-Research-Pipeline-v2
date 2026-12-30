"""The case studies a report shows (spec `engagement-desk`, slice 8): each in the slot its `naming` allows, as released when
it is released, else as it stands today."""

from __future__ import annotations

from typing import NamedTuple

from arp.domains.stewardiq.case_studies.content import Inputs, build, mention
from arp.domains.stewardiq.case_studies.document import slot_of
from arp.domains.stewardiq.case_studies.store import CaseStudies
from arp.domains.stewardiq.case_studies.versions import NONE
from arp.domains.stewardiq.desk.report_document import KEY_VOTES, PUBLIC, ReportCase, StoredReport, ToldName, told_by_people


class Source(NamedTuple):
    doc: dict
    inputs: Inputs
    versions: list[dict]


def case_sources(dsn: str, engagement_ids: set[str]) -> dict[str, Source]:
    """The stored case studies with their record and versions, without the engagements that are not known."""
    if not engagement_ids:
        return {}
    studies = CaseStudies(dsn)
    known = studies.sources_known(sorted(engagement_ids))
    versions = studies.version_repo.get_many(list(known))
    return {i: Source(doc, inputs, versions.get(i, NONE)["versions"]) for i, (doc, inputs) in known.items()}


def cases_of(report: StoredReport, sources: dict[str, Source]) -> list[ReportCase]:
    """In the order they were picked."""
    return [_case(i, sources[i]) for i in report.case_studies if i in sources]


def needs_names_check(report: StoredReport) -> bool:
    return report.kind in PUBLIC and bool(told_by_people(report))


def names_told(report: StoredReport, sources: dict[str, Source], not_to_be_named: list[Inputs]) -> list[ToldName]:
    """The companies a text of a public report names although they are shown without their name: those that may be named
    nowhere, and those whose case study stands in this report without the name. Under the UK Code each point stands at the
    part that names the company; the key votes may name every company."""
    if not needs_names_check(report):
        return []
    picked = [s.inputs for i, s in sources.items() if i in report.case_studies and s.doc.get("naming") != "named"]
    told = [(key, text) for key, text in told_by_people(report).items() if key != KEY_VOTES]
    return sorted({ToldName(key if report.code else "case_studies", name) for key, text in told for inputs in [*not_to_be_named, *picked] if (name := mention(text, inputs))})


def _case(engagement_id: str, source: Source) -> ReportCase:
    slot = slot_of(anonymous=source.doc.get("naming") != "named")
    released = source.doc["released"][slot]
    content = released["content"] if released else build(source.inputs, source.doc, slot == "anonymous").content
    return ReportCase(
        engagement_id=engagement_id, company_id=source.inputs.record.company_id, version=_number(source.versions, slot, content), company=content["header"]["company"],
        released=bool(released), content=content)


def _number(versions: list[dict], slot: str, content: dict) -> int:
    """The version with this content; the newest when none has it, as after a release from before there were versions."""
    same = [v["version"] for v in versions if v[slot] == content]
    return same[-1] if same else len(versions) or 1
