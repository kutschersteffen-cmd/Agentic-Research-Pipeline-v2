"""The quarterly review (spec theme-lab-quarterly-review): the analyst compares the new ratings with the last approved list, decides every change, and the list
with these decisions is submitted and approved as ever. This module starts, changes, decides and cancels a review, puts its answers on the list, and keeps
the approved lists."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel

from arp.db.companies import registry_ids
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.rd_lab.governance import GovernanceError, restore_ratified, snapshot_repo_for
from arp.domains.rd_lab.theme_builder import review_changes as changes_of
from arp.domains.rd_lab.theme_builder.applied import AppliedList
from arp.domains.rd_lab.theme_builder.companies import run_settings
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating, CutOff, correct, open_for_run, workspace_of
from arp.domains.rd_lab.theme_builder.review_changes import MEMBERS, Change, ChangeSet, Inputs, Member, Summary, ToRead
from arp.domains.rd_lab.theme_builder.review_store import (
    Answer,
    ApprovedList,
    BaseRef,
    Decision,
    LeaveRule,
    Review,
    ReviewDoc,
    ReviewState,
    ReviewStore,
)
from arp.domains.rd_lab.theme_builder.store import BuilderStore, builder_key
from arp.domains.rd_lab.workspace_store import ThemeWorkspace, ThemeWorkspaceStore
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.storage.taxonomy_store import TaxonomyStore

CHANGED = "This review can no longer be changed."
KEPT = "This list is kept in reviews. Start the next review first."
NOT_FOUND = "Review not found"


class ReviewRow(BaseModel):
    review_id: str
    name: str
    version: int
    state: ReviewState
    cut_off: date | None
    due: date | None
    started_at: str
    approved_at: str | None
    companies: int | None  # members of its list once the list was submitted; null while it is open


class BaseInfo(BaseModel):
    version: int
    approved_at: str
    count: int  # members of the list


class ReviewView(ReviewRow):
    leave_rule: LeaveRule
    started_by: str
    base: BaseInfo
    changes: list[Change]
    summary: Summary
    members: list[Member]


class OpenReview(BaseModel):
    review_id: str
    name: str
    version: int


class FirstList(BaseModel):
    """A list that was approved without a review, as it was: the first delivery of a theme."""

    version: int
    approved_at: str
    count: int
    members: list[Member]


class ReviewInfo(BaseModel):
    """Where the theme stands with its reviews."""

    reviews: Literal["none", "can_start", "open"]  # none: no version has an approved list
    open_review: OpenReview | None
    last_approved: BaseInfo | None


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _count(rows: list[dict] | list[CompanyRating]) -> int:
    return sum((r["rating"] if isinstance(r, dict) else r.rating) in MEMBERS for r in rows)


def base_info(base: ApprovedList) -> BaseInfo:
    return BaseInfo(version=base.version, approved_at=base.approved_at, count=_count(base.ratings))


def row_of(review: Review) -> ReviewRow:
    return ReviewRow(review_id=review.review_id, name=review.name, version=review.version, state=review.state, cut_off=review.cut_off, due=review.due,
                     started_at=review.started_at, approved_at=review.approved_at, companies=review.summary["after"] if review.summary else None)


def open_review_of(doc: ReviewDoc) -> Review | None:
    return next((r for r in doc.reviews if r.state == "open"), None)


@dataclass
class Context:
    """What the changes of a review need from its version."""

    review: Review
    base: ApprovedList
    applied: AppliedList | None
    workspace: ThemeWorkspace
    runs: list[RunManifest]  # of the version, newest first
    default_passages: int


# What a run did before these settings existed: a list approved then does not name them.
_LATER_SETTINGS = {"find_in": [], "near_words": False, "models": "normal", "whole_report": False}


class Layer:
    """An open review on the list of its version: its cut-off, and its answers put on top of the draft."""

    def __init__(self, ctx: Context) -> None:
        self.ctx, self.review = ctx, ctx.review
        self.cut_off = CutOff(ctx.review.cut_off, ctx.review.started_at) if ctx.review.cut_off else None
        self.base_rows = [CompanyRating.model_validate(r) for r in ctx.base.ratings]
        self.cs: ChangeSet | None = None
        self.rows: list[CompanyRating] = []
        self._registry: dict[str, object] = {}

    def canon(self, company_id: str) -> object:
        return self._registry.get(company_id, company_id)

    def _inputs(self, draft: list[CompanyRating]) -> Inputs:
        review, applied, base = self.review, self.ctx.applied, self.ctx.base
        base_companies = None if base.companies is None else {c["company_id"]: c.get("left_out_by") for c in base.companies}
        in_index = {c.company_id for c in applied.companies} if applied else None if base_companies is None else set(base_companies)
        left_out = applied.left_out() if applied else {}
        corrected_at = {e["company_id"]: e["at"] for e in self.ctx.workspace.override_log if not e.get("undone")}
        ids = {*(r.company_id for r in draft), *(r.company_id for r in self.base_rows), *(base_companies or ()), *(in_index or ()), *left_out,
               *review.decisions, *review.base_kept}
        with transaction() as session:
            self._registry = dict(registry_ids(session, ids))
        return Inputs(
            base=base, base_rows=self.base_rows, base_companies=base_companies, base_kept=review.base_kept, version=review.version, leave_rule=review.leave_rule,
            decisions=review.decisions, draft=draft, left_out=left_out, in_index=in_index, corrected_at=corrected_at, canon=self.canon,
            settings_differ=self._settings_differ(applied))

    def _settings_differ(self, applied: AppliedList | None) -> bool:
        """The base has settings, the version has a run since, and its settings or the applied links differ from them."""
        base, runs = self.ctx.base, self.ctx.runs
        if base.settings is None or not runs or runs[0].created_at <= base.approved_at:
            return False
        used, approved = run_settings(runs[0], self.ctx.default_passages).model_dump(mode="json"), base.settings.get("run")
        return used != (approved and {**_LATER_SETTINGS, **approved}) or (applied.scope.links if applied else None) != base.settings.get("links")

    def overlay(self, draft: list[CompanyRating]) -> list[CompanyRating]:
        """The draft with the answers: a company that is not in the index is left out, a `keep` brings the row of the base back."""
        self.cs = cs = changes_of.compute(self._inputs(draft))
        drafts = changes_of.newest_by_company(draft, self.canon)
        base = changes_of.newest_by_company(self.base_rows, self.canon)
        rows = {key: row for key, row in drafts.items() if cs.index is None or key in cs.index}
        for key, change in cs.by_key.items():
            if change.answer != "keep":
                continue
            own, was = drafts.get(key), base.get(key)
            if change.change == "joins":
                rows[key] = own.model_copy(update={"rating": "None", "verdict": "exclude", "kept": True})
            else:
                rows[key] = was.model_copy(update={"kept": True, "company_id": own.company_id if own else was.company_id})
        self.rows = sorted(rows.values(), key=lambda r: (-{"Unclear": 4, "High": 3, "Medium": 2, "Low": 1, "None": 0}[r.rating], r.name.casefold()))
        return self.rows

    def undecided(self) -> int:
        return sum(c.answer is None for c in self.cs.changes) if self.cs else 0

    def view(self, to_read: ToRead | None) -> tuple[list[Change], Summary, list[Member]]:
        cs = self.cs
        return cs.changes, changes_of.summarize(cs, self.rows, self.base_rows, to_read), changes_of.members_of(cs, self.rows, self.base_rows, self.canon)


class Reviews:
    """The reviews and approved lists of the themes, over the stores the Theme Builder has."""

    def __init__(self, dsn: str, taxonomies: TaxonomyStore, workspaces: ThemeWorkspaceStore, builder: BuilderStore, runs: RunStore) -> None:
        self.store, self.taxonomies, self.workspaces, self.builder, self.runs = ReviewStore(dsn), taxonomies, workspaces, builder, runs
        self.snapshots = snapshot_repo_for(dsn)

    # --- the approved lists ---------------------------------------------------------------------------------------

    def approved(self, taxonomy_id: str) -> list[ApprovedList]:
        """Every approved list of the theme, oldest first. One from before this change comes from its workspace or its newest snapshot."""
        kept = self.store.get(taxonomy_id).approved
        lists = list(kept)
        for taxonomy in self.taxonomies.list_versions(taxonomy_id):
            key = builder_key(taxonomy_id, taxonomy.version)
            workspace = self.workspaces.get(key)
            old = self._old_list(key, workspace, taxonomy.version)
            if old and not any(a.version == taxonomy.version and a.approved_at[:19] >= old.approved_at[:19] for a in kept):
                lists.append(old)
        return sorted(lists, key=lambda a: a.approved_at)

    def _old_list(self, key: str, workspace: ThemeWorkspace, version: int) -> ApprovedList | None:
        source = workspace.model_dump(mode="json") if workspace.lifecycle_state == "ratified" else next(
            (s for n in range(workspace.taxonomy_version, 0, -1) if (s := self.snapshots.get(f"{key}:v{n}")) and s.get("submitted_ratings") is not None), None)
        if not source or source.get("submitted_ratings") is None or not source.get("ratified_at"):
            return None
        return ApprovedList(version=version, approved_at=source["ratified_at"], approved_by=source.get("ratified_by") or "", submitted_by=source.get("submitted_by") or "",
                            ratings=source["submitted_ratings"], values_copy=source.get("values_copy"))

    def base_of(self, taxonomy: Taxonomy, review: Review) -> ApprovedList:
        """The approved list the review compares with."""
        return next(a for a in self.store.get(taxonomy.taxonomy_id).approved if review.base.names(a))

    def first_lists(self, taxonomy_id: str) -> list[FirstList]:
        """The approved lists that no review made, newest first, with their members. A version that was approved twice has its newer list."""
        newest = {a.version: a for a in self.approved(taxonomy_id) if a.review_id is None}  # oldest first: a later one replaces an earlier one
        found = []
        for a in sorted(newest.values(), key=lambda a: a.approved_at, reverse=True):
            rows = (CompanyRating.model_validate(r) for r in a.ratings)
            members = sorted((Member(company_id=r.company_id, name=r.name, status="stays", rating=r.rating, reason=r.rationale) for r in rows if r.rating in MEMBERS),
                             key=lambda m: (m.name.casefold(), m.company_id))
            found.append(FirstList(version=a.version, approved_at=a.approved_at, count=len(members), members=members))
        return found

    def base(self, taxonomy_id: str) -> ApprovedList | None:
        return max(self.approved(taxonomy_id), key=lambda a: a.approved_at, default=None)

    def info(self, taxonomy_id: str) -> ReviewInfo:
        doc, base = self.store.get(taxonomy_id), self.base(taxonomy_id)
        if (opened := open_review_of(doc)) is not None:
            return ReviewInfo(reviews="open", open_review=OpenReview(review_id=opened.review_id, name=opened.name, version=opened.version),
                              last_approved=base_info(base) if base else None)
        return ReviewInfo(reviews="can_start" if base else "none", open_review=None, last_approved=base_info(base) if base else None)

    def record_approval(self, taxonomy: Taxonomy, applied: AppliedList | None, runs: list[RunManifest], default_passages: int) -> None:
        """`ratings-approve` kept the list: it becomes an approved list, and the open review of the version is approved."""
        workspace = workspace_of(self.workspaces, taxonomy)
        entry = ApprovedList(
            version=taxonomy.version, approved_at=(workspace.ratified_at or datetime.now(UTC)).isoformat(), approved_by=workspace.ratified_by or "",
            submitted_by=workspace.submitted_by or "", ratings=workspace.submitted_ratings or [], values_copy=workspace.values_copy,
            companies=[{"company_id": c.company_id, "left_out_by": c.left_out_by} for c in applied.companies] if applied else None,
            settings={"run": run_settings(runs[0], default_passages).model_dump(mode="json") if runs else None, "links": applied.scope.links if applied else None})

        def edit(doc: ReviewDoc) -> None:
            if (opened := open_review_of(doc)) is not None and opened.version == taxonomy.version:
                opened.state, opened.approved_at, entry.review_id = "approved", entry.approved_at, opened.review_id
            doc.approved.append(entry)

        self.store.change(taxonomy.taxonomy_id, edit)

    # --- guards ---------------------------------------------------------------------------------------------------

    def guard(self, taxonomy: Taxonomy) -> None:
        """A run, "Apply filters" and "Submit ratings" change the list only within a review, once the theme has an approved one."""
        doc = self.store.get(taxonomy.taxonomy_id)
        if (opened := open_review_of(doc)) is not None:
            if opened.version != taxonomy.version:
                raise GovernanceError(f'The review "{opened.name}" works on version {opened.version}.', 409)
        elif any(r.state == "approved" for r in doc.reviews):
            raise GovernanceError(KEPT, 409)

    # --- reading --------------------------------------------------------------------------------------------------

    def rows(self, taxonomy_id: str) -> list[ReviewRow]:
        return [row_of(r) for r in sorted(self.store.get(taxonomy_id).reviews, key=lambda r: r.started_at, reverse=True)]

    def get(self, taxonomy: Taxonomy, review_id: str) -> Review:
        """A review is reached only through its own version."""
        review = next((r for r in self.store.get(taxonomy.taxonomy_id).reviews if r.review_id == review_id and r.version == taxonomy.version), None)
        if review is None:
            raise GovernanceError(NOT_FOUND, 404)
        return review

    def open_of(self, taxonomy: Taxonomy) -> Review | None:
        return next((r for r in self.store.get(taxonomy.taxonomy_id).reviews if r.state == "open" and r.version == taxonomy.version), None)

    def view(self, taxonomy: Taxonomy, review: Review, live: tuple[list[Change], Summary, list[Member]] | None) -> ReviewView:
        """The review with its changes: the frozen ones from the submit on, else the ones of `live`."""
        if review.changes is not None:
            changes = [Change.model_validate(c) for c in review.changes]
            summary, members = Summary.model_validate(review.summary), [Member.model_validate(m) for m in review.members or []]
        else:
            changes, summary, members = live
        return ReviewView(**row_of(review).model_dump(), leave_rule=review.leave_rule, started_by=review.started_by, base=base_info(self.base_of(taxonomy, review)),
                          changes=changes, summary=summary, members=members)

    # --- changing -------------------------------------------------------------------------------------------------

    def ensure_changeable(self, review: Review, taxonomy: Taxonomy) -> None:
        if review.state != "open" or workspace_of(self.workspaces, taxonomy).lifecycle_state == "in_review":
            raise GovernanceError(CHANGED, 409)

    def start(
        self, taxonomy: Taxonomy, user: str, *, name: str, cut_off: date | None, due: date | None, leave_rule: LeaveRule,
    ) -> Review:
        doc = self.store.get(taxonomy.taxonomy_id)
        base = self.base(taxonomy.taxonomy_id)
        if base is None:
            raise GovernanceError("There is no approved list to compare with.", 409)
        if (opened := open_review_of(doc)) is not None:
            raise GovernanceError(f'The review "{opened.name}" is still open.', 409)
        if taxonomy.status != TaxonomyStatus.RATIFIED:
            raise GovernanceError("The theme is not approved yet.", 409)
        if any(r.name == name and r.state != "cancelled" for r in doc.reviews):
            raise GovernanceError(f'A review named "{name}" exists.', 409)
        mine = [m for m in self.runs.list_runs("theme") if m.params.get("taxonomy_id") == taxonomy.taxonomy_id]
        if any(m.status in (JobStatus.PENDING, JobStatus.RUNNING) for m in mine):
            raise GovernanceError("A run of this theme is going already. Wait until it is done, or stop it.", 409)
        for version in self.taxonomies.list_versions(taxonomy.taxonomy_id):
            if workspace_of(self.workspaces, version).lifecycle_state == "in_review":
                raise GovernanceError(f"The ratings of version {version.version} wait for approval. Finish that first.", 409)
        review = Review(
            review_id=f"rev_{uuid4().hex[:10]}", name=name, version=taxonomy.version, cut_off=cut_off.isoformat() if cut_off else None,
            due=due.isoformat() if due else None, leave_rule=leave_rule, base=BaseRef.of(base), base_kept=self._kept_leaves(doc, base), started_by=user, started_at=_now(),
            sent_at_before=self.builder.get(taxonomy.taxonomy_id, taxonomy.version).sent_at)
        open_for_run(self.workspaces, self.builder, taxonomy, user)

        def add(stored: ReviewDoc) -> None:
            if (other := open_review_of(stored)) is not None:  # two starts at the same moment: checked again under the lock of the document
                raise GovernanceError(f'The review "{other.name}" is still open.', 409)
            if not any(review.base.names(a) for a in stored.approved):  # a list from before the reviews is kept in the document from now on
                stored.approved.append(base)
            stored.reviews.append(review)

        self.store.change(taxonomy.taxonomy_id, add)
        return review

    @staticmethod
    def _kept_leaves(doc: ReviewDoc, base: ApprovedList) -> list[str]:
        """The members of the base that its review kept although they left."""
        made = next((r for r in doc.reviews if r.review_id == base.review_id and r.changes), None)
        return [c["company_id"] for c in made.changes if c["change"] == "leaves" and c.get("answer") == "keep"] if made else []

    def update(self, taxonomy: Taxonomy, review_id: str, fields: dict) -> Review:
        self.ensure_changeable(self.get(taxonomy, review_id), taxonomy)
        return self._edit(taxonomy, review_id, lambda r: [setattr(r, k, v.isoformat() if isinstance(v, date) else v) for k, v in fields.items()])

    def _edit(self, taxonomy: Taxonomy, review_id: str, change) -> Review:
        """`change` is applied under the lock of the document; a change to a review that was ended meanwhile answers 409."""
        def edit(doc: ReviewDoc) -> None:
            review = next(r for r in doc.reviews if r.review_id == review_id and r.version == taxonomy.version)
            if review.state != "open":
                raise GovernanceError(CHANGED, 409)
            change(review)

        return next(r for r in self.store.change(taxonomy.taxonomy_id, edit).reviews if r.review_id == review_id)

    def decide(self, taxonomy: Taxonomy, review_id: str, answers: dict[str, Answer | None], layer: Layer, user: str) -> Review:
        """`layer` has the changes of the review as they stand now."""
        review = self.get(taxonomy, review_id)
        self.ensure_changeable(review, taxonomy)
        by_key = layer.cs.by_key
        decided = {}
        for company_id, answer in answers.items():
            change = by_key.get(layer.canon(company_id))
            if change is None or change.automatic:
                raise GovernanceError("This company has no change to decide in this review.", 422)
            decided[layer.canon(company_id)] = (change, answer)

        def apply(r: Review) -> None:
            for key, (change, answer) in decided.items():
                for old in [c for c in r.decisions if layer.canon(c) == key]:
                    del r.decisions[old]
                if answer:
                    r.decisions[change.company_id] = Decision(answer=answer, change=change.change, before=change.before, after=change.after, by=user, at=_now())

        return self._edit(taxonomy, review_id, apply)

    def correct_kept(self, taxonomy: Taxonomy, row: CompanyRating, tier: str, reason: str, non_public: bool, layer: Layer, draft: list[CompanyRating], user: str) -> None:
        """A correction of a row the review keeps: to the level of the draft it takes the keep back as an answer `accept`; to any other level the answer is
        taken back and the correction is written on the draft."""
        review = self.open_of(taxonomy)
        if review is None or workspace_of(self.workspaces, taxonomy).lifecycle_state == "in_review":
            raise GovernanceError("The ratings wait for approval. Take them back before you change one.", 409)
        key = layer.canon(row.company_id)
        change, own = layer.cs.by_key[key], changes_of.newest_by_company(draft, layer.canon).get(key)
        if own is None and tier != "None":
            raise GovernanceError("This company has no result in this review to correct.", 409)

        def apply(r: Review) -> None:
            for old in [c for c in r.decisions if layer.canon(c) == key]:
                del r.decisions[old]
            if tier == (own.rating if own else "None"):
                r.decisions[change.company_id] = Decision(answer="accept", change=change.change, before=change.before, after=change.after, by=user, at=_now())

        if own is not None and tier != own.rating:
            correct(self.workspaces, taxonomy, own, tier, reason, non_public, user)  # a refusal leaves the answer as it was
        self._edit(taxonomy, review.review_id, apply)

    def freeze(self, taxonomy: Taxonomy, frozen: tuple[list[Change], Summary, list[Member]] | None) -> None:
        """The submit fixes the changes, the summary and the members of the open review; taking the ratings back or sending them back frees them."""
        review = self.open_of(taxonomy)
        if review is None:
            return

        def apply(r: Review) -> None:
            if frozen is None:
                r.changes = r.summary = r.members = None
                return
            changes, summary, members = frozen
            r.changes, r.members = [c.model_dump(mode="json") for c in changes], [m.model_dump(mode="json") for m in members]
            r.summary = summary.model_copy(update={"to_read": None}).model_dump(mode="json")

        self._edit(taxonomy, review.review_id, apply)

    def cancel(self, taxonomy: Taxonomy, review_id: str, user: str, frozen: tuple[list[Change], Summary, list[Member]]) -> Review:
        """The review is over. If its base is of this version, that list is the approved one again; else this version stays a draft."""
        review = self.get(taxonomy, review_id)
        self.ensure_changeable(review, taxonomy)
        changes, summary, members = frozen

        def apply(r: Review) -> None:
            r.state, r.changes, r.members = "cancelled", [c.model_dump(mode="json") for c in changes], [m.model_dump(mode="json") for m in members]
            r.summary = summary.model_copy(update={"to_read": None}).model_dump(mode="json")

        ended = self._edit(taxonomy, review_id, apply)  # first: a review that was approved meanwhile is refused here, before its list is replaced
        base, workspace = self.base_of(taxonomy, review), workspace_of(self.workspaces, taxonomy)
        if base.version == taxonomy.version:
            restore_ratified(self.workspaces, workspace, ratings=base.ratings, submitted_by=base.submitted_by, ratified_by=base.approved_by,
                             ratified_at=datetime.fromisoformat(base.approved_at), actor=user, values_copy=base.values_copy)
            self.builder.change(taxonomy.taxonomy_id, taxonomy.version, lambda r: setattr(r, "sent_at", review.sent_at_before))
        return ended

    # --- the stages -----------------------------------------------------------------------------------------------

    def reviewed(self, taxonomy: Taxonomy) -> bool:
        """The version has a review that is open or approved: its list holds only companies that are in the index."""
        return any(r.version == taxonomy.version and r.state in ("open", "approved") for r in self.store.get(taxonomy.taxonomy_id).reviews)

    def layer(self, taxonomy: Taxonomy, applied: AppliedList | None, runs: list[RunManifest], default_passages: int) -> Layer | None:
        """The open review of the version on its list; none without one."""
        review = self.open_of(taxonomy)
        if review is None:
            return None
        return Layer(Context(review=review, base=self.base_of(taxonomy, review), applied=applied, workspace=workspace_of(self.workspaces, taxonomy), runs=runs, default_passages=default_passages))

