"""Step 5, Results: one rating per company from the theme's runs, corrections, and the second person's approval.

A run rates every company x activity pair. A company's rating is its best activity; the newest run that read the company
counts, so a run over the companies that are new or failed adds to the list instead of replacing it. Corrections and the
approval live in the version's `ThemeWorkspace` (same four-eyes rules and audit log as before). A submit stores the list as it
is; from then on that stored list counts, so what the second person approves cannot change any more.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from typing import Literal, Protocol, get_args

from pydantic import BaseModel

from arp.core.auth import is_author, needs_second_person
from arp.db.runs import RunStore
from arp.domains.rd_lab.governance import (
    ExportRow,
    ForkDraftRequest,
    GovernanceError,
    OverrideRequest,
    RatifyWorkspaceRequest,
    RedactedExportRequest,
    RedactedExportResult,
    SubmitReviewRequest,
    build_redacted_export,
    fork_draft,
    ratify_workspace,
    record_override,
    return_to_draft,
    submit_for_review,
)
from arp.domains.rd_lab.theme_builder.approval import CHANGED
from arp.domains.rd_lab.theme_builder.reading import level, shares, stored_reading, view
from arp.domains.rd_lab.theme_builder.store import BuilderRecord, BuilderStore, builder_key
from arp.domains.rd_lab.workspace_store import ThemeWorkspace, ThemeWorkspaceStore
from arp.grounding import cited_document
from arp.job_runtime.review_queue import ESTIMATE_OF_TIER, decided_results, latest_decisions
from arp.research.company_links import LINK_NAMES, LINK_TYPES, ProvenLink, StoredLinks
from arp.research.company_reading import Level, StoredReading
from arp.schemas.common import CompanyRef, JobStatus, RunManifest
from arp.schemas.taxonomy import Taxonomy

Tier = Literal["Unclear", "High", "Medium", "Low", "None"]  # Unclear: the readings of the revenue share do not agree on one level
Decision = Literal["open", "belongs", "left_out"]
Verdict = Literal["include", "exclude", "uncertain"]
NotRead = Literal["no_search_word", "no_matching_chunks", "not_found", "no_similar_meaning", "screened_out", "known_only"]
RatingsState = Literal["draft", "in_review", "sent_back", "approved"]
_TIER = {estimate: tier for tier, estimate in ESTIMATE_OF_TIER.items()}
UNFINISHED = {JobStatus.PENDING, JobStatus.RUNNING, JobStatus.CANCELLED, JobStatus.FAILED}
_RANK = {"Unclear": 4, "High": 3, "Medium": 2, "Low": 1, "None": 0}
_DECIDED = {"belongs": "include", "left_out": "exclude"}  # a person's decision counts, not the model's verdict


class RatingSource(BaseModel):
    quote: str
    title: str
    page: int | None = None
    url: str | None = None


class RatingLink(BaseModel):
    """A link of the company to the theme that its quote proves."""

    type: str  # one of `LINK_TYPES`
    activity: str
    source: RatingSource


class Correction(BaseModel):
    before: Tier
    reason: str
    by: str
    non_public: bool


class RatingReport(BaseModel):
    """The newest document the matching used (spec theme-lab-quarterly-review)."""

    doc_id: str
    title: str
    published_at: str | None = None


class CompanyRating(BaseModel):
    company_id: str
    name: str
    run_id: str
    rated_at: str
    activity_id: str
    activity: str
    rating: Tier
    verdict: Verdict | None = None  # none in a list that was submitted before verdicts were kept
    confidence: float
    rationale: str
    source: RatingSource | None = None
    not_read: NotRead | None = None  # why no model read the company's report; its rating None then rests on the word search alone
    decision: Decision | None = None  # only a company with an unclear assignment has one
    correction: Correction | None = None
    share_low: float | None = None  # the share of revenue from the company's reading; none without one
    share_high: float | None = None
    risks: int | None = None  # how many risks and opportunities the reading shows
    opportunities: int | None = None
    links: list[RatingLink] | None = None  # the proven links, in the order of `LINK_TYPES`, then of the activities; none for a run that did not name them
    left_out_by_link: bool = False  # the company counted by its verdict, but none of the links that count is proven (spec theme-lab-link-types)
    found_by: list[str] | None = None  # the ways that found the company (spec theme-lab-wide-search); none for a run that had no ways
    report: RatingReport | None = None  # the newest document the matching used; none for a run from before it was kept
    decided_by: str | None = None  # who decided an unclear company, when, and the note they gave; none without a decision (spec theme-lab-three-pages)
    decided_at: str | None = None
    note: str | None = None
    proposed: Tier | None = None  # the level ARP found, kept for a company a person decided, since a company a person left out has the level None (spec theme-lab-three-pages)
    kept: bool = False  # a review keeps the row of the last approved list, or a company out of it (spec theme-lab-quarterly-review)


def runs_of(manifests: Iterable[RunManifest], taxonomy_id: str, version: int) -> list[RunManifest]:
    """The runs of one version, newest first (the order of `RunStore.list_runs`). A run from before versions were stored counts for version 1."""
    return [m for m in manifests if m.params.get("taxonomy_id") == taxonomy_id and (m.params.get("taxonomy_version") or 1) == version]


def _tier(match: dict) -> str:
    return "None" if match["verdict"] == "exclude" else _TIER.get(match["exposure_estimate"], "None")


def _source(match: dict) -> RatingSource | None:
    cited = next((c for c in match.get("citations") or [] if (c.get("quote") or "").strip()), None)
    if cited is None:
        return None
    title, url = cited_document(cited)
    return RatingSource(quote=cited["quote"], title=title, page=cited.get("page"), url=url)


def _decision(matches: list[dict]) -> Decision | None:
    """An unclear assignment stays open until a person decided every flagged pair of the company."""
    flagged = [m for m in matches if m.get("flagged_for_review")]
    if not flagged:
        return None
    decided = [m.get("review_decision") for m in flagged]
    if any(d in (None, "escalate") for d in decided):
        return "open"
    return "left_out" if all(d == "reject" for d in decided) else "belongs"


def _decided_by(matches: list[dict], decision: Decision | None) -> dict:
    """Who made the company's decision, when, and the note after "Text: " of the comment; the newest decision of its flagged pairs counts."""
    if decision not in ("belongs", "left_out"):
        return {}
    newest = max((m for m in matches if m.get("flagged_for_review") and m.get("decided_by") and m.get("decided_at")), key=lambda m: m["decided_at"], default=None)
    if newest is None:
        return {}
    return {"decided_by": newest["decided_by"], "decided_at": newest["decided_at"], "note": (newest.get("decision_comment") or "").partition(": ")[2]}


