"""What waits for a second person in StewardIQ, as Inbox tasks. The list is the one of the StewardIQ Review page; each item is decided by the
function that decides it there."""

from __future__ import annotations

import re
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy import select

from arp.api.inbox import records
from arp.api.inbox.model import (
    ALONE,
    SINGLE,
    STALE,
    Button,
    Context,
    DecisionIn,
    DecisionOut,
    OpenTask,
    Part,
    PartFact,
    Section,
    TaskDetail,
    for_viewer,
    not_found,
    place_for,
    seal,
    single,
    used_elsewhere,
    words,
)
from arp.api.routers import (
    stewardship_mandates,
    stewardship_outreach,
    stewardship_policies,
    stewardship_review,
    stewardship_triage,
)
from arp.db.postgres_models import VoteItemModel, VoteMeetingModel, VoteRecommendationModel
from arp.db.session import transaction
from arp.domains.stewardiq import triage, vote_store
from arp.domains.stewardiq.public import ApprovalRefused, overlay
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.stewardship import drafting, voting_policies
from arp.stewardship.config_store import PolicyStore
from arp.storage.portfolio_store_factory import build_portfolio_store

GUIDELINES = "voting_guidelines"
PAGE = "#/stewardship/review"
WORKSPACE = "StewardIQ"
WHY = {
    "vote_override": "{staged_by} changed it, a second person decides", "guideline_version": "New version, a second person releases it",
    "outreach_draft": "A second person reads it before it goes out", "client_exception": "A second person decides",
}
APPROVE, SEND_BACK = Button(verb="approve", label="Approve"), Button(verb="send_back", label="Send back", reason=True)


def _queue(ctx: Context) -> list[dict]:
    return stewardship_review.get_review_queue(ctx.settings, ctx.streams)["items"]


def _id(item: dict) -> str:
    return f"steward:{item['kind']}:{item['ref']}"


def _record(item: dict) -> str:
    return records.record_key(_id(item), SINGLE)


def _content(ctx: Context, item: dict) -> str:
    """What the item says, to notice that its author changed it after it was sent back."""
    kind, ref = item["kind"], item["ref"]
    if kind == "outreach_draft":
        return drafting.DraftStore(ctx.dsn).get(ref)["text"]
    if kind == "guideline_version":
        return (voting_policies.release_of(ctx.dsn, int(ref)) or {}).get("at", "")
    if kind != "triage_item":
        return ""
    text = _triage_text(ctx, ref)
    return f"{item['title'].split(': ', 1)[0]}: {text[:100]}\n{text}"  # the form stored before the titles were shown in full


def _triage_text(ctx: Context, ref: str) -> str:
    with transaction(ctx.dsn) as s:
        return triage.get_item(s, ref)[1]["detail"] or ""


def still_returned(ctx: Context, returned: dict[str, records.Returned]) -> list[records.Returned]:
    """The records of StewardIQ whose part is still with its author."""
    waiting = {_record(i): i for i in _queue(ctx)}
    return [r for k, r in returned.items() if r.task.startswith("steward:")
            and (r.left_queue if k not in waiting else records.is_out(r, _content(ctx, waiting[k])))]  # fmt: skip


def _open(ctx: Context) -> list[dict]:
    returned = records.returned(ctx)
    # the content is read only for an item that was sent back before
    return [i for i in _queue(ctx) if not ((r := returned.get(_record(i))) and records.is_out(r, _content(ctx, i)))]


def _due_dates(ctx: Context, items: list[dict]) -> dict[str, date | None]:
    refs = [i["ref"] for i in items if i["kind"] == "vote_override"]
    if not refs:
        return {}
    query = (select(VoteRecommendationModel.rec_id, VoteMeetingModel.cutoff_at, VoteMeetingModel.meeting_date)
             .join(VoteMeetingModel, VoteMeetingModel.meeting_id == VoteRecommendationModel.meeting_id).where(VoteRecommendationModel.rec_id.in_(refs)))
    with transaction(ctx.dsn) as s:
        return {ref: at.date() if (at := cutoff or meeting) else None for ref, cutoff, meeting in s.execute(query)}


