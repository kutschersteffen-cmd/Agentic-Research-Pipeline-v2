"""Loading what a case study is compiled from, and the steps on its stored document (spec engagement-case-studies).

The document lives in `app_documents`, namespace `case_studies`, key = the issue id. Every change runs inside
`JsonDocumentRepo.update`. The loader reads in batches, so a list of 200 issues costs the queries of a list of 20."""

from __future__ import annotations

import logging
from collections import defaultdict
from uuid import UUID

from sqlalchemy import Text, bindparam, select, text

from arp.db import models as m
from arp.db.company_view import _primary_citations
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import StwCompanyModel, StwEngagementModel
from arp.db.session import transaction
from arp.domains.stewardiq.case_studies import document, versions
from arp.domains.stewardiq.case_studies.content import FactView, Inputs, build, record_texts, sha256_of
from arp.domains.stewardiq.reporting.layer_a import is_held
from arp.schemas.common import now_iso
from arp.schemas.engagement import EngagementIssue, EngagementRecord
from arp.stewardship.config_store import PolicyStore
from arp.storage.postgres_engagement_store import DESK_EVENT, PostgresEngagementStore

logger = logging.getLogger(__name__)

NAMESPACE = "case_studies"
VERSIONS = "engagement_case_versions"
TEXT_CHANGED = "Text changed"
SCHEMES = (m.IdScheme.ISIN, m.IdScheme.LEI, m.IdScheme.TICKER)
SIMULATED_SLUG = "simulated"
_LEVELS = text(
    "SELECT case_id, objective_id, reportable_influence_level, reporting_gate_status "
    "FROM v_voice_layer_a_external WHERE case_id IN :ids"
).bindparams(bindparam("ids", expanding=True, type_=Text))

# The contacts of an engagement, at the time they were stored where that is known, and what a person did on the desk; a
# closing of the older routes is a contact there.
_NEWEST_EVENT = text("""
    SELECT title FROM (
        SELECT COALESCE(stored.at, a.occurred_at) AS at, CASE WHEN a.summary LIKE 'Outcome (%' THEN 'Closed' ELSE COALESCE(
                   a.extension_metadata -> 'contact' ->> 'title',
                   INITCAP(REPLACE(NULLIF(COALESCE(a.activity_type, a.type), 'other'), '_', ' ')), 'Contact') END AS title
        FROM stw_activities a LEFT JOIN stw_events stored
            ON stored.event_type = 'correspondence_added' AND stored.detail ->> 'entry_id' = a.activity_id
        WHERE a.engagement_id = :id
        UNION ALL
        SELECT at, detail ->> 'title' FROM stw_events WHERE event_type = :desk AND detail ->> 'issue_id' = :id
    ) happened ORDER BY at DESC NULLS LAST LIMIT 1""")

Target = tuple[EngagementRecord, EngagementIssue]


def newest_event(dsn: str, issue_id: str) -> str:
    with transaction(dsn) as s:
        return s.scalar(_NEWEST_EVENT, {"id": issue_id, "desk": DESK_EVENT}) or "Engagement started"


def newest_versions(dsn: str) -> dict[str, dict]:
    """The newest stored version of every engagement that has one, without reading the older ones."""
    doc = m.AppDocument
    with transaction(dsn) as s:
        return dict(s.execute(select(doc.doc_key, doc.payload["versions"][-1]).where(doc.namespace == VERSIONS)).tuples().all())


def _fact_views(session, uuids: set[UUID], fields: set[str]) -> dict[tuple[UUID, str, str, int], FactView]:
    """The current fact of each (company, field, basis, year): the one with the latest period end in that year."""
    f = m.CompanyFact
    rows = session.execute(
        select(f, m.FieldObservation, m.DataSource)
        .join(m.FieldObservation, m.FieldObservation.id == f.observation_id)
        .outerjoin(m.DataSource, m.DataSource.source_id == m.FieldObservation.source_id)
        .where(f.company_id.in_(uuids), f.field_id.in_(fields), f.valid_to.is_(None), f.period_end.is_not(None))
        .order_by(f.period_end)
    ).all()
    titles = _primary_citations(session, [obs.id for _, obs, _ in rows])
    out = {}
    for fact, obs, source in rows:  # ordered by period end: the latest in a year overwrites
        title = titles[obs.id][1] if obs.id in titles else None
        out[(fact.company_id, fact.field_id, fact.basis, fact.period_end.year)] = FactView(
            value=None if fact.canonical_value is None else float(fact.canonical_value), unit=fact.canonical_unit,
            status=fact.status.value, simulated=source is not None and source.slug == SIMULATED_SLUG,
            internal_only=source is not None and source.licence == m.Licence.INTERNAL_ONLY,
            source=title or (source.name if source is not None else obs.source_kind.value),
            from_provider=obs.source_kind == m.SourceKind.PROVIDER,
        )  # fmt: skip
    return out


