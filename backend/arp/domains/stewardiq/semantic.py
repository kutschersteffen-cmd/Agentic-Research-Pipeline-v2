"""`StewardshipSource`: StewardIQ engagements, FIR VOICE ledger, historical proxy votes, and house policy/expectations,
each keyed back to the registry company through the stewardship key rules; keys that do not bridge are reported,
never dropped (spec agent-semantic-layer-ontology, Phase 2.1 + StewardIQ semantic extension)."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import Numeric, cast, func, select, text
from sqlalchemy.dialects.postgresql import REGCONFIG

from arp.core.company_names import NameFit, best_fits, fit
from arp.db.index_state import current_parser
from arp.db.models import Company, RfpLibraryEntry
from arp.db.postgres_models import (
    DocumentChunkModel,
    DocumentSectionModel,
    StwActivityModel,
    StwCommitmentModel,
    StwEngagementModel,
    StwEvidenceAssessmentModel,
    StwObjectiveLibraryModel,
    StwObjectiveModel,
    StwObjectiveVoteLinkModel,
    StwProgrammeExpectationModel,
    StwProgrammeModel,
    StwSectorMaterialRiskModel,
    StwTransitionModel,
    VoteDecisionModel,
    VoteDocumentModel,
    VoteItemModel,
    VoteMeetingModel,
    VoteRecommendationModel,
)
from arp.db.session import transaction
from arp.domains.data_hub.public import stw_company_uuid
from arp.domains.stewardiq.reporting.layer_a import VIEWS, _cell, complete_from_rule, is_held, level_from_rule
from arp.domains.stewardiq.vds_load import SOURCE as HOUSE_SOURCE
from arp.domains.stewardiq.vote_labels import (
    SECTIONS,
    expected,
    is_governance_proposal,
    named_sections,
    reason_parts,
    vote_subject,
)
from arp.platform.semantic import working
from arp.stewardship.npx_load import SOURCE as FILING_SOURCE

OPEN_ENGAGEMENT = ("open", "stalled")
OPEN_COMMITMENT = ("open",)
_MAX_SUMMARY_CHARS = 500
_MAX_SNIPPET_CHARS = 600
_CHAT_ONLY_PREFIX = "chat:"


def _iso(v: datetime | date | None) -> str | None:
    return v.isoformat() if v is not None else None


def _num(v: Decimal | float | int | None) -> float | None:
    return float(v) if v is not None else None


def _clip(text_val: str | None, limit: int = _MAX_SUMMARY_CHARS) -> str | None:
    if text_val is None or len(text_val) <= limit:
        return text_val
    return text_val[: limit - 1].rstrip() + "…"


def _parse_date_bound(raw: str | None, *, end_of_day: bool = False) -> datetime | None:
    if not raw:
        return None
    d = date.fromisoformat(raw[:10])
    if end_of_day:
        return datetime(d.year, d.month, d.day, 23, 59, 59, 999999, tzinfo=UTC)
    return datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=UTC)


def _snippet(body: str, needle: str, limit: int = _MAX_SNIPPET_CHARS) -> str:
    low = body.casefold()
    pos = low.find(needle.casefold()) if needle else -1
    if pos < 0:
        return _clip(body, limit) or ""
    start = max(0, pos - 160)
    end = min(len(body), start + limit)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(body) else ""
    return f"{prefix}{body[start:end].strip()}{suffix}"


def _matches_query(needle: str | None, *fields: str | None) -> bool:
    if not needle:
        return True
    tokens = [t for t in needle.casefold().split() if t]
    hay = " ".join(f or "" for f in fields).casefold()
    return all(t in hay for t in tokens)


class PostgresStewardshipSource:
    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = dsn

    @staticmethod
    def _bridge(s) -> tuple[dict[str, str | None], dict[str, str | None]]:
        """stw company key -> registry UUID (or None), and key -> name. A row's own `company_uuid` (added by migration
        0004, set by the war-room and VOICE seeds) wins over the key rules. Read through to_jsonb so a schema without
        that column (before 0004) still works."""
        keys, names = {}, {}
        rows = s.execute(text("SELECT company_id, name, to_jsonb(c) ->> 'company_uuid' FROM stw_companies c"))
        for key, name, own in rows:
            cid = own or stw_company_uuid(s, key)
            keys[key], names[key] = (str(cid) if cid else None), name
        return keys, names

    def _load_engagement_children(
        self, s, ids: list[str], company_keys: set[str], *,
        include_commitments: bool, include_votes: bool,
        include_activities: bool, include_transitions: bool,
        dt_from: datetime | None, dt_to: datetime | None,
    ) -> dict[str, defaultdict[str, list[dict[str, Any]]]]:
        out: dict[str, defaultdict[str, list[dict[str, Any]]]] = {
            "objectives": defaultdict(list), "commitments": defaultdict(list),
            "meetings": defaultdict(list), "activities": defaultdict(list), "transitions": defaultdict(list),
        }
        if not ids:
            return out
        for o in s.scalars(select(StwObjectiveModel).where(StwObjectiveModel.engagement_id.in_(ids))
                           .order_by(StwObjectiveModel.objective_id)):
            out["objectives"][o.engagement_id].append({
                "objective_id": o.objective_id, "description": o.description, "status": o.status,
                "target_date": o.target_date, "esg_theme": o.esg_theme, "current_milestone": o.current_milestone,
                "milestone_progress_pct": _num(o.milestone_progress_pct), "outcome": o.outcome,
            })
        if include_commitments:
            for c in s.scalars(select(StwCommitmentModel).where(StwCommitmentModel.engagement_id.in_(ids))
                               .order_by(StwCommitmentModel.commitment_id)):
                out["commitments"][c.engagement_id].append({
                    "commitment_id": c.commitment_id, "text": c.text, "status": c.status,
                    "target_date": c.target_date, "evidence": _clip(c.evidence, 300),
                })
        if include_votes and company_keys:
            for v in s.scalars(select(VoteMeetingModel).where(VoteMeetingModel.company_id.in_(company_keys), VoteMeetingModel.source != FILING_SOURCE)
                               .order_by(VoteMeetingModel.meeting_date, VoteMeetingModel.meeting_id)):
                out["meetings"][v.company_id].append({
                    "meeting_id": v.meeting_id, "meeting_date": _iso(v.meeting_date), "meeting_type": v.meeting_type,
                })
        if include_activities:
            aq = select(StwActivityModel).where(StwActivityModel.engagement_id.in_(ids))
            if dt_from is not None:
                aq = aq.where(StwActivityModel.occurred_at >= dt_from)
            if dt_to is not None:
                aq = aq.where(StwActivityModel.occurred_at <= dt_to)
            for a in s.scalars(aq.order_by(StwActivityModel.occurred_at.desc(), StwActivityModel.activity_id)):
                out["activities"][a.engagement_id].append({
                    "activity_id": a.activity_id, "objective_id": a.objective_id,
                    "activity_date": _iso(a.activity_date) or _iso(a.occurred_at),
                    "type": a.type, "channel": a.channel,
                    "company_counterparty_level": a.company_counterparty_level,
                    "company_receptiveness": a.company_receptiveness,
                    "e6_interaction_type": a.e6_interaction_type, "summary": _clip(a.summary),
                })
        if include_transitions:
            tq = select(StwTransitionModel).where(StwTransitionModel.engagement_id.in_(ids))
            if dt_from is not None:
                tq = tq.where(StwTransitionModel.changed_at >= dt_from)
            if dt_to is not None:
                tq = tq.where(StwTransitionModel.changed_at <= dt_to)
            for t in s.scalars(tq.order_by(StwTransitionModel.changed_at.desc(), StwTransitionModel.transition_id)):
                out["transitions"][t.engagement_id].append({
                    "transition_id": t.transition_id, "kind": t.kind, "stage": t.stage,
                    "changed_at": _iso(t.changed_at), "decided_by": t.decided_by, "reason": _clip(t.reason, 300),
                })
        return out

    def engagements(
        self, company_uuids: list[str] | None, *, status: str | None, theme: str | None,
        include_commitments: bool, include_votes: bool,
        date_from: str | None = None, date_to: str | None = None,
        include_activities: bool = False, include_transitions: bool = False,
        voice_eligible_only: bool = False, limit: int = 200,
    ) -> tuple[list[dict], list[str]]:
        dt_from, dt_to = _parse_date_bound(date_from), _parse_date_bound(date_to, end_of_day=True)
        with transaction(self.dsn) as s:
            keys, names = self._bridge(s)
            wanted = list(keys) if company_uuids is None else [k for k, v in keys.items() if v in set(company_uuids)]
            q = select(StwEngagementModel).where(StwEngagementModel.company_id.in_(wanted))
            if status is not None:
                q = q.where(StwEngagementModel.status == status)
            if theme is not None:
                q = q.where((StwEngagementModel.theme == theme) | (StwEngagementModel.fir_theme == theme))
            if voice_eligible_only:
                q = q.where(StwEngagementModel.voice_eligible.is_(True))
            if dt_from is not None:
                q = q.where(StwEngagementModel.started_at >= dt_from)
            if dt_to is not None:
                q = q.where(StwEngagementModel.started_at <= dt_to)
            engagements = s.scalars(
                q.order_by(StwEngagementModel.company_id, StwEngagementModel.engagement_id).limit(limit)
            ).all()
            ids = [e.engagement_id for e in engagements]
            children = self._load_engagement_children(
                s, ids, {e.company_id for e in engagements},
                include_commitments=include_commitments, include_votes=include_votes,
                include_activities=include_activities, include_transitions=include_transitions,
                dt_from=dt_from, dt_to=dt_to,
            )
            rows = [
                {
                    "engagement_id": e.engagement_id, "company_id": keys.get(e.company_id),
                    "stw_company_id": e.company_id, "company_name": names.get(e.company_id),
                    "theme": e.theme, "fir_theme": e.fir_theme, "rationale": _clip(e.rationale),
                    "status": e.status, "severity": e.severity,
                    "interaction_class": e.interaction_class, "voice_eligible": bool(e.voice_eligible),
                    "collaboration_mode": e.collaboration_mode, "coalition_role": e.coalition_role,
                    "milestone_stage": e.milestone_stage, "escalation_stage": e.escalation_stage,
                    "started_at": _iso(e.started_at),
                    "objectives": children["objectives"][e.engagement_id],
                    "commitments": children["commitments"][e.engagement_id],
                    "vote_meetings": children["meetings"][e.company_id],
                    "activities": children["activities"][e.engagement_id],
                    "transitions": children["transitions"][e.engagement_id],
                }
                for e in engagements
            ]
        unmapped = sorted({r["stw_company_id"] for r in rows if r["company_id"] is None})
        return rows, unmapped

    @staticmethod
    def _meetings_query(dt_from, dt_to, wanted_uuids: set[str] | None, wanted_keys: set[str], name_scopes):
        import contextlib
        import uuid as _uuid

        from sqlalchemy import or_

        mq = select(VoteMeetingModel.__table__)
        if dt_from is not None:
            mq = mq.where(VoteMeetingModel.meeting_date >= dt_from)
        if dt_to is not None:
            mq = mq.where(VoteMeetingModel.meeting_date <= dt_to)
        if wanted_uuids is None or name_scopes:
            return mq
        uuid_vals: list[_uuid.UUID] = []
        for c in wanted_uuids:
            with contextlib.suppress(ValueError):
                uuid_vals.append(_uuid.UUID(c))
        preds = [p for p in (
            VoteMeetingModel.company_uuid.in_(uuid_vals) if uuid_vals else None,
            VoteMeetingModel.company_id.in_(wanted_keys) if wanted_keys else None,
        ) if p is not None]
        return mq.where(or_(*preds)) if preds else None

    def votes(
        self, company_uuids: list[str] | None, *, date_from: str | None = None, date_to: str | None = None,
        category: str | None = None, against_management_only: bool = False, overrides_only: bool = False,
        summary_only: bool = False, limit: int = 200, name_scopes: list[tuple[str, list[str]]] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Historical proxy votes with rationales, policy overrides, engagement links, and summary-first stats.
        House votes win over the public fund filing: when a matched meeting has house votes, the filing's meetings are left out.
        `name_scopes` is one `(typed name, company UUIDs it resolves to)` per name; a meeting is in scope when its company
        is one of those or its issuer goes by the name (`_named_issuers`), and the scope is the union with `company_uuids`."""
        dt_from, dt_to = _parse_date_bound(date_from), _parse_date_bound(date_to, end_of_day=True)
        with transaction(self.dsn) as s:
            keys, names = self._bridge(s)
            wanted_uuids = set(company_uuids) if company_uuids is not None else None
            wanted_keys = {k for k, v in keys.items() if wanted_uuids is not None and v in wanted_uuids}

            mq = self._meetings_query(dt_from, dt_to, wanted_uuids, wanted_keys, name_scopes)
            if mq is None:
                return {**_empty_votes_result(), "name_scope": []}
            by_name: dict[str, list[VoteMeetingModel]] = {q: [] for q, _ in name_scopes or []}
            meetings: dict[str, VoteMeetingModel] = {}
            stored = s.execute(mq.order_by(VoteMeetingModel.meeting_date.desc())).all()
            registered = {str(i): n for i, n in s.execute(select(Company.id, Company.name).where(Company.id.in_({i for _, ids in name_scopes or [] for i in ids})))}
            held = {m.issuer_name for m in stored if m.issuer_name}
            issuers = {q: _named_issuers(held, q, [registered[i] for i in ids if i in registered]) for q, ids in name_scopes or []}
            for m in stored:
                uuid = str(m.company_uuid) if name_scopes and m.company_uuid is not None else None
                named = [q for q, ids in name_scopes or [] if uuid in ids or m.issuer_name in issuers[q]]
                for q in named:
                    by_name[q].append(m)
                if named or (wanted_uuids is None and name_scopes is None) or (
                    wanted_uuids is not None and (
                        (m.company_uuid is not None and str(m.company_uuid) in wanted_uuids)
                        or (m.company_id is not None and m.company_id in wanted_keys))):
                    meetings[m.meeting_id] = m
            if any(m.source == HOUSE_SOURCE for m in meetings.values()):  # "we" are the house, not the public fund filing
                meetings = {k: m for k, m in meetings.items() if m.source != FILING_SOURCE}
                by_name = {q: [m for m in ms if m.source != FILING_SOURCE] for q, ms in by_name.items()}
            voted_by = sorted({_VOTED_BY[m.source] for m in meetings.values() if m.source in _VOTED_BY})
            name_scope = [_name_scope(q, ms, names) for q, ms in by_name.items()]
            if not meetings:
                return {**_empty_votes_result(), "name_scope": name_scope}

            # table rows, not ORM objects: a question without a company reads every own vote (over 100,000)
            items = s.execute(
                select(VoteItemModel.__table__).where(VoteItemModel.meeting_id.in_(meetings))
                .order_by(VoteItemModel.meeting_id, VoteItemModel.item_number, VoteItemModel.item_id)
            ).all()
            # a subquery, not the ids: Postgres takes at most 65,535 parameters
            item_ids = select(VoteItemModel.item_id).where(VoteItemModel.meeting_id.in_(meetings))
            decisions: defaultdict[str, list[VoteDecisionModel]] = defaultdict(list)
            if items:
                for d in s.execute(select(VoteDecisionModel.__table__).where(VoteDecisionModel.item_id.in_(item_ids))
                                   .order_by(VoteDecisionModel.decision_id)):
                    decisions[d.item_id].append(d)
            recs = {
                r.item_id: r for r in s.scalars(
                    select(VoteRecommendationModel).where(VoteRecommendationModel.item_id.in_(item_ids))
                )
            } if items else {}
            links: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
            if items:
                for lk in s.scalars(select(StwObjectiveVoteLinkModel).where(
                    StwObjectiveVoteLinkModel.vote_item_id.in_(item_ids)
                )):
                    links[lk.vote_item_id].append({
                        "objective_id": lk.objective_id, "link_type": lk.link_type,
                        "link_note": _clip(lk.link_note, 250),
                    })

            matched = _assemble_vote_rows(
                items, meetings, decisions, recs, links, keys, names,
                category=category, against_management_only=against_management_only, overrides_only=overrides_only,
            )
            left_out = 0
            if _is_governance(category):
                about = [r for r in matched if not _other_matter(r, meetings[r["meeting_id"]].source)]
                matched, left_out = about, len(matched) - len(about)
            given, looked_at = None, matched
            published = {i: decs[-1].rationale for i, decs in decisions.items()}
            reasons = _reasons_named(matched, published)
            if reason:
                matched, given = _with_reason(matched, published, reason)
        if working.recording():
            _note_workings(looked_at, published, matched, given, reasons)
        summary = {**_summarize_votes(matched), "not_governance_count": left_out, "reason": given, "reasons": reasons}
        return {
            "summary": summary,
            "total_matching": len(matched),
            "truncated": (not summary_only) and len(matched) > limit,
            "rows": [] if summary_only else matched[:limit],
            "unmapped_keys": sorted({r["stw_company_id"] for r in matched if r["company_id"] is None and r["stw_company_id"]}),
            "name_scope": name_scope,
            "voted_by": voted_by,
        }

    def voice_ledger(
        self, company_uuids: list[str] | None, *, audience: Literal["external", "internal_audit"] = "external",
        theme: str | None = None, category: str | None = None, min_level: int | None = None,
        include_assessments: bool = True, limit: int = 200,
    ) -> dict[str, Any]:
        """FIR VOICE Layer A ledger straight from SQL reporting views, strictly enforcing external masking."""
        view = VIEWS[audience]
        wanted_uuids = set(company_uuids) if company_uuids is not None else None
        with transaction(self.dsn) as s:
            keys, _names = self._bridge(s)
            result = s.execute(text(f"SELECT * FROM {view} ORDER BY case_id, objective_id"))  # view from VIEWS allowlist
            cols = list(result.keys())
            raw_rows = [{c: _cell(v) for c, v in zip(cols, r, strict=True)} for r in result.fetchall()]
            complete_from_rule(s, raw_rows)
            dialogues = int(s.execute(text("SELECT count(*) FROM stw_engagements WHERE NOT voice_eligible")).scalar() or 0)

            filtered = []
            for r in raw_rows:
                raw_cid = r.get("company_uuid") or r.get("company_id")
                cid = keys.get(str(raw_cid), str(raw_cid) if raw_cid is not None else None)
                r["company_id_canonical"] = cid
                if wanted_uuids is not None and cid not in wanted_uuids:
                    continue
                if theme and theme.casefold() not in str(
                    r.get("esg_theme") or r.get("fir_theme") or r.get("theme") or ""
                ).casefold():
                    continue
                if category and str(r.get("derived_voice_category") or "").casefold() != category.casefold():
                    continue
                level = r.get("reportable_influence_level")
                if min_level is not None and (level is None or int(level) < min_level):
                    continue
                filtered.append(r)

            assessments_by_obj: dict[str, dict[str, Any]] = {}
            if include_assessments and filtered:
                obj_ids = [str(r["objective_id"]) for r in filtered if r.get("objective_id")]
                if obj_ids:
                    for a in s.scalars(
                        select(StwEvidenceAssessmentModel)
                        .where(StwEvidenceAssessmentModel.objective_id.in_(obj_ids))
                        .order_by(StwEvidenceAssessmentModel.assessment_date.desc(), StwEvidenceAssessmentModel.created_at.desc())
                    ):
                        assessments_by_obj.setdefault(a.objective_id, {
                            "assessment_id": a.assessment_id, "assessment_date": _iso(a.assessment_date),
                            "influence_level": a.influence_level, "validation_status": a.validation_status,
                            "validator_name": a.validator_name,
                            "verifiable_outcomes": _clip(a.verifiable_outcomes, 400),
                            "influence_rationale": _clip(a.influence_rationale, 400),
                        })

        out_rows = []
        for r in filtered[:limit]:
            asm = assessments_by_obj.get(str(r.get("objective_id")))
            if asm and audience == "external" and level_from_rule(r):
                asm = None  # the level of this row is the rule's, the stored one is not for clients
            elif asm and audience == "external" and r["reporting_gate_status"] != "REPORTABLE":
                asm = {
                    "assessment_id": asm["assessment_id"], "assessment_date": asm["assessment_date"],
                    "influence_level": None, "validation_status": asm["validation_status"],
                    "validator_name": None, "verifiable_outcomes": "WITHHELD (pending independent VOICE validation)",
                    "influence_rationale": "WITHHELD (external audience gate)",
                }
            out_rows.append({**r, "latest_assessment": asm})

        return {
            "audience": audience,
            "view": view,
            "total_matching": len(filtered),
            "truncated": len(filtered) > limit,
            "masked_l3_count": sum(1 for r in filtered if is_held(r)),
            "excluded_dialogues_count": dialogues,
            "rows": out_rows,
        }

    def policy(
        self, query: str | None = None, *, programme_id: str | None = None, sector_code: str | None = None,
        pillar: str | None = None, include_documents: bool = True, doc_limit: int = 10,
    ) -> dict[str, Any]:
        """Hybrid house governance stance: structured programmes/expectations/sector risks + policy/proxy passages."""
        with transaction(self.dsn) as s:
            progs = s.scalars(select(StwProgrammeModel).where(StwProgrammeModel.active.is_(True))
                              .order_by(StwProgrammeModel.programme_id)).all()
            if programme_id:
                progs = [p for p in progs if p.programme_id == programme_id]

            exp_q = select(StwProgrammeExpectationModel).where(StwProgrammeExpectationModel.active.is_(True))
            if programme_id:
                exp_q = exp_q.where(StwProgrammeExpectationModel.programme_id == programme_id)
            exps = [
                {
                    "expectation_id": e.expectation_id, "programme_id": e.programme_id,
                    "library_code": e.library_code, "title": e.title,
                    "expectation_rule": e.expectation_rule, "ambition_level": e.ambition_level,
                    "linked_field_id": e.linked_field_id,
                }
                for e in s.scalars(exp_q.order_by(StwProgrammeExpectationModel.programme_id, StwProgrammeExpectationModel.display_order))
                if _matches_query(query, e.title, e.expectation_rule, e.programme_id, e.library_code)
            ]

            lib_q = select(StwObjectiveLibraryModel).where(StwObjectiveLibraryModel.active.is_(True))
            if pillar:
                lib_q = lib_q.where(StwObjectiveLibraryModel.esg_pillar == pillar)
            library = [
                {
                    "library_code": o.library_code, "esg_pillar": o.esg_pillar, "esg_theme": o.esg_theme,
                    "default_ambition": o.default_ambition, "default_expectation": o.default_expectation,
                }
                for o in s.scalars(lib_q.order_by(StwObjectiveLibraryModel.library_code))
                if _matches_query(query, o.esg_theme, o.esg_pillar, o.default_expectation, o.library_code)
            ]

            risk_q = select(StwSectorMaterialRiskModel)
            if sector_code:
                risk_q = risk_q.where(StwSectorMaterialRiskModel.sector_code == sector_code)
            if pillar:
                risk_q = risk_q.where(StwSectorMaterialRiskModel.risk_pillar == pillar)
            risks = [
                {
                    "sector_risk_id": r.sector_risk_id, "sector_code": r.sector_code,
                    "risk_pillar": r.risk_pillar, "risk_title": r.risk_title,
                    "materiality_level": r.materiality_level, "rationale": r.rationale,
                    "policy_version": r.policy_version,
                }
                for r in s.scalars(risk_q.order_by(StwSectorMaterialRiskModel.sector_code, StwSectorMaterialRiskModel.sector_risk_id))
                if _matches_query(query, r.sector_code, r.risk_title, r.rationale, r.risk_pillar)
            ]

            rfp_rows = _load_rfp_library_entries(s, query, doc_limit)
            doc_hits = _search_policy_passages(s, query, doc_limit) if (include_documents and query) else []
            prog_rows = [
                {
                    "programme_id": p.programme_id, "label": p.label,
                    "description": p.description, "fir_theme": p.fir_theme,
                }
                for p in progs
                if _matches_query(query, p.label, p.description, p.fir_theme, p.programme_id) or not query
            ]

        return {
            "programmes": prog_rows,
            "expectations": exps,
            "objective_library": library,
            "sector_material_risks": risks,
            "rfp_library_entries": rfp_rows,
            "document_passages": doc_hits,
        }

    def open_counts(self, company_uuids: list[str], metric_id: str) -> dict[str, int]:
        """Open engagements (`open`, `stalled`) or open commitments per registry company."""
        with transaction(self.dsn) as s:
            keys, _names = self._bridge(s)
            wanted = set(company_uuids)
            by_key = {k: v for k, v in keys.items() if v in wanted}
            E, C = StwEngagementModel, StwCommitmentModel
            if metric_id == "open_engagements":
                q = select(E.company_id).where(E.company_id.in_(by_key), E.status.in_(OPEN_ENGAGEMENT))
            else:
                q = select(E.company_id).join(C, C.engagement_id == E.engagement_id).where(
                    E.company_id.in_(by_key), C.status.in_(OPEN_COMMITMENT))
            counts: dict[str, int] = defaultdict(int)
            for key in s.scalars(q):
                counts[by_key[key]] += 1
        return dict(counts)