def _title(item: dict) -> str:
    if item["kind"] == "vote_override":
        return f"Vote recommendation for {item['company'] or 'an unknown company'}"
    if item["kind"] == "outreach_draft":
        return f"{words(item['title'].split(' on ', 1)[0])} to {item['company']}"
    if item["kind"] == "triage_item":  # its kind stands below the title
        return item["title"].split(": ", 1)[-1].removeprefix("PM note: ") or item["title"]
    return words(item["title"])


def _kind_label(item: dict) -> str:
    """The kind of a triage item, with the level that a second person confirms for an influence claim."""
    level = re.match(r"VOICE L(\d)", item["title"])
    return f"{item['category_label']}, level {level[1]}" if level else item["category_label"]


def _task(ctx: Context, item: dict, due: date | None = None) -> OpenTask:
    kind, place = item["kind"], place_for(ctx.principal, authors=item["authors"])
    why = _kind_label(item) if kind == "triage_item" else ALONE if ctx.principal.approves_own else WHY[kind].format(**item)
    return OpenTask(id=_id(item), title=_title(item), why=why, workspace=WORKSPACE, href=PAGE, due=due, since=item["staged_at"], places=[place],
                    withdraw=_may_withdraw(ctx, item))  # fmt: skip


def _may_withdraw(ctx: Context, item: dict) -> bool:
    if item["staged_by"] != ctx.principal.user_id:
        return False
    return item["kind"] == "vote_override" or (item["kind"] == "guideline_version" and voting_policies.release_of(ctx.dsn, int(item["ref"])) is not None)


def tasks(ctx: Context) -> list[OpenTask]:
    items = _open(ctx)
    due = _due_dates(ctx, items)
    return [_task(ctx, i, due.get(i["ref"])) for i in items]


def _item(ctx: Context, task: str) -> dict:
    item = next((i for i in _open(ctx) if _id(i) == task), None)
    if item is None:
        raise not_found()
    return item


def detail(ctx: Context, task: str) -> TaskDetail:
    row = _task(ctx, _item(ctx, task))
    return single(row, row.title)


# --- One part ----------------------------------------------------------------------------------------------------


def part(ctx: Context, task: str, key: str) -> Part:
    item = _item(ctx, task)
    body = _PART[item["kind"]](ctx, item)
    content = _content(ctx, item)
    return seal(for_viewer(body, place_for(ctx.principal, authors=item["authors"])), item["staged_at"], item["authors"], content,
                workspace=WORKSPACE, item=item, content=content)  # fmt: skip


def _facts(pairs: list[tuple[str, object]]) -> list[PartFact]:
    return [PartFact(label=label, value=str(value)) for label, value in pairs if value not in (None, "")]


def _day(at: object) -> str | None:
    return f"{at.day} {at:%b %Y}" if at else None


def _override(ctx: Context, item: dict) -> Part:
    with transaction(ctx.dsn) as s:
        rec = s.get(VoteRecommendationModel, item["ref"])
        vote, meeting = s.get(VoteItemModel, rec.item_id), s.get(VoteMeetingModel, rec.meeting_id)
        facts = _facts([
            ("Policy says", words(rec.policy_direction)), ("Changed to", words(rec.final_direction or "")), ("Meeting", _day(meeting.meeting_date)),
            ("Vote by", _day(meeting.cutoff_at)), ("Changed by", rec.override_by),
        ])
        return Part(title=f"Item {vote.item_number}: {vote.description}", facts=facts, href=PAGE, buttons=[APPROVE, SEND_BACK],
                    sections=[Section(title="Reason for the change", lines=[rec.override_reason or ""])])  # fmt: skip