def _in_matches(matches: list[dict], decision: Decision | None) -> list[dict]:
    """The matches that put the company in the theme: the ones that include it, and the unclear ones a person has to decide. A reviewer's rejection takes a match out."""
    return [m for m in matches if m.get("review_decision") != "reject" and (m["verdict"] == "include" or (decision in ("open", "belongs") and m.get("flagged_for_review")))]


def _reading_level(matches: list[dict], decision: Decision | None, reading: StoredReading | None) -> Level | None:
    """The level of the company's reading, when it counts: the company is in the theme, no person left it out and no reviewer edited a match."""
    if reading is None or decision == "left_out" or any(m.get("review_decision") == "edit" for m in matches):
        return None
    return level(reading) if _in_matches(matches, decision) else None


def _reading_numbers(reading: StoredReading | None) -> dict:
    if reading is None:
        return {}
    low, high = shares(reading)
    shown = view(reading)
    return {"share_low": low, "share_high": high, "risks": len(shown.risks), "opportunities": len(shown.opportunities)}


def _proven_links(matches: list[dict], stored: StoredLinks | None) -> list[tuple[ProvenLink, str]] | None:
    """The links whose quote was found, each with the name of its activity, in the order of `LINK_TYPES`, then of the activities; none without stored links."""
    if stored is None:
        return None
    names = {m["activity_id"]: m["activity_name"] for m in matches}
    order = list(names)
    found = [link for link in stored.links if link.evidence.found and link.activity_id in names]
    return [(link, names[link.activity_id]) for link in sorted(found, key=lambda x: (LINK_TYPES.index(x.type), order.index(x.activity_id)))]


def _link_source(link: ProvenLink) -> RatingSource:
    document = link.evidence.document
    return RatingSource(quote=link.evidence.quote, title=document.title if document else "", page=link.evidence.page, url=document.url if document else None)


def link_names(types: Iterable[str]) -> str:
    """The names of these types, each once, in the order of `LINK_TYPES`."""
    chosen = set(types)
    return ", ".join(LINK_NAMES[t] for t in LINK_TYPES if t in chosen)


