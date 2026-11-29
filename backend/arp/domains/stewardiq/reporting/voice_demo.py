"""`arp stewardship voice-demo-seed`: six engagements covering every Layer A gate (spec D12)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import text

from arp.core.errors import ClientInputError
from arp.db.session import transaction

SOURCE = "voice_demo"
# (interaction_class, ambition_level, objective description, influence_level or None, validation_status)
ROWS: tuple[tuple[str, str, str, int | None, str | None], ...] = (
    ("Engagement", "Strategic", "Set interim 2030 emissions targets covering scope 1 and 2.", 4, "Approved"),
    ("Engagement", "Operational", "Link executive pay to the published decarbonisation milestones.", 3, "Approved"),
    ("Engagement", "Transparency", "Disclose a board skills matrix in the annual report.", 2, "Not Required"),
    ("Engagement", "Strategic", "Publish a transition capex plan with yearly figures.", 3, "Pending Review"),
    ("Engagement", "Operational", "Report water withdrawal by site for high-stress regions.", None, None),
    ("Dialogue", "Transparency", "Explain the approach to supply-chain human rights audits.", 1, "Not Required"),
)
_DEMO_ENG = "SELECT engagement_id FROM stw_engagements WHERE source = :src"


def _purge(s) -> None:
    p = {"src": SOURCE}
    s.execute(text(f"DELETE FROM stw_evidence_assessments WHERE engagement_id IN ({_DEMO_ENG})"), p)
    s.execute(text(f"DELETE FROM stw_objectives WHERE engagement_id IN ({_DEMO_ENG})"), p)
    s.execute(text("DELETE FROM stw_engagements WHERE source = :src"), p)
    s.execute(text("DELETE FROM stw_companies WHERE source = :src"), p)


def voice_demo_seed(dsn: str) -> dict[str, int]:
    with transaction(dsn) as s:
        companies = s.execute(text("SELECT id, name FROM companies ORDER BY name, id LIMIT 6")).all()
        if len(companies) < 6:
            raise ClientInputError(f"voice-demo-seed needs 6 companies in the companies table, found {len(companies)}")
        _purge(s)
        assessments = 0
        for n, ((company_uuid, name), (klass, ambition, desc, level, validation)) in enumerate(
            zip(companies, ROWS, strict=True), start=1
        ):
            key = f"voice_demo_{n}"
            s.execute(
                text("INSERT INTO stw_companies (company_id, source, external_id, name, company_uuid) "
                     "VALUES (:k, :src, :k, :name, :uuid)"),
                {"k": key, "src": SOURCE, "name": name, "uuid": company_uuid},
            )
            s.execute(
                text("INSERT INTO stw_engagements (engagement_id, source, external_id, company_id, company_uuid, "
                     "status, interaction_class, theme) VALUES (:k, :src, :k, :k, :uuid, 'open', :cls, 'voice_demo')"),
                {"k": key, "src": SOURCE, "uuid": company_uuid, "cls": klass},
            )
            s.execute(
                text("INSERT INTO stw_objectives (objective_id, source, external_id, engagement_id, description, "
                     "status, ambition_level, objective_type) VALUES (:o, :src, :o, :k, :d, 'in_progress', :amb, :typ)"),
                {"o": f"{key}_o1", "src": SOURCE, "k": key, "d": desc, "amb": ambition, "typ": ambition.lower()},
            )
            if level is None:
                continue
            validated = validation == "Approved"
            s.execute(
                text(
                    "INSERT INTO stw_evidence_assessments (assessment_id, objective_id, engagement_id, "
                    "assessment_date, assessed_by, investor_described_outputs, verifiable_outcomes, "
                    "external_confounders, supporting_artifact_ref, influence_level, influence_rationale, "
                    "validation_status, validator_name, validation_date) VALUES (:id, :o, :k, :d, 'analyst.demo', "
                    ":out, :res, 'Sector regulation tightened in 2025.', :ref, :lvl, :why, :val, :vname, :vdate)"
                ),
                {
                    "id": f"{key}_ev",
                    "o": f"{key}_o1",
                    "k": key,
                    "d": date(2026, 6, 30),
                    "out": f"Letters and meetings with the company ({key}).",
                    "res": f"Company disclosure dated 2026-03-31 ({key}).",
                    "ref": f"{key}_evidence",
                    "lvl": level,
                    "why": f"Demo rationale for {key}.",
                    "val": validation,
                    "vname": "approver.demo" if validated else None,
                    "vdate": date(2026, 7, 15) if validated else None,
                },
            )
            assessments += 1
    return {"engagements": len(ROWS), "assessments": assessments}
