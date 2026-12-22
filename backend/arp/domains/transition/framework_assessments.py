"""Stored framework assessments, their CSV and the handoff of their grades to StewardIQ (spec design-studio-part2,
slice 7, decision 12). A run is one document of `app_documents` (namespace `design_studio_assessments`, key
`<framework_id>@<assessment_id>`); nothing about a company is computed again after it."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel

from arp.core.csv_safe import csv_row
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.transition.framework_engine import FrameworkCompanyRow
from arp.domains.transition.handoffs import record_grades
from arp.domains.transition.store import Conflict, Forbidden, Invalid, NotFound
from arp.schemas.common import new_id

NAMESPACE = "design_studio_assessments"
CSV_HEADER = [
    "issuer_ref", "company", "sector", "region", "credibility", "feasibility", "blocked_share_pct", "regulation", "technology",
    "demand", "economics", "final_score", "capped", "grade", "stewardiq_grade", "conclusion", "provisional", "override_status",
]


class FrameworkOverride(BaseModel):
    override_id: str
    issuer_ref: str
    grade: str
    rationale: str
    evidence_url: str | None
    status: Literal["proposed", "ratified", "superseded"]
    proposed_by: str
    proposed_at: str
    ratified_by: str | None
    ratified_at: str | None


class FrameworkRunCompany(FrameworkCompanyRow):
    """A company of a saved run: the grade is the newest ratified override's, `computed_grade` the one the run made."""

    computed_grade: str | None
    override_status: Literal["proposed", "ratified", "superseded"] | None
    overrides: list[FrameworkOverride]
    asks: list[dict]


class FrameworkAssessment(BaseModel):
    assessment_id: str
    framework_id: str
    version: int
    created_by: str
    created_at: str
    companies: list[FrameworkRunCompany]


class FrameworkOverrideRequest(BaseModel):
    issuer_ref: str
    grade: str
    rationale: str
    evidence_url: str | None = None


class FrameworkProgrammeRequest(BaseModel):
    issuer_refs: list[str]
    programme_name: str | None = None
    programme_id: str | None = None


class FrameworkProgrammeResult(BaseModel):
    handoff_id: str
    programme_id: str
    issuer_ids: list[str]
    members: list[dict]
    asks: dict[str, list[dict]]


class FrameworkAssessmentSummary(BaseModel):
    assessment_id: str
    version: int
    created_by: str
    created_at: str
    company_count: int


class FrameworkAssessmentList(BaseModel):
    assessments: list[FrameworkAssessmentSummary]


class FrameworkHandoffRequest(BaseModel):
    issuer_refs: list[str] | None = None


class FrameworkSkipped(BaseModel):
    issuer_ref: str
    reason: str


class FrameworkHandoffResult(BaseModel):
    handoff_id: str
    sent: dict[str, str]
    skipped: list[FrameworkSkipped]


def with_overrides(doc: dict) -> dict:
    """The run as served: a ratified override sets the grade (and the StewardIQ grade) of its company, the newest one wins;
    `computed_grade` stays the grade the run made."""
    served = []
    for company in doc["companies"]:
        mine = [o for o in doc.get("overrides", []) if o["issuer_ref"] == company["issuer_ref"]]
        ratified = sorted((o for o in mine if o["status"] == "ratified"), key=lambda o: o["ratified_at"])
        grade = ratified[-1]["grade"] if ratified else company["grade"]
        served.append({**company, "asks": company.get("asks", []), "computed_grade": company["grade"], "grade": grade,
                       "stewardiq_grade": (grade if grade in tuple("ABCDEF") else None) if ratified else company["stewardiq_grade"],
                       "override_status": mine[-1]["status"] if mine else None, "overrides": mine})
    return {**{k: v for k, v in doc.items() if k != "overrides"}, "companies": served}