def _counted_by_links(rating: CompanyRating, matches: list[dict], proven: list[tuple[ProvenLink, str]] | None, chosen: list[str] | None) -> CompanyRating:
    """Which links count (spec theme-lab-link-types): a verdict `include` needs a proven chosen link; without it, a proven chosen link makes the company
    `Unclear` until a person chooses its level. Not for a company a person decided, one without stored links, or one that reported revenue put in."""
    if chosen is None or proven is None or rating.decision is not None or any(
            m["verdict"] == "include" and m.get("evidence_status") != "selected" for m in matches):
        return rating
    counting = [(link, activity) for link, activity in proven if link.type in chosen]
    if any(m["verdict"] == "include" for m in matches):
        if counting:
            return rating
        return rating.model_copy(update={
            "rating": "None", "verdict": "exclude", "left_out_by_link": True, "rationale": rating.rationale + ("" if proven else " No type of link was proven.")})
    if not counting:
        return rating
    first, activity = counting[0]
    return rating.model_copy(update={
        "rating": "Unclear", "verdict": "include", "activity_id": first.activity_id, "activity": activity, "source": _link_source(first),
        "rationale": f"It counts because of its type of link: {link_names(link.type for link, _ in counting)}."})


def _rating(
    run: RunManifest, matches: list[dict], reading: dict | None = None, company_links: dict | None = None, chosen: list[str] | None = None,
    found_by: list[str] | None = None, report: dict | None = None,
) -> CompanyRating:
    """The best activity's rating, or the level of the company's reading. A company a person left out has none, whatever its other activities say.
    `chosen`: the types of link that count; none: as the theme says."""
    decision, stored = _decision(matches), stored_reading(reading)
    read_level = _reading_level(matches, decision, stored)
    best = max(_in_matches(matches, decision) if read_level else matches, key=lambda m: (m.get("evidence_status") == "known_only", _RANK[_tier(m)], m["confidence"]))
    proven = _proven_links(matches, StoredLinks.model_validate(company_links) if company_links is not None else None)
    return _counted_by_links(CompanyRating(
        company_id=best["company_id"], name=best["name"], run_id=run.run_id,
        rated_at=max(best.get("generated_at") or run.created_at, *(m.get("decided_at") or "" for m in matches)), activity_id=best["activity_id"], activity=best["activity_name"],
        rating=read_level or ("None" if decision == "left_out" else _tier(best)), verdict=_DECIDED.get(decision, best["verdict"]), confidence=best["confidence"], rationale=best["adjudicator_rationale"], source=_source(best), decision=decision,
        proposed=_TIER.get(best.get("proposed_estimate", best.get("exposure_estimate")), "None") if decision else None,
        not_read=status if (status := best.get("evidence_status")) in get_args(NotRead) else None, **_reading_numbers(stored), **_decided_by(matches, decision),
        links=None if proven is None else [RatingLink(type=link.type, activity=activity, source=_link_source(link)) for link, activity in proven],
        found_by=found_by, report=None if report is None else RatingReport.model_validate(report)), matches, proven, chosen)


def without_report(matches: list[dict]) -> bool:
    """The run found no document of the company. Its `none` means "not read", so it is no rating."""
    return bool(matches) and all(m.get("evidence_status") == "no_documents" for m in matches)


@dataclass(frozen=True)
class CutOff:
    """A review's cut-off: a rating made by a run that started after `since` from a report published after `day` does not count."""

    day: str
    since: str

    def skips(self, run: RunManifest, report: dict | None) -> bool:
        return bool(report and (report.get("published_at") or "")[:10] > self.day and run.created_at >= self.since)


class ReviewLayer(Protocol):
    """What an open review puts on the list (spec theme-lab-quarterly-review): its cut-off, and its answers on top of the draft."""

    cut_off: CutOff | None

    def overlay(self, draft: list[CompanyRating]) -> list[CompanyRating]: ...

    def undecided(self) -> int: ...


