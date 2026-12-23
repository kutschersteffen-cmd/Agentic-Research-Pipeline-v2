"""The case studies a report shows (spec `engagement-desk`, slice 8): each in the slot its `naming` allows, as released when
it is released, else as it stands today."""

from __future__ import annotations

from arp.domains.stewardiq.case_studies.content import Inputs, build, mentions
from arp.domains.stewardiq.case_studies.document import slot_of
from arp.domains.stewardiq.case_studies.store import CaseStudies
from arp.domains.stewardiq.desk.report_document import ReportCase, StoredReport

Sources = dict[str, tuple[dict, Inputs]]  # the stored case study and its record, by engagement


def case_sources(dsn: str, engagement_ids: set[str]) -> Sources:
    """Without the engagements that are not known."""
    return CaseStudies(dsn).sources_known(sorted(engagement_ids)) if engagement_ids else {}


def cases_of(report: StoredReport, sources: Sources) -> list[ReportCase]:
    """In the order they were picked. The annual report is public, so its texts may not name a company shown without its name."""
    public = "\n".join(report.texts.values()) if report.kind == "annual" else ""
    return [_case(i, *sources[i], public) for i in report.case_studies if i in sources]


def _case(engagement_id: str, doc: dict, inputs: Inputs, public_text: str) -> ReportCase:
    anonymous = doc.get("naming") != "named"
    released = doc["released"][slot_of(anonymous)]
    content = released["content"] if released else build(inputs, doc, anonymous).content
    return ReportCase(
        engagement_id=engagement_id, version=doc["version"], company=content["header"]["company"], released=bool(released), content=content,
        named_in_text=anonymous and mentions(public_text, inputs))