_VOTED_BY = {HOUSE_SOURCE: "our own funds", FILING_SOURCE: "a public index fund (its N-PX filing), not our own funds"}


def _empty_votes_result() -> dict[str, Any]:
    return {
        "summary": {
            "total_items": 0, "meetings_count": 0, "for_count": 0, "against_count": 0,
            "abstain_count": 0, "withhold_count": 0, "against_management_count": 0, "override_count": 0,
            "linked_to_engagement_count": 0, "by_company": {}, "by_category": {}, "by_year": {},
            "against_management_pct": 0.0, "against_management_by_company": {}, "against_management_by_category": {}, "notable": [],
        },
        "total_matching": 0, "truncated": False, "rows": [], "unmapped_keys": [], "name_scope": [], "voted_by": [],
    }


def _named_issuers(issuers: set[str], name: str, registered: list[str]) -> set[str]:
    """The `issuers` that hold the typed name as whole words and fit it best. When it is the name of a `registered`
    company, only the bare name counts: "Apple Hospitality REIT" is another company. "Toyota" is the start of several
    registered names, so every issuer that starts with it counts, linked to the registry or not."""
    word = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)
    held = {i: i for i in issuers if word.search(i)}
    group = len(registered) > 1 and all(fit(name, r) == NameFit.LEADING_WORDS for r in registered)
    loosest = NameFit.LETTERS if not registered else NameFit.LEADING_WORDS if group else NameFit.REGISTERED_SHARE
    return {i for i in best_fits(name, held) if fit(name, i) <= loosest}