def load_inputs(dsn: str, targets: list[Target], choices: dict[str, dict | None]) -> dict[str, Inputs]:
    """The `Inputs` of every (record, issue) in `targets`, by issue id. `choices` holds each issue's figure choice."""
    company_ids = sorted({r.company_id for r, _ in targets})
    issue_ids = [i.issue_id for _, i in targets]
    fields = {c["field_id"] for c in choices.values() if c}
    with transaction(dsn) as s:
        stw = {  # stewardship company id -> registry company id
            company_id: company_uuid
            for company_id, company_uuid in s.execute(
                select(StwCompanyModel.company_id, StwCompanyModel.company_uuid).where(
                    StwCompanyModel.company_id.in_(company_ids)
                )
            )
        }
        uuids = {u for u in stw.values() if u}
        absorbed = defaultdict(set)  # survivor -> the companies merged into it
        for survivor, value in s.execute(select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(
            m.CompanyIdentifier.company_id.in_(uuids), m.CompanyIdentifier.scheme == str(m.IdScheme.MERGED_INTO),
            m.CompanyIdentifier.valid_to.is_(None),
        )):  # fmt: skip
            absorbed[survivor].add(UUID(value))
        every = uuids | {u for us in absorbed.values() for u in us}
        companies = {  # registry company id -> (name, sector, restricted)
            row.id: (row.name, row.sector, bool(row.is_restricted))
            for row in s.execute(
                select(m.Company.id, m.Company.name, m.Company.sector, m.Company.is_restricted).where(m.Company.id.in_(every))
            )
        }
        names, identifiers = defaultdict(set), defaultdict(set)
        for company_uuid, name in s.execute(
            select(StwCompanyModel.company_uuid, StwCompanyModel.name).where(StwCompanyModel.company_uuid.in_(every))
        ):
            names[company_uuid].add(name or "")
        for company_uuid, value in s.execute(select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(
            m.CompanyIdentifier.company_id.in_(every), m.CompanyIdentifier.scheme.in_([str(x) for x in SCHEMES])
        )):  # fmt: skip
            identifiers[company_uuid].add(value)
        levels = defaultdict(dict)
        for case_id, objective_id, level, gate in s.execute(_LEVELS, {"ids": issue_ids}):
            if level is not None and not is_held({"reporting_gate_status": gate}):
                levels[case_id][objective_id] = str(level)
        next_steps = dict(s.execute(select(StwEngagementModel.engagement_id, StwEngagementModel.extension_metadata["next_step"]).where(
            StwEngagementModel.engagement_id.in_(issue_ids))).all())  # fmt: skip
        facts = _fact_views(s, uuids, fields)
    closed = {issue_id: at.date().isoformat() for issue_id, at in PostgresEngagementStore(dsn).closed_at().items()}
    blocklist = PolicyStore(dsn).active("phrase_blocklist")
    out = {}
    for record, issue in targets:
        company_uuid = stw.get(record.company_id)
        group = ({company_uuid} | absorbed[company_uuid]) if company_uuid else set()
        company = companies.get(company_uuid)  # (name, sector, restricted) or None
        choice = choices.get(issue.issue_id)
        out[issue.issue_id] = Inputs(
            record=record, issue=issue, next_step=next_steps.get(issue.issue_id), closed_on=closed.get(issue.issue_id),
            register_sector=company[1] if company else None, linked=company is not None,
            company_key=str(company_uuid) if company_uuid else record.company_id,
            restricted=bool(company and company[2]), levels=dict(levels[issue.issue_id]),
            names=tuple(sorted({record.name, *(n for u in group for n in names[u]), *(companies[u][0] for u in group if u in companies)} - {""})),
            identifiers=tuple(sorted(i for u in group for i in identifiers[u])),
            facts={y: facts.get((company_uuid, choice["field_id"], choice.get("basis", ""), y)) for y in (choice["year_from"], choice["year_to"])}
            if choice and company_uuid else {},
            blocklist=blocklist,
        )  # fmt: skip
    return out


def record_sha256(inp: Inputs, anonymous: bool) -> str:
    """The parts compiled from the record alone: what `record_changed` compares."""
    return sha256_of(build(inp, document.new_doc(), anonymous).content)