def _guideline(ctx: Context, item: dict) -> Part:
    store, version = PolicyStore(ctx.dsn), int(item["ref"])
    meta = next(v for v in store.versions(GUIDELINES) if v["version"] == version)
    changes = voting_policies.changed_limits(store.content(GUIDELINES, version), store.active(GUIDELINES))
    lines = [f"{words(c['issue_id'])}, {words(c['parameter'].replace('.', ' '))}: {c['house']} → {c['value']}" for c in changes]
    sections = [Section(title="What changes", lines=lines or ["No limit differs from the policy in use"])]
    if meta["note"]:
        sections.append(Section(title="Reason for the change", lines=[meta["note"]]))
    return Part(title=_title(item), facts=_facts([("Version", version), ("Saved by", item["staged_by"])]), sections=sections, href=PAGE,
                buttons=[Button(verb="approve", label="Release"), SEND_BACK])  # fmt: skip


def _draft(ctx: Context, item: dict) -> Part:
    draft = drafting.DraftStore(ctx.dsn).get(item["ref"])
    flags = [f"“{f['match']}”: {f['suggestion'] or words(f['category'])}" for f in draft["style_flags"]]
    flags += [f"“{sentence}”: this puts pressure on the company" for sentence in drafting.unexplained_pressure(draft)]
    sections = [Section(title="Text", lines=draft["text"].splitlines())]
    if flags:
        sections.append(Section(title="Check before you approve", lines=flags))
    facts = [("Company", draft["company"]), ("Topic", draft["theme"]), ("Counts as", words(draft["interaction_type"])), ("Written by", draft["created_by"])]
    return Part(title=_title(item), facts=_facts(facts), sections=sections, href=PAGE,
                buttons=[APPROVE.model_copy(update={"reason": bool(flags)}), SEND_BACK])  # fmt: skip


def _exception(ctx: Context, item: dict) -> Part:
    e = overlay.get_exception(build_portfolio_store(ctx.settings), ctx.dsn, item["mandate_id"], item["ref"])
    facts = [("Client", item["mandate_id"]), ("Company", item["company"]), ("Topic", words(e["theme"] or "")), ("Vote", words(e["vote_direction"] or "")),
             ("Entered by", e["created_by"])]  # fmt: skip
    return Part(title=_title(item), facts=_facts(facts), sections=[Section(title="Why", lines=[e["note"] or ""])], href=PAGE,
                buttons=[Button(verb="approve", label="Adopt"), Button(verb="reject", label="Decline", reason=True)])  # fmt: skip


def _triage(ctx: Context, item: dict) -> Part:
    facts = [("Kind", _kind_label(item)), ("Company", item["company"]), ("Entered by", item["staged_by"])]
    return Part(title=_title(item), facts=_facts(facts), sections=[Section(title="Text", lines=_triage_text(ctx, item["ref"]).splitlines())], href=PAGE,
                buttons=[APPROVE, SEND_BACK])  # fmt: skip


_PART = {"vote_override": _override, "guideline_version": _guideline, "outreach_draft": _draft, "client_exception": _exception, "triage_item": _triage}


# --- Decisions ---------------------------------------------------------------------------------------------------


def _vote(ctx: Context, ref: str, action: str, **seen: datetime) -> None:
    """`seen`: when the recommendation the person read was last changed."""
    me = ctx.principal
    try:
        with transaction(ctx.dsn) as s:
            vote_store.act(s, ref, action, me.user_id, me.role, me.approves_own, **seen)
    except vote_store.NotFound:
        raise not_found() from None
    except VoteRefused as exc:  # without a text: the recommendation moved on
        raise HTTPException(exc.status, exc.message or (STALE if seen else used_elsewhere(WORKSPACE).detail)) from None
    except ApprovalRefused as exc:
        raise HTTPException(403, str(exc)) from None