def rated_companies(run_store: RunStore, runs: list[RunManifest], links: list[str] | None = None, cut_off: CutOff | None = None) -> list[CompanyRating]:
    """One rating per company over the version's runs, without corrections, best rating first. A company without a report has none.
    `links`: the types of link that count; none: as the theme says. `cut_off`: the rating of an older run counts where the newest is skipped."""
    newest: dict[str, CompanyRating] = {}
    known: dict[str, CompanyRating] = {}  # a company no report was read for, but ARP knows something of: it never replaces a rating made from a report
    for run in runs:
        for row in decided_results(run_store, run.run_id):
            matches = row.get("company_matches") or []
            if matches and not without_report(matches) and matches[0]["company_id"] not in newest and not (cut_off and cut_off.skips(run, row.get("report"))):
                rating = _rating(run, matches, row.get("company_reading"), row.get("company_links"), links, row.get("found_by"), row.get("report"))
                (known if rating.not_read == "known_only" else newest).setdefault(rating.company_id, rating)
    return sorted({**known, **newest}.values(), key=lambda r: (-_RANK[r.rating], r.name.casefold()))


def corrected(ratings: list[CompanyRating], workspace: ThemeWorkspace) -> list[CompanyRating]:
    """The ratings with each company's latest correction, unless the company was left out, or rated or decided again after it."""
    latest = {entry["company_id"]: entry for entry in workspace.override_log}
    rows = []
    for row in ratings:
        entry = latest.get(row.company_id)
        if entry is None or row.decision == "left_out" or entry["new_tier"] not in _RANK or entry["at"][:19] < row.rated_at[:19] or entry.get("undone"):
            rows.append(row)
            continue
        if entry["new_tier"] == row.rating:  # an undone correction
            rows.append(row)
            continue
        rows.append(row.model_copy(update={"rating": entry["new_tier"], "verdict": "exclude" if entry["new_tier"] == "None" else "include", "left_out_by_link": False, "correction": Correction(
            before=row.rating, reason=entry["rationale"], by=entry["actor"], non_public=entry.get("mnpi", False))}))
    return rows


def draft_ratings(
    run_store: RunStore, runs: list[RunManifest], workspace: ThemeWorkspace, left_out: Collection[str] = (), links: list[str] | None = None,
    cut_off: CutOff | None = None,
) -> list[CompanyRating]:
    """What the runs and the people say now, without the companies in `left_out` and without an open review's answers."""
    rows = corrected(rated_companies(run_store, runs, links, cut_off), workspace) if runs else []
    return [r for r in rows if r.company_id not in left_out]


def ratings_now(
    run_store: RunStore, runs: list[RunManifest], workspace: ThemeWorkspace, left_out: Collection[str] = (), links: list[str] | None = None,
    review: ReviewLayer | None = None,
) -> list[CompanyRating]:
    """The submitted or approved list as it was submitted; before that, what the runs and the people say now, without the companies
    in `left_out`: the ones an applied filter left out (spec theme-lab-run-settings). `links`: the types of link that count, from the applied list.
    An open review's answers go on top of the draft, as the last step."""
    if workspace.submitted_ratings is not None:
        return [CompanyRating.model_validate(row) for row in workspace.submitted_ratings]
    rows = draft_ratings(run_store, runs, workspace, left_out, links, review.cut_off if review else None)
    return review.overlay(rows) if review else rows


def ratings_before_filter(
    run_store: RunStore, runs: list[RunManifest], workspace: ThemeWorkspace, links: list[str] | None = None, cut_off: CutOff | None = None,
) -> list[CompanyRating]:
    """Every company with a rating, also the ones an applied filter left out. A submitted list has only the ones it was submitted with,
    so the others come from the runs and the corrections."""
    if workspace.submitted_ratings is None:
        return draft_ratings(run_store, runs, workspace, links=links, cut_off=cut_off)
    now = ratings_now(run_store, runs, workspace, links=links)
    submitted = {r.company_id for r in now}
    return now + [r for r in corrected(rated_companies(run_store, runs, links, cut_off), workspace) if r.company_id not in submitted]


def workspace_of(workspaces: ThemeWorkspaceStore, taxonomy: Taxonomy) -> ThemeWorkspace:
    return workspaces.get(builder_key(taxonomy.taxonomy_id, taxonomy.version))


def ratings_state(workspace: ThemeWorkspace, record: BuilderRecord) -> RatingsState:
    if workspace.lifecycle_state == "ratified":
        return "approved"
    if workspace.lifecycle_state == "in_review":
        return "in_review"
    return "sent_back" if record.ratings_reason else "draft"


def _rated(rows: list[CompanyRating]) -> int:
    return sum(r.rating != "None" for r in rows)