class AssessmentStore:
    def __init__(self, dsn: str) -> None:
        self.repo = JsonDocumentRepo(dsn, NAMESPACE)

    @staticmethod
    def _key(framework_id: str, assessment_id: str) -> str:
        return f"{framework_id}@{assessment_id}"

    def create(self, framework: dict, companies: list[dict], by: str) -> dict:
        doc = {"assessment_id": new_id("fwa"), "framework_id": framework["framework_id"],
               "version": framework["version"], "created_by": by,
               "created_at": datetime.now(UTC).isoformat(timespec="microseconds"), "companies": companies, "overrides": []}
        self.repo.put(self._key(doc["framework_id"], doc["assessment_id"]), doc)
        return with_overrides(doc)

    def _raw(self, framework_id: str, assessment_id: str) -> dict:
        doc = self.repo.get(self._key(framework_id, assessment_id))
        if doc is None:
            raise NotFound(f"Unknown assessment: {assessment_id}.")
        return doc

    def get(self, framework_id: str, assessment_id: str) -> dict:
        return with_overrides(self._raw(framework_id, assessment_id))

    def list_for(self, framework_id: str) -> list[dict]:
        keys = [k for k in self.repo.list_keys() if k.startswith(f"{framework_id}@")]
        docs = sorted(self.repo.get_many(keys).values(), key=lambda d: d["created_at"], reverse=True)
        return [{**{k: d[k] for k in ("assessment_id", "version", "created_by", "created_at")}, "company_count": len(d["companies"])}
                for d in docs]

    def propose_override(self, framework_id: str, assessment_id: str, body: FrameworkOverrideRequest, letters: set[str], by: str) -> dict:
        """A proposal supersedes the company's open one. 404 for a company that is not in the run, 422 for a grade
        that is not on the framework's scale or a blank rationale."""
        proposal = {"override_id": new_id("ovr"), "issuer_ref": body.issuer_ref, "grade": body.grade, "rationale": body.rationale.strip(),
                    "evidence_url": body.evidence_url, "status": "proposed", "proposed_by": by,
                    "proposed_at": datetime.now(UTC).isoformat(timespec="microseconds"), "ratified_by": None, "ratified_at": None}

        def change(doc: dict | None) -> dict:
            if doc is None:
                raise NotFound(f"Unknown assessment: {assessment_id}.")
            if body.issuer_ref not in {c["issuer_ref"] for c in doc["companies"]}:
                raise NotFound(f"{body.issuer_ref} is not in assessment {assessment_id}.")
            if body.grade not in letters:
                raise Invalid(f"Grade {body.grade} is not on this framework's scale.")
            if not proposal["rationale"]:
                raise Invalid("The rationale must not be blank.")
            older = [{**o, "status": "superseded"} if o["issuer_ref"] == body.issuer_ref and o["status"] == "proposed" else o
                     for o in doc.get("overrides", [])]
            return {**doc, "overrides": [*older, proposal]}

        return with_overrides(self.repo.update(self._key(framework_id, assessment_id), change))

    def ratify_override(self, framework_id: str, assessment_id: str, override_id: str, by: str) -> dict:
        def change(doc: dict | None) -> dict:
            if doc is None:
                raise NotFound(f"Unknown assessment: {assessment_id}.")
            found = next((o for o in doc.get("overrides", []) if o["override_id"] == override_id), None)
            if found is None:
                raise NotFound(f"Unknown override: {override_id}.")
            if found["status"] != "proposed":
                raise Conflict(f"This override is {found['status']}.")
            if found["proposed_by"] == by:
                raise Forbidden("four-eyes: the proposer cannot ratify their own override")
            done = {**found, "status": "ratified", "ratified_by": by,
                    "ratified_at": datetime.now(UTC).isoformat(timespec="microseconds")}
            return {**doc, "overrides": [done if o["override_id"] == override_id else o for o in doc["overrides"]]}

        return with_overrides(self.repo.update(self._key(framework_id, assessment_id), change))


def _cell(value: object) -> object:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return f"{value:.1f}" if isinstance(value, float) else value


def export_csv(assessment: dict) -> str:
    """Header, then one line per company in stored order; numbers with one decimal, booleans `true`/`false`, null empty."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_HEADER)
    for c in assessment["companies"]:
        pillars = c["pillars"]
        writer.writerow(csv_row(_cell(v) for v in (
            c["issuer_ref"], c["company"], c["sector"], c["region"], c["credibility"], c["feasibility"], c["blocked_share_pct"],
            pillars["regulation"], pillars["technology"], pillars["demand"], pillars["economics"], c["final_score"], c["capped"],
            c["grade"], c["stewardiq_grade"], c["conclusion"], c["provisional"], c["override_status"])))
    return out.getvalue()


def grades_to_send(assessment: dict, issuer_refs: list[str] | None) -> tuple[dict[str, str], list[dict]]:
    """(ref -> StewardIQ grade, the skipped with their reasons): only the letters A to F go to StewardIQ."""
    by_ref = {c["issuer_ref"]: c for c in assessment["companies"]}
    sent: dict[str, str] = {}
    skipped: list[dict] = []
    for ref in issuer_refs if issuer_refs is not None else list(by_ref):
        company = by_ref.get(ref)
        if company is None:
            skipped.append({"issuer_ref": ref, "reason": "Not in this assessment."})
        elif company["grade"] is None:
            skipped.append({"issuer_ref": ref, "reason": "No grade."})
        elif company["stewardiq_grade"] is None:
            skipped.append({"issuer_ref": ref, "reason": f"Grade {company['grade']} is not a StewardIQ grade."})
        else:
            sent[ref] = company["stewardiq_grade"]
    return sent, skipped


def send_grades(assessment: dict, project_id: str, issuer_refs: list[str] | None, by: str) -> dict:
    """One `stewardship_grades` handoff in the framework's project, so `live_grades` and the worklist need no change."""
    sent, skipped = grades_to_send(assessment, issuer_refs)
    grades = {ref: {"grade": grade, "letter_rating": grade, "scorecard_id": assessment["framework_id"],
                    "scorecard_version": assessment["version"]} for ref, grade in sent.items()}
    handoff = record_grades(project_id, assessment["assessment_id"], grades, by)
    return {"handoff_id": handoff["handoff_id"], "sent": sent, "skipped": skipped}