def _adopt(ctx: Context, item: dict, decision: str) -> None:
    body = stewardship_mandates.ClientExceptionDecision(decision=decision)
    stewardship_mandates.post_exception_decision(item["mandate_id"], item["ref"], body, ctx.settings, ctx.principal)


def decide(ctx: Context, req: DecisionIn, shown: Part) -> DecisionOut:
    item, me = shown._seen["item"], ctx.principal
    kind, ref, reason = item["kind"], item["ref"], req.reason.strip()
    if req.verb != "approve":
        return _refuse(ctx, req, item, shown)
    if kind == "vote_override":
        _vote(ctx, ref, "approve", seen=item["staged_at"])
    elif kind == "guideline_version":
        stewardship_policies.activate_policy_version(GUIDELINES, stewardship_policies.ActivateRequest(version=int(ref)), ctx.streams, me)
        return DecisionOut(label="Released", reopen=False)
    elif kind == "client_exception":
        _adopt(ctx, item, "adopt")
        return DecisionOut(label="Adopted", reopen=False)
    elif kind == "triage_item":
        stewardship_triage.post_triage_ratify(ref, stewardship_triage.TriageRatifyRequest(comment=reason), ctx.settings, me)
    else:
        stewardship_outreach.approve_draft(ref, stewardship_outreach.ApproveDraftRequest(note=reason, seen_text=shown._seen["content"]), ctx.streams, me)
    return DecisionOut(label="Approved", reopen=kind == "outreach_draft")


def _refuse(ctx: Context, req: DecisionIn, item: dict, shown: Part) -> DecisionOut:
    """Send back, or decline a client exception: the author gets the reason either way."""
    kind, content, left_queue = item["kind"], shown._seen["content"], False
    release = voting_policies.release_of(ctx.dsn, int(item["ref"])) if kind == "guideline_version" else None  # an own policy that was sent for release
    if kind == "vote_override":
        _vote(ctx, item["ref"], "reject_override", seen=item["staged_at"])
        left_queue = True
    elif kind == "client_exception":
        _adopt(ctx, item, "decline")
        left_queue = True
    elif release:
        voting_policies.take_back(ctx.dsn, int(item["ref"]))
        left_queue = True
    records.send_back(ctx, req, shown, workspace=WORKSPACE, authors=item["authors"], content=content, left_queue=left_queue)
    out = DecisionOut(label="Declined" if kind == "client_exception" else "Sent back", reopen=kind != "client_exception")
    out._before = release or {}
    return out


def reopen(ctx: Context, logged: records.Logged) -> None:
    kind, ref = logged.row.task.split(":", 2)[1:]
    if logged.row.label == "Sent back":
        records.sent_back_by_viewer(ctx, logged)
        if kind == "vote_override":
            _vote(ctx, ref, "reopen")
        if kind == "guideline_version" and logged.before:
            _release_again(ctx, int(ref), logged.before)
        records.end_send_back(ctx.dsn, logged.row.task)
    elif logged.row.label == "Approved" and kind == "outreach_draft":
        try:
            drafting.reopen(drafting.DraftStore(ctx.dsn), ref, ctx.principal.user_id, logged.row.at)
        except (KeyError, ValueError):
            raise used_elsewhere(WORKSPACE) from None
    else:
        raise used_elsewhere(WORKSPACE)


def _release_again(ctx: Context, version: int, release: dict) -> None:
    try:
        voting_policies.release(ctx.dsn, version, release["by"], release["at"])
    except voting_policies.AlreadyReleased:
        raise used_elsewhere(WORKSPACE) from None


def withdraw(ctx: Context, task: str) -> None:
    item = _item(ctx, task)
    if not _may_withdraw(ctx, item):
        raise used_elsewhere(WORKSPACE)
    if item["kind"] == "vote_override":
        _vote(ctx, item["ref"], "withdraw")
    else:
        voting_policies.take_back(ctx.dsn, int(item["ref"]))