BY_CORRECTION = "It belongs to the theme (by a correction)"  # the comment of a decision that a correction of an open company made


def ensure_draft(workspace: ThemeWorkspace) -> None:
    """The ratings can change only while they are a draft."""
    if workspace.lifecycle_state == "ratified":
        raise GovernanceError("The ratings are approved. A new run opens them again.", 409)
    if workspace.lifecycle_state == "in_review":
        raise GovernanceError("The ratings wait for approval. Take them back before you change one.", 409)


def set_by_correction(run_store: RunStore, run_id: str, company_id: str) -> bool:
    """The company's decision was made by a correction (so undoing the correction takes the decision back)."""
    return any(
        (d.get("comment") or "").startswith(BY_CORRECTION) and d["decision"] != "escalate"
        for key, d in latest_decisions(run_store, run_id).items() if key.startswith(f"{company_id}:"))


def correct(workspaces: ThemeWorkspaceStore, taxonomy: Taxonomy, row: CompanyRating, tier: Tier, reason: str, non_public: bool, user: str) -> None:
    if tier == "Unclear" and not (row.correction and row.correction.before == "Unclear"):  # only undoing a correction of an unclear exposure
        raise GovernanceError("Unclear is not an exposure you can choose.", 422)
    workspace = workspace_of(workspaces, taxonomy)
    ensure_draft(workspace)
    record_override(workspaces, workspace.taxonomy_id, OverrideRequest(
        expected_version=workspace.version, company_id=row.company_id, activity_id=row.activity_id, old_tier=row.rating,
        new_tier=tier, rationale=reason, mnpi=non_public, undone=row.correction is not None and tier == row.correction.before), actor=user)


def submit_ratings(
    workspaces: ThemeWorkspaceStore, builder: BuilderStore, taxonomy: Taxonomy, run_store: RunStore, runs: list[RunManifest], user: str,
    left_out: Collection[str] = (), links: list[str] | None = None, review: ReviewLayer | None = None, clear_open: Callable[[list[CompanyRating]], int] | None = None,
    values_open: int = 0, keep: Callable[[str], str] | None = None,
) -> None:
    """`clear_open`: how many clear results of these rows nobody approved yet (spec theme-lab-three-pages), the values among them (spec theme-lab-values).
    `values_open`: doubtful values nobody decided. `keep`: stores the copy of the values under the submission this makes, before the list is submitted, and names its key."""
    if runs and runs[0].status in UNFINISHED:
        raise GovernanceError("The run is not finished, so the list is not complete.", 409)
    workspace = workspace_of(workspaces, taxonomy)  # read before the ratings: a correction in between makes this version stale
    rows = ratings_now(run_store, runs, workspace, left_out, links, review)
    still_open = sum(r.decision == "open" for r in rows)
    if still_open:
        raise GovernanceError(f"{still_open} unclear assignments are still to decide.", 409)
    unclear_levels = [r.name for r in rows if r.rating == "Unclear"]
    if unclear_levels:
        raise GovernanceError(f"These companies have an unclear exposure: {', '.join(unclear_levels[:5])}. Correct it first.", 409)
    unrated = [r.name for r in rows if r.decision == "belongs" and r.rating == "None"]
    if unrated:
        raise GovernanceError(f"These companies belong to the theme but have no rating: {', '.join(unrated[:5])}. Correct their rating first.", 409)
    if not _rated(rows):
        raise GovernanceError("Every company is rated None, so there is nothing to submit.", 409)
    if review is not None and (open_changes := review.undecided()):
        raise GovernanceError(
            "1 change of the review is still to decide." if open_changes == 1 else f"{open_changes} changes of the review are still to decide.", 409)
    if values_open:
        raise GovernanceError(f"{values_open} {'value is' if values_open == 1 else 'values are'} still to decide under Review.", 409)
    if clear_open is not None and (unapproved := clear_open(rows)):
        raise GovernanceError(
            "1 clear result is not approved yet. Approve it under Review." if unapproved == 1 else f"{unapproved} clear results are not approved yet. Approve them under Review.", 409)
    values_copy = keep(str(workspace.version + 1)) if keep else None  # the version the submit gives the workspace: `submission_of`
    submit_for_review(workspaces, workspace.taxonomy_id, SubmitReviewRequest(
        expected_version=workspace.version, company_count=_rated(rows)), actor=user, ratings=[r.model_dump(mode="json") for r in rows], values_copy=values_copy)
    builder.change(taxonomy.taxonomy_id, taxonomy.version, lambda r: setattr(r, "ratings_reason", None))