def _name_scope(name: str, meetings: list[VoteMeetingModel], names: dict[str, str | None]) -> dict[str, Any]:
    issuers = {m.issuer_name or (names.get(m.company_id) if m.company_id else None) for m in meetings} - {None}
    return {"query": name, "matched_issuers": sorted(issuers)[:10], "meetings": len(meetings)}


def _is_override(r: dict[str, Any]) -> bool:
    return bool(r.get("override_reason") or (
        r.get("policy_direction") and r.get("final_direction") and r["policy_direction"] != r["final_direction"]
    ))


def _pct(part: int, whole: int) -> float:
    return round(part / whole * 100, 2) if whole else 0.0


# "Governance" in a question means every governance topic, not only the categories that hold the word.
_GOVERNANCE_CATEGORIES = ("GOVERNANCE", "DIRECTOR ELECTIONS", "SAY-ON-PAY", "AUDIT-RELATED", "COMPENSATION",
                          "CAPITAL STRUCTURE", "SHAREHOLDER RIGHTS")


def _category_parts(category: str | None) -> tuple[str, ...]:
    """What an item's N-PX category must hold one of; empty for no filter."""
    if not category:
        return ()
    return tuple(c.casefold() for c in (_GOVERNANCE_CATEGORIES if _is_governance(category) else (category,)))