class CaseStudies:
    def __init__(self, dsn: str, engagements: PostgresEngagementStore | None = None) -> None:
        self.dsn = dsn
        self.repo = JsonDocumentRepo(dsn, NAMESPACE)
        self.version_repo = JsonDocumentRepo(dsn, VERSIONS)
        self.engagements = engagements or PostgresEngagementStore(dsn)

    # -- reading --

    def _target(self, company_id: str, issue_id: str) -> Target:
        record = self.engagements.get(company_id)
        issue = next((i for i in record.issues if i.issue_id == issue_id), None) if record else None
        if record is None or issue is None:
            raise LookupError(f"{company_id}/{issue_id}")
        return record, issue

    def _stored(self, issue_id: str) -> dict:
        return {**document.new_doc(), **(self.repo.get(issue_id) or {})}

    def _inputs(self, target: Target, doc: dict) -> Inputs:
        return load_inputs(self.dsn, [target], {target[1].issue_id: doc["figure"]})[target[1].issue_id]

    @staticmethod
    def state(inp: Inputs, doc: dict) -> dict:
        out = {
            "company_id": inp.record.company_id, "issue_id": inp.issue.issue_id, "version": doc["version"],
            "linked": inp.linked, "authors": document.authors(doc), "overridden": sorted(doc["texts"]),
            "naming": doc["naming"], "outdated": document.outdated(doc, record_texts(inp), versions.newest_day(build(inp, doc, False).content)),
        }  # fmt: skip
        for anonymous in (False, True):
            slot, version = document.slot_of(anonymous), build(inp, doc, anonymous)
            frozen = doc["released"][slot]
            out[slot] = {
                "content": version.content, "content_sha256": version.sha256, "problems": version.problems,
                "released": frozen and {
                    "content": frozen["content"], "content_sha256": frozen["content_sha256"], "by": frozen["by"], "at": frozen["at"],
                    "record_changed": frozen["record_sha256"] != record_sha256(inp, anonymous),
                },
            }  # fmt: skip
        return out

    def sources(self, issue_ids: list[str]) -> dict[str, tuple[dict, Inputs]]:
        """Stored document and compiled inputs of each issue, in one batch; raises LookupError for an unknown one."""
        found = self.sources_known(issue_ids)
        if missing := [i for i in issue_ids if i not in found]:
            raise LookupError(missing[0])
        return found

    def sources_known(self, issue_ids: list[str]) -> dict[str, tuple[dict, Inputs]]:
        """As `sources`, without the unknown ones."""
        found = {i.issue_id: (r, i) for r in self.engagements.list_all() for i in r.issues if i.issue_id in set(issue_ids)}
        docs = {i: self._stored(i) for i in found}
        inputs = load_inputs(self.dsn, list(found.values()), {i: docs[i]["figure"] for i in found})
        return {i: (docs[i], inputs[i]) for i in found}

    def not_to_be_named(self) -> list[Inputs]:
        """One engagement of every company of which no case study may give the name."""
        named = {key for key, doc in self.repo.list_items() if doc.get("naming") == "named"}
        records = {r.company_id: (r, r.issues) for r in self.engagements.list_all() if r.issues}
        allowed = {company_id for company_id, (_, issues) in records.items() if any(i.issue_id in named for i in issues)}
        found = load_inputs(self.dsn, [(r, issues[0]) for r, issues in records.values()], {})
        allowed_keys = {i.company_key for i in found.values() if i.record.company_id in allowed}
        return [i for i in found.values() if i.company_key not in allowed_keys]

    def get(self, company_id: str, issue_id: str) -> dict:
        target = self._target(company_id, issue_id)
        doc = self._stored(issue_id)
        inp = self._inputs(target, doc)
        self._keep_version(target, versions.both_slots(inp, doc))
        return self.state(inp, doc)

    def _find(self, issue_id: str) -> Target:
        with transaction(self.dsn) as s:
            company_id = s.scalar(select(StwEngagementModel.company_id).where(StwEngagementModel.engagement_id == issue_id))
        if company_id is None:
            raise LookupError(issue_id)
        return self._target(company_id, issue_id)

    # -- versions --

    def keep_version(self, issue_id: str, cause: str | None = None) -> list[dict]:
        """Every version, the oldest first, after storing one if the content changed since the newest. Call it when the
        change is committed. Without a `cause` it is the title of the newest event."""
        target = self._find(issue_id)
        doc = self._stored(issue_id)
        return self._keep_version(target, versions.both_slots(self._inputs(target, doc), doc), cause)

    def after_change(self, issue_id: str, cause: str) -> None:
        """Keeps the version of a change that is committed. A failure is only logged: the change stands, and the next read
        stores the version."""
        try:
            self.keep_version(issue_id, cause)
        except Exception:  # noqa: BLE001 - an error here would make a person store the change twice
            logger.exception("No case study version stored for %s", issue_id)

    def _keep_version(self, target: Target, content: dict, cause: str | None = None) -> list[dict]:
        record, issue = target
        stored = (self.version_repo.get(issue.issue_id) or versions.NONE)["versions"]
        if versions.is_newest(stored, content):
            return stored

        def step(current: dict | None) -> dict:
            """Reads the record again: another version may have been stored while this one waited."""
            doc = self._stored(issue.issue_id)
            now = versions.both_slots(self._inputs(self._target(record.company_id, issue.issue_id), doc), doc)
            return versions.add(current or versions.NONE, now, at=now_iso(), cause=cause or newest_event(self.dsn, issue.issue_id))

        return self.version_repo.update(issue.issue_id, step)["versions"]

    def list(self) -> list[dict]:
        targets = [(r, i) for r in self.engagements.list_all() for i in r.issues]
        docs = {key: {**document.new_doc(), **payload} for key, payload in self.repo.list_items()}
        choices = {i.issue_id: docs.get(i.issue_id, {}).get("figure") for _, i in targets}
        inputs = load_inputs(self.dsn, targets, choices)
        newest = newest_versions(self.dsn)
        rows = []
        for record, issue in targets:
            doc = docs.get(issue.issue_id) or document.new_doc()
            named = build(inputs[issue.issue_id], doc, False)
            number, updated = versions.shown(newest.get(issue.issue_id), versions.both_slots(inputs[issue.issue_id], doc))
            rows.append({
                "company_id": record.company_id, "issue_id": issue.issue_id, "company": record.name,
                "theme": named.content["header"]["theme"], "period": named.content["header"]["period"],
                "problems": len(named.problems), "naming": doc["naming"], "version": number, "updated": updated,
                "released": {slot: doc["released"][slot] is not None for slot in document.SLOTS},
            })  # fmt: skip
        return rows

    # -- changing --

    def edit(
        self, company_id: str, issue_id: str, user: str, *, version: int, texts: dict, figure: dict | None, figure_sent: bool
    ) -> dict:
        inp = self._inputs(self._target(company_id, issue_id), document.new_doc())
        if figure and not inp.linked:
            raise ValueError("Not linked to the register: no figure can be chosen")
        self.repo.update(
            issue_id,
            lambda cur: document.edit(
                {**document.new_doc(), **(cur or {})}, user, version=version, texts=texts, figure=figure, figure_sent=figure_sent,
                record_texts=record_texts(inp), at=now_iso(),
            ),
        )  # fmt: skip
        self.keep_version(issue_id, TEXT_CHANGED)
        return self.get(company_id, issue_id)

    def release(
        self, company_id: str, issue_id: str, user_id: str, role: str, *, anonymous: bool, sha256: str, identity_checked: bool,
        approves_own: bool = False,
    ) -> dict:
        """Raises StaleContent, ApprovalRefused, HasProblems or IdentityUnchecked (see `document.release`)."""
        target = self._target(company_id, issue_id)
        seen = self._stored(issue_id)
        inp = self._inputs(target, seen)
        at = now_iso()

        def step(cur: dict | None) -> dict:
            doc = {**document.new_doc(), **(cur or {})}
            if doc["figure"] != seen["figure"]:  # the facts were loaded for another choice: the content moved on
                raise document.StaleContent
            return document.release(
                doc, build(inp, doc, anonymous), record_sha256(inp, anonymous), anonymous=anonymous, sha256=sha256,
                user_id=user_id, role=role, at=at, identity_checked=identity_checked, approves_own=approves_own,
            )  # fmt: skip

        self.repo.update(issue_id, step)
        return self.get(company_id, issue_id)

    def set_naming(self, issue_id: str, naming: str) -> None:
        self._find(issue_id)
        self.repo.update(issue_id, lambda cur: document.set_naming({**document.new_doc(), **(cur or {})}, naming))

    def withdraw(self, company_id: str, issue_id: str, *, anonymous: bool) -> dict:
        self._target(company_id, issue_id)
        self.repo.update(issue_id, lambda cur: document.withdraw({**document.new_doc(), **(cur or {})}, anonymous=anonymous))
        return self.get(company_id, issue_id)