def submission_of(workspace: ThemeWorkspace) -> str | None:
    """Names the submitted list: every change of the workspace, so also taking back and submitting again, gives a new one."""
    return str(workspace.version) if workspace.lifecycle_state == "in_review" else None


def _require_submission(workspace: ThemeWorkspace, submission: str | None) -> None:
    if workspace.lifecycle_state != "in_review":
        raise GovernanceError("The ratings do not wait for approval.", 409)
    if submission_of(workspace) != submission or workspace.submitted_ratings is None:
        raise GovernanceError(CHANGED, 409)


def approve_ratings(workspaces: ThemeWorkspaceStore, snapshots, taxonomy: Taxonomy, user: str, submission: str, approves_own: bool = False) -> None:
    workspace = workspace_of(workspaces, taxonomy)
    if needs_second_person(user, [workspace.submitted_by], approves_own):
        raise GovernanceError("You submitted these ratings. Another person has to approve them.", 403)
    _require_submission(workspace, submission)
    ratify_workspace(workspaces, snapshots, workspace.taxonomy_id, RatifyWorkspaceRequest(
        expected_version=workspace.version, company_count=sum(r["rating"] != "None" for r in workspace.submitted_ratings or [])), approver_id=user, approves_own=approves_own)


def return_ratings(workspaces: ThemeWorkspaceStore, builder: BuilderStore, taxonomy: Taxonomy, user: str, submission: str | None = None, reason: str | None = None) -> None:
    """Back to draft: the submitter takes the ratings back (no `reason`), or the second person sends them back with a reason."""
    workspace = workspace_of(workspaces, taxonomy)
    _require_submission(workspace, submission if reason is not None else submission_of(workspace))
    if reason is None and workspace.submitted_by != user:
        raise GovernanceError("Only the person who submitted the ratings can take them back.", 403)
    if reason is not None and is_author(user, [workspace.submitted_by]):
        raise GovernanceError("You submitted these ratings. Another person has to check them.", 403)
    return_to_draft(workspaces, workspace, actor=user)
    builder.change(taxonomy.taxonomy_id, taxonomy.version, lambda r: setattr(r, "ratings_reason", reason))


def open_for_run(workspaces: ThemeWorkspaceStore, builder: BuilderStore, taxonomy: Taxonomy, user: str) -> None:
    """A new run changes the list: approved ratings become the next draft (the approved list stays as a snapshot)."""
    workspace = workspace_of(workspaces, taxonomy)
    if workspace.lifecycle_state == "in_review":
        raise GovernanceError("The ratings wait for approval. Finish that before you start a new run.", 409)
    if workspace.lifecycle_state == "ratified":
        fork_draft(workspaces, workspace.taxonomy_id, ForkDraftRequest(expected_version=workspace.version), actor=user)
        builder.change(taxonomy.taxonomy_id, taxonomy.version, lambda r: setattr(r, "sent_at", None))


def export_ratings(workspace: ThemeWorkspace, taxonomy: Taxonomy, rows: list[CompanyRating], refs: dict[str, CompanyRef],
                   audience: Literal["public", "internal"], readings: dict[str, dict[str, str]]) -> RedactedExportResult:
    """`readings`: the export cells of each company that has a reading (`reading.export_cells`)."""
    if workspace.lifecycle_state != "ratified":
        raise GovernanceError("The ratings are not approved yet.", 409)
    named = workspace.model_copy(update={"taxonomy_id": taxonomy.taxonomy_id, "taxonomy_version": taxonomy.version})
    return build_redacted_export(named, RedactedExportRequest(audience=audience, rows=[
        ExportRow(
            company_id=r.company_id, name=r.name, isin=refs[r.company_id].isin or "", lei=refs[r.company_id].lei or "", exposure=r.rating, provenance=r.source.title if r.source else "",
            quote=r.source.quote if r.source else "", filing_url=(r.source.url or "") if r.source else "",
            mnpi=r.correction is not None and r.correction.non_public, links="; ".join(LINK_NAMES[t] for t in LINK_TYPES if t in {link.type for link in r.links or []}),
            **readings.get(r.company_id, {}))
        for r in rows if r.rating != "None"]))