def _is_governance(category: str | None) -> bool:
    return (category or "").strip().casefold() == "governance"


def _other_matter(row: dict[str, Any], source: str | None) -> bool:
    """A shareholder proposal of our own votes that only the loader's catch-all category files under shareholder rights."""
    return source == HOUSE_SOURCE and row["proponent"] == "shareholder" and not is_governance_proposal(row["description"] or "")


def _assemble_vote_rows(
    items: list[VoteItemModel], meetings: dict[str, VoteMeetingModel],
    decisions: dict[str, list[VoteDecisionModel]], recs: dict[str, VoteRecommendationModel],
    links: dict[str, list[dict[str, Any]]], keys: dict[str, str | None], names: dict[str, str | None],
    *, category: str | None, against_management_only: bool, overrides_only: bool,
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    parts = _category_parts(category)
    for item in items:
        if parts and not any(p in c.casefold() for c in (item.categories or []) for p in parts):
            continue
        decs = decisions.get(item.item_id) or []
        dec = decs[-1] if decs else None  # the vote of the decision with the greatest decision_id
        rec = recs.get(item.item_id)
        against_mgmt = any(d.against_management for d in decs)
        is_override = bool(rec and (rec.override_reason or rec.policy_direction != rec.final_direction))
        if against_management_only and not against_mgmt:
            continue
        if overrides_only and not is_override:
            continue
        m = meetings[item.meeting_id]
        cid = str(m.company_uuid) if m.company_uuid else (keys.get(m.company_id) if m.company_id else None)
        matched.append({
            "meeting_id": m.meeting_id, "meeting_date": _iso(m.meeting_date), "meeting_type": m.meeting_type,
            "company_id": cid, "stw_company_id": m.company_id,
            "issuer_name": m.issuer_name or (names.get(m.company_id) if m.company_id else None),
            "item_id": item.item_id, "item_number": item.item_number,
            "description": _clip(item.description, 300), "categories": list(item.categories or []),
            "proponent": item.proponent, "management_recommendation": item.management_recommendation,
            "vote": dec.vote if dec else (rec.final_direction if rec else None),
            "against_management": against_mgmt,
            "rationale": _clip(dec.rationale if dec else None, 400),
            "policy_direction": rec.policy_direction if rec else None,
            "final_direction": rec.final_direction if rec else None,
            "override_reason": _clip(rec.override_reason if rec else None, 300),
            "linked_objectives": links.get(item.item_id, []),
        })
    return matched


def _with_reason(rows: list[dict[str, Any]], published: dict[str, str | None], reason: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The votes against management whose published reason names `reason`, and how they compare with the others on such items."""
    parts = {r["item_id"]: reason_parts(reason, published.get(r["item_id"])) for r in rows if r["against_management"]}
    found = [r | {"rationale": re.sub(r"\s*\n\s*", "\n", published[r["item_id"]] or "").strip()} for r in rows if parts.get(r["item_id"])]  # in full
    subjects = {_subject(r) for r in found} or {"elections"}
    alike = [r for r in rows if _subject(r) in subjects]

    def count(some: list[dict[str, Any]]) -> dict[str, int]:
        against = [r for r in some if r["against_management"]]
        return {"votes": len(some), "against_management": len(against), "with_published_reason": sum(bool(published.get(r["item_id"])) for r in against),
                "items": sum(bool(parts[r["item_id"]]) for r in against)}

    companies, years = defaultdict(list), defaultdict(list)
    for r in sorted(alike, key=lambda r: (r["meeting_date"] or "", r["description"] or "")):
        companies[_company_name(r)].append(r)
        years[(r["meeting_date"] or "")[:4]].append(r)
    total = count(alike)
    return found, {
        "reason": reason, "subjects": sorted(subjects), **total, "without_published_reason": total["against_management"] - total["with_published_reason"],
        "by_year": {y: count(some) for y, some in sorted(years.items())},
        "guidelines": expected(reason, [published.get(r["item_id"]) for r in found]),
        "companies": [{"company": c, **count(some), **_named(some, parts)} for c, some in sorted(companies.items())]
        if len(companies) <= SUBJECT_COMPANIES else [],
    }


def _reasons_named(rows: list[dict[str, Any]], published: dict[str, str | None]) -> dict[str, Any] | None:
    """How often each thing our guidelines ask for was a published reason for a vote against management, how often it was the only one, and
    both per company; the most frequent first. A vote can name several. None when the read covers too many companies."""
    against = [r for r in rows if r["against_management"]]
    if not against or len({_company_name(r) for r in rows}) > SUBJECT_COMPANIES:
        return None
    found: dict[str, dict[str, Any]] = {}
    unnamed = 0
    for r in against:
        named = named_sections(published.get(r["item_id"]))
        unnamed += bool(published.get(r["item_id"])) and not named
        for section in named:
            entry = found.setdefault(section, {"section": section, "expects": SECTIONS[section]["expects"], "votes": 0, "alone": 0, "companies": Counter()})
            entry["votes"] += 1
            entry["alone"] += len(named) == 1
            entry["companies"][_company_name(r)] += 1
    return {"against_management": len(against), "without_published_reason": sum(not published.get(r["item_id"]) for r in against), "without_section": unnamed,
            "companies": sorted({_company_name(r) for r in rows}), "rows": sorted(found.values(), key=lambda e: (-e["votes"], -e["alone"], e["section"]))}


def _named(rows: list[dict[str, Any]], parts: dict[str, list[str]]) -> dict[str, Any]:
    """Who the reason was given for, by meeting, and which parts of it."""
    who: defaultdict[str, list[str]] = defaultdict(list)
    for r in rows:
        if parts.get(r["item_id"]):
            name = re.sub(r"^(?:Re-?)?elect (?:Director )?(.*?)(?: as .*)?$", r"\1", r["description"] or "", flags=re.IGNORECASE)
            who[(r["meeting_date"] or "")[:10]].append(name)
    return {"parts": Counter(p for r in rows for p in parts.get(r["item_id"], [])), "candidates": who}


def _company_name(row: dict[str, Any]) -> str:
    return row.get("issuer_name") or row.get("company_id") or "unknown"


def _subject(row: dict[str, Any]) -> str:
    return vote_subject(row.get("description"), row.get("categories") or [], row.get("proponent"))


def _votes_working(rows: list[dict[str, Any]], published: dict[str, str | None], found: list[dict[str, Any]], given: dict[str, Any] | None) -> working.Working:
    """Every vote that was counted, for the audit trail: with a named reason those on the same subjects, else all that matched."""
    names = {r["item_id"] for r in found}
    if given:
        rows = [r for r in rows if _subject(r) in given["subjects"]]
    said = sorted({p for c in given["companies"] for p in c["parts"]}) if given else []
    columns = ["group", "year", "meeting_date", "meeting_type", "item", "proposal", "subject", "management", "vote", "against_management",
               *(["with_reason", "without_reason", "names_reason", *(f"part_{p}" for p in said)] if given else ["first_of_meeting", "group_subject"]), "rationale", "item_id"]
    body, meetings = [], set()
    for r in rows:
        against, why = bool(r["against_management"]), (published.get(r["item_id"]) or "").strip()
        parts = reason_parts(given["reason"], why) if given and against else []
        body.append([_company_name(r), (r["meeting_date"] or "")[:4], (r["meeting_date"] or "")[:10], r["meeting_type"], r["item_number"], r["description"],
                     _subject(r), r["management_recommendation"], r["vote"], int(against),
                     *([int(against and bool(why)), int(against and not why), int(r["item_id"] in names), *(int(p in parts) for p in said)] if given else
                       [int(r["meeting_id"] not in meetings), f"{_company_name(r)}: {_subject(r)}"]), why if len(why) <= 2000 else why[:2000] + "…", r["item_id"]])
        meetings.add(r["meeting_id"])
    counted = given or {"votes": len(rows), "against_management": sum(bool(r["against_management"]) for r in rows)}
    keys = [("votes", None), ("against_management", "against_management"), *([("with_published_reason", "with_reason"), ("items", "names_reason")] if given else [])]

    def told(key: str) -> str:
        return given["reason"] if given and key == "items" else key

    figures = [working.Figure(told(key), counted[key], column) for key, column in keys]
    if given:
        figures.append(working.Figure("without_published_reason", given["without_published_reason"], "without_reason"))
        figures += [working.Figure(f"{c['company']}: {told(key)}", c[key], column, where=("group", c["company"])) for c in given["companies"] for key, column in keys]
        figures += [working.Figure(f"{c['company']}: part_{p}", n, f"part_{p}", where=("group", c["company"])) for c in given["companies"] for p, n in c["parts"].items()]
        figures += [working.Figure(f"{year}: {told(key)}", c[key], column, where=("year", year)) for year, c in given["by_year"].items() for key, column in keys]
    else:
        figures += [working.Figure("against_share", _pct(counted["against_management"], len(rows)), "against_management", len(rows), 100),
                    working.Figure("meetings", len(meetings), "first_of_meeting"), *_company_figures(rows)]
    return working.Working("count_votes", columns, body, figures, facts={"reason": (given or {}).get("reason")})


def _company_figures(rows: list[dict[str, Any]]) -> list[working.Figure]:
    """The votes and those against management by company, and by company and subject, as the text of an answer names them."""
    groups: defaultdict[tuple[str, str], list[bool]] = defaultdict(list)
    for r in rows:
        groups["group", _company_name(r)].append(bool(r["against_management"]))
        groups["group_subject", f"{_company_name(r)}: {_subject(r)}"].append(bool(r["against_management"]))
    if sum(column == "group" for column, _ in groups) > SUBJECT_COMPANIES:
        return []
    return [working.Figure(f"{name}: {key}", counted, numerator, where=(column, name)) for (column, name), against in groups.items()
            for key, numerator, counted in (("against_management", "against_management", sum(against)), ("votes", None, len(against)))]


def _note_workings(rows: list[dict[str, Any]], published: dict[str, str | None], found: list[dict[str, Any]], given: dict[str, Any] | None, reasons: dict[str, Any] | None) -> None:
    working.note(_votes_working(rows, published, found, given))
    if reasons:
        working.note(_reasons_working(rows, published, reasons))


def _reasons_working(rows: list[dict[str, Any]], published: dict[str, str | None], reasons: dict[str, Any]) -> working.Working:
    """One row for each reason of each vote against management, for the audit trail; `counted_vote` is 1 on the first row of a vote only."""
    columns = ["group", "meeting_date", "item", "proposal", "counted_vote", "section", "guideline", "only_reason", "group_guideline", "item_id"]
    body = []
    for r in rows:
        if not r["against_management"]:
            continue
        why, company = published.get(r["item_id"]), _company_name(r)
        named = sorted(named_sections(why)) or ["no_section" if why else "no_reason"]
        body += [[company, (r["meeting_date"] or "")[:10], r["item_number"], r["description"], int(i == 0), section if section in SECTIONS else None, section,
                  int(len(named) == 1 and section in SECTIONS), f"{company}: {section}", r["item_id"]] for i, section in enumerate(named)]
    figures = [working.Figure("against_management", reasons["against_management"], "counted_vote"),
               working.Figure("no_reason", reasons["without_published_reason"], where=("guideline", "no_reason")),
               working.Figure("no_section", reasons["without_section"], where=("guideline", "no_section"))]
    for r in reasons["rows"]:
        section = r["section"]
        figures += [working.Figure(section, r["votes"], where=("guideline", section)), working.Figure(f"{section}: only_reason", r["alone"], "only_reason", where=("guideline", section)),
                    *(working.Figure(f"{company}: {section}", r["companies"][company], where=("group_guideline", f"{company}: {section}")) for company in reasons["companies"])]
    return working.Working("count_reasons", columns, body, figures)


def _summarize_votes(rows: list[dict[str, Any]]) -> dict[str, Any]:
    vote_counts = Counter((r.get("vote") or "").upper() for r in rows)
    by_company = Counter(r.get("issuer_name") or r.get("company_id") or "unknown" for r in rows)
    by_category = Counter(cat for r in rows for cat in (r.get("categories") or []))
    against = [r for r in rows if r.get("against_management")]
    years: dict[str, list[int]] = {}
    for r in rows:
        if r.get("meeting_date"):
            tally = years.setdefault(str(r["meeting_date"])[:4], [0, 0])
            tally[0] += 1
            tally[1] += bool(r.get("against_management"))
    newest = sorted(against, key=lambda r: r.get("meeting_date") or "", reverse=True)
    notable = sorted(newest, key=lambda r: r.get("proponent") != "shareholder")[:10]  # shareholder proposals first
    return {
        "by_year": {y: {"items": n, "against_management": a, "against_management_pct": _pct(a, n)} for y, (n, a) in sorted(years.items())},
        "against_management_pct": _pct(len(against), len(rows)),
        "against_management_by_company": dict(Counter(r.get("issuer_name") or r.get("company_id") or "unknown" for r in against).most_common(25)),
        "against_management_by_category": dict(Counter(c for r in against for c in (r.get("categories") or [])).most_common(10)),
        "notable": [
            {"issuer": r.get("issuer_name"), "meeting_date": r.get("meeting_date"), "description": _clip(r.get("description"), 200),
             "vote": r.get("vote"), "management_recommendation": r.get("management_recommendation"), "categories": r.get("categories"),
             "override": _is_override(r)}
            for r in notable
        ],
        "total_items": len(rows),
        "meetings_count": len({r["meeting_id"] for r in rows}),
        "for_count": vote_counts.get("FOR", 0),
        "against_count": vote_counts.get("AGAINST", 0),
        "abstain_count": vote_counts.get("ABSTAIN", 0),
        "withhold_count": vote_counts.get("WITHHOLD", 0),
        "against_management_count": sum(1 for r in rows if r.get("against_management")),
        "override_count": sum(1 for r in rows if _is_override(r)),
        "linked_to_engagement_count": sum(1 for r in rows if r.get("linked_objectives")),
        "by_company": dict(by_company.most_common(25)),
        "by_category": dict(by_category.most_common(25)),
        "by_subject": _by_subject(rows) if len(by_company) <= SUBJECT_COMPANIES else [],
        "first_meeting": min((r["meeting_date"][:10] for r in rows if r.get("meeting_date")), default=None),
        "last_meeting": max((r["meeting_date"][:10] for r in rows if r.get("meeting_date")), default=None),
    }


SUBJECT_COMPANIES = 10


def _by_subject(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tally: defaultdict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        key = _company_name(r), _subject(r)
        tally[key][0] += 1
        tally[key][1] += bool(r.get("against_management"))
    return [{"company": c, "subject": s, "items": n, "against_management": a}
            for (c, s), (n, a) in sorted(tally.items(), key=lambda e: (e[0][0], -e[1][0]))]


def _load_rfp_library_entries(s, query: str | None, limit: int) -> list[dict[str, Any]]:
    """Compliance-approved RFP library Q&As (e.g. AM Stewardship Statement) matching the policy query."""
    today = datetime.now(UTC).date()
    rows: list[dict[str, Any]] = []
    stmt = (
        select(RfpLibraryEntry)
        .where(RfpLibraryEntry.status == "active")
        .order_by(RfpLibraryEntry.approved_on.desc(), RfpLibraryEntry.id)
    )
    for entry in s.scalars(stmt):
        tags_text = " ".join(str(t) for t in (entry.tags or []))
        if not _matches_query(query, entry.question, entry.answer, entry.source_file, entry.source_location, tags_text):
            continue
        rows.append({
            "id": entry.id, "question": entry.question, "answer": _clip(entry.answer, 900),
            "tags": list(entry.tags or []), "source_file": entry.source_file,
            "source_location": entry.source_location, "approved_on": _iso(entry.approved_on),
            "review_by": _iso(entry.review_by), "stale": bool(entry.review_by and entry.review_by < today),
        })
        if len(rows) >= limit:
            break
    return rows


def _search_policy_passages(s, query: str, limit: int) -> list[dict[str, Any]]:
    """Hybrid unstructured policy/proxy grounding across indexed document chunks and vote_documents."""
    hits: list[dict[str, Any]] = []
    tsq = func.websearch_to_tsquery(cast("simple", REGCONFIG), query)
    rank = func.round(cast(func.ts_rank_cd(DocumentChunkModel.tsv, tsq), Numeric), 6)
    stmt = (
        select(DocumentChunkModel, DocumentSectionModel.heading, rank.label("rank"))
        .join(DocumentSectionModel, DocumentSectionModel.section_id == DocumentChunkModel.section_id)
        .where(
            DocumentChunkModel.tsv.op("@@")(tsq),
            current_parser(),
            ~DocumentChunkModel.company_id.startswith(_CHAT_ONLY_PREFIX, autoescape=True),
        )
        .order_by(rank.desc(), DocumentChunkModel.chunk_id)
        .limit(limit)
    )
    for chunk, heading, score in s.execute(stmt).all():
        hits.append({
            "source": "document_chunk", "doc_id": chunk.doc_id, "doc_type": chunk.doc_type,
            "heading": heading, "page": chunk.page, "text": _clip(chunk.text, _MAX_SNIPPET_CHARS),
            "rank": float(score),
        })
    remaining = max(0, limit - len(hits))
    if remaining:
        for doc in s.scalars(select(VoteDocumentModel).order_by(VoteDocumentModel.filed_at.desc()).limit(50)):
            if _matches_query(query, doc.title, doc.text):
                hits.append({
                    "source": "vote_document", "doc_id": doc.document_id, "doc_type": doc.form or "proxy",
                    "heading": doc.title, "page": None, "text": _snippet(doc.text, query), "rank": 1.0,
                })
                if len(hits) >= limit:
                    break
    return hits
