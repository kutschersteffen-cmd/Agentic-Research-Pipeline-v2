"""Review items as Inbox tasks: the values, codes, companies and reports a run could not settle, one task per run and kind of item.
Decided through `arp.review.decide`, theme and transition plan answers through the review route's `submit_review`."""

from __future__ import annotations

import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from fastapi import HTTPException

from arp.api.inbox.model import (
    DECIDED_FIRST,
    DISAGREE,
    STALE,
    WROTE,
    Button,
    Change,
    Context,
    Decided,
    DecisionIn,
    DecisionOut,
    DoneRow,
    OpenTask,
    Part,
    PartFact,
    Place,
    Quote,
    Section,
    TaskDetail,
    TaskPart,
    Workspace,
    for_viewer,
    not_found,
    percent,
    place_for,
    seal,
    used_elsewhere,
    words,
)
from arp.api.review_endpoints import submit_review
from arp.checks.numeric import NUMERIC_TYPES, parse_number
from arp.core.amounts import amount_text
from arp.core.auth import is_author
from arp.job_runtime.review_queue import FINAL_STATES, live_decisions, public_decision
from arp.research.company_links import cited_document
from arp.review import decide as review
from arp.review.context import build_context, run_field_names
from arp.review.items import REVIEWABLE_RUN_TYPES, get_item, list_open_items, run_items
from arp.schemas.common import Citation, RunManifest
from arp.schemas.review import ItemDecisionRequest, ReviewItem, results_field_key

BELONGS, NOT_BELONGS = "Belongs", "Does not belong"
VERDICT = {"include": BELONGS, "exclude": NOT_BELONGS, "uncertain": "Not clear"}
SHARE = {"pure_play": "Almost all", "significant": "Large", "minor": "Small", "none": "Not known"}
TIER = {"Almost all": "High", "Large": "Medium", "Small": "Low"}  # the share of business -> the tier an edit stores
DECISION_LABEL = {"approve": "Approved", "correct": "Changed", "edit": "Changed", "reject": "Rejected", "escalate": "Passed on"}

APPROVE = Button(verb="approve", label="Approve")
REJECT = Button(verb="reject", label="Reject", reason=True)
CHANGE = Button(verb="change", label="Change", reason=True)


@dataclass(frozen=True)
class Group:
    """The words of one kind of task. `title`: None takes the name the run was given."""

    workspace: Workspace
    title: str | None
    why: str
    unit: tuple[str, str]
    href: str = "#/argus/runs?run={run}"


_COMPANIES = ("company", "companies")
GROUPS: dict[str, Group] = {
    "values": Group("Argus View", None, "ARP is not sure about these values", ("value", "values"), "#/argus/review/{run}"),
    "theme": Group("Theme Lab", None, "Does each company belong to the theme?", _COMPANIES, "#/theme/{run}"),
    "sector_code": Group("Theme Lab", "Industry codes", "Is each code right?", _COMPANIES, "#/theme/{run}"),
    "identity": Group("Data Hub", "Company identities", "Is this the right company?", _COMPANIES),
    "security": Group("Data Hub", "Securities without a company", "Which company issued them?", ("security", "securities")),
    "barrier_cell": Group("Design Studio", "Barrier ratings", "A person confirms each rating", ("rating", "ratings"), "#/transitionBarrier"),
    "quarantined_document": Group("Argus View", "Reports held back", "ARP could not trust the text", ("report", "reports"), "#/argus/review/{run}"),
    "discovered_document": Group("Data Hub", "Reports ARP found", "Does each report belong to the company?", ("report", "reports")),
    "no_documents": Group("Data Hub", "Companies without a report", "ARP found nothing for them", _COMPANIES),
    "restatement_candidate": Group("Argus View", "Restated values", "A newer report gives another value", ("value", "values"), "#/argus/review/{run}"),
    "other": Group("Argus View", "Reports ARP could not read", "A person looks at each", ("item", "items")),
}
# The payload keys a part shows as facts, by item kind.
FACTS: dict[str, list[tuple[str, str]]] = {
    "identity": [("Company", "input_name"), ("Website", "resolved_website"), ("CIK", "resolved_cik"), ("LEI", "resolved_lei")],
    "sector_code": [("Company", "name"), ("Industry code", "isic_code")],
    "barrier_cell": [("Rating now", "current"), ("Proposed", "proposed")],
    "quarantined_document": [("Company", "name"), ("Report is about", "covered_entity"), ("Type", "doc_type")],
    "discovered_document": [("Company", "name"), ("Type", "doc_type"), ("Year", "reporting_year"), ("Pages", "page_count"), ("Address", "url")],
    "no_documents": [("Company", "name"), ("Homepage", "homepage_used"), ("Problem", "crawl_error")],
}
LISTS = {"values": "What changes", "not_counted": "Why it waits"}  # payload lists shown as sections


def group_of(item: ReviewItem) -> str:
    kind = item.kind.value
    if kind in ("value", "conflict"):
        return "values"
    return "theme" if kind == "other" and item.run_type == "theme" else kind


def task_id(group: str, run_id: str) -> str:
    return f"{group}:{run_id}" if group in ("values", "theme") else f"items:{group}:{run_id}"


def _parse(task: str) -> tuple[str, str]:
    head, _, rest = task.partition(":")
    group, run_id = rest.split(":", 1) if head == "items" and ":" in rest else (head, rest)
    if group not in GROUPS:
        raise not_found()
    return group, run_id


def _title(group: str, run: RunManifest) -> str:
    if group == "other" and run.run_type == "transition_plan":
        return "Transition plan answers"
    return GROUPS[group].title or run.params.get("theme_name") or run.params.get("schema_name") or words(run.run_type)


def _href(group: str, run_id: str) -> str:
    return GROUPS[group].href.format(run=run_id)


def _place(ctx: Context, item: ReviewItem) -> Place:
    me, mine = ctx.principal, ctx.principal.user_id
    if not me.approves_own:
        if item.kind.value == "barrier_cell" and is_author(mine, item.payload.get("entered_by", [])):
            return Place(waiting=True, note=WROTE)
        if item.state == "first_done" and is_author(mine, item.reviewers[-1:]):
            return Place(waiting=True, note=DECIDED_FIRST)
        if item.state == "disagreed" and is_author(mine, item.reviewers[-2:]):
            return Place(waiting=True, note=DISAGREE)
    rating_change = item.kind.value == "barrier_cell" and item.state == "first_done" and item.payload.get("kind") == "changed"
    needs_approver = item.escalated or item.state == "disagreed" or item.kind.value == "quarantined_document" or rating_change
    return place_for(me, role="approver" if needs_approver else "analyst")


def tasks(ctx: Context) -> list[OpenTask]:
    runs = {m.run_id: m for m in ctx.run_store.list_runs()}
    out: dict[str, OpenTask] = {}
    for item in list_open_items(ctx.run_store, ctx.principal, slim=True):
        group, run = group_of(item), runs.get(item.run_id)
        if run is None:  # deleted between the two reads
            continue
        words_of, id_ = GROUPS[group], task_id(group, item.run_id)
        task = out.setdefault(id_, OpenTask(
            id=id_, title=_title(group, run), why=words_of.why, workspace=words_of.workspace, href=_href(group, item.run_id),
            unit=words_of.unit, since=run.created_at, places=[],
        ))
        task.places.append(place := _place(ctx, item))
        task.names.append(item.payload.get("name") or item.payload.get("input_name") or "")
        task.withdraw |= place.note == DECIDED_FIRST
    return list(out.values())


def _group_items(ctx: Context, task: str) -> tuple[str, RunManifest, list[ReviewItem]]:
    group, run_id = _parse(task)
    run = ctx.run_store.load_manifest(run_id)
    if run is None or run.run_type not in REVIEWABLE_RUN_TYPES:
        raise not_found()
    items = [i for i in run_items(ctx.run_store, run, ctx.principal) if group_of(i) == group]
    if not items:
        raise not_found()
    return group, run, items


def detail(ctx: Context, task: str) -> TaskDetail:
    group, run, items = _group_items(ctx, task)
    names = _Names(ctx, run.run_id)
    values = group in ("values", "restatement_candidate")
    columns = ["Company", "Field", "Value"] if values else ["Company", "ARP proposes", "Confidence"] if group == "theme" else ["Item"]
    parts = []
    for item in items:
        done = item.state in FINAL_STATES
        status = "done" if done else "waiting" if _place(ctx, item).waiting else "open"
        label = _label(item, item.decision) if done and item.decision else None
        parts.append(TaskPart(key=item.item_key, cells=_cells(group, item, names), status=status, label=label))
    return TaskDetail(
        id=task, title=_title(group, run), workspace=GROUPS[group].workspace, unit=GROUPS[group].unit, href=_href(group, run.run_id),
        columns=columns, parts=parts,
    )


class _Names:
    """Field names of a run's schema, and the company names of its results (read when a payload has none)."""

    def __init__(self, ctx: Context, run_id: str) -> None:
        self._ctx, self._run_id, self._fields, self._companies = ctx, run_id, None, None

    def field(self, field_id: str) -> str:
        if self._fields is None:
            self._fields = run_field_names(self._ctx.run_store, self._run_id)
        return self._fields.get(field_id) or words(field_id)

    def company(self, payload: dict) -> str:
        if name := payload.get("name") or payload.get("input_name"):
            return name
        if self._companies is None:
            rows = self._ctx.run_store.read_results(self._run_id)
            self._companies = {k: r["name"] for r in rows if r.get("name") for k in (r.get("issuer_key"), r.get("company_id")) if k}
        ids = [payload.get("company_id"), payload.get("issuer_key")]
        return next((self._companies[i] for i in ids if i in self._companies), None) or next((i for i in ids if i), "")


def _cells(group: str, item: ReviewItem, names: _Names) -> list[str]:
    p = item.payload
    if group == "values":
        return [names.company(p), _field_label(p, names), shown((p.get("field") or {}).get("value"), (p.get("field") or {}).get("unit"), item.currency)]
    if group == "restatement_candidate":
        return [names.company(p), _field_label(p, names), shown(p["new_value"])]
    if group == "theme":
        return [names.company(p) or item.item_key, _verdict(p), percent(p.get("confidence"))]
    return [_name(item, names)]


def _name(item: ReviewItem, names: _Names) -> str:
    p = item.payload
    if item.kind.value == "barrier_cell":
        return f"{p['code']}, {p['region']}"
    if item.kind.value == "quarantined_document":
        return p.get("title") or names.company(p)
    return names.company(p) or item.item_key


def _field_label(payload: dict, names: _Names) -> str:
    period = payload.get("period_end") or (payload.get("field") or {}).get("period_end")
    return names.field(payload.get("field_id") or "") + (f", {period[:4]}" if period else "")


def _verdict(payload: dict) -> str:
    return VERDICT.get(payload.get("verdict") or "", VERDICT["uncertain"])


def shown(value: object, unit: str | None = None, currency: str | None = None) -> str:
    """A value as a person reads it: `1,596 EUR m`, `Yes`, `Not found`. `currency`: that of an amount in millions, which the unit alone may not name."""
    if value is None or value == "":
        return "Not found"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        if text := amount_text(value, unit, currency):
            return text
        text = f"{value:,.10g}" if abs(value) < 1e10 else f"{value:,.0f}"
        return f"{text} {unit}" if unit else text
    return str(value)


# --- One part ----------------------------------------------------------------------------------------------------


def part(ctx: Context, task: str, key: str) -> Part:
    group, item = _item(ctx, task, key)
    names = _Names(ctx, item.run_id)
    body = _value_part(ctx, item, names) if group in ("values", "restatement_candidate") else _theme_part(item) if group == "theme" else _plain_part(item, names)
    body = body.model_copy(update={"href": _part_href(group, item)})
    if item.state in FINAL_STATES:
        body = body.model_copy(update={"buttons": [], "change": None})
    else:
        body = for_viewer(body, _place(ctx, item))
    if (first := _other_decision(item)) and not _to_confirm(item):
        body = body.model_copy(update={"facts": [*body.facts, PartFact(label="First decision", value=_label(item, first))]})
    if item.decision and (item.state in FINAL_STATES or item.decision["mine"]):
        reopen = item.reviewers[-1] == ctx.principal.user_id and review.can_reopen(item.kind.value, item.state)
        body = body.model_copy(update={"decided": Decided(label=_label(item, item.decision), reason=_reason(item, item.decision), reopen=reopen, at=item.decided_at)})
    return seal(body, item.state, item.escalated, len(item.reviewers), item.reviewers[-1:])


def _item(ctx: Context, task: str, key: str) -> tuple[str, ReviewItem]:
    group, run_id = _parse(task)
    item = get_item(ctx.run_store, run_id, key, ctx.principal)
    if item is None or group_of(item) != group:
        raise not_found()
    return group, item


def _part_href(group: str, item: ReviewItem) -> str:
    if group == "barrier_cell":
        return f"#/transitionBarrier/cell/{item.payload['code']}/{item.payload['region']}"
    return _href(group, item.run_id)


def _bundle(ctx: Context, item: ReviewItem, *, published: bool = True) -> dict:
    return build_context(
        ctx.run_store, item.run_id, item.item_key, ctx.principal, settings=ctx.settings, content_store=ctx.content_store, published=published,
    )


def _other_decision(item: ReviewItem) -> dict | None:
    """The first person's decision, for the second person who may see it (`blind_for` hides it otherwise)."""
    first = item.decision if item.state == "first_done" else None
    return first if first and not first["mine"] else None


def _to_confirm(item: ReviewItem) -> dict | None:
    """The first person's correction, which `approve` confirms."""
    first = _other_decision(item)
    return first if first and first["decision"] == "correct" else None


def _value_part(ctx: Context, item: ReviewItem, names: _Names) -> Part:
    bundle, p = _bundle(ctx, item, published=False), item.payload
    value, field = bundle["value"] or {}, bundle["field_definition"] or {}
    unit, period = value.get("unit"), p.get("period_end") or value.get("period_end")
    currency = bundle["item"].get("currency")
    facts = [PartFact(label="Company", value=names.company(p))]
    facts += [PartFact(label="Year", value=period[:4])] if period else []
    conflict = item.kind.value == "conflict"
    if conflict:
        facts.append(PartFact(label="Value now", value=shown(p["accepted"]["value"], unit, currency)))
    if item.kind.value == "restatement_candidate":
        facts.append(PartFact(label="Value before", value=shown(p["previous_value"], unit, currency)))
    facts.append(PartFact(label="New value" if conflict else "Value", value=shown(value.get("value"), unit, currency)))
    sections = [Section(title="Why it waits", lines=[c["plain"] for c in bundle["failed_checks"]])]
    if first := _to_confirm(item):
        facts.append(PartFact(label="Changed to", value=shown(first["corrected_value"]["value"], unit, currency)))
        sections.append(Section(title="Reason for the change", lines=[first["comment"] or ""]))
    if (confidence := value.get("confidence")) is not None:
        facts.append(PartFact(label="Confidence", value=percent(confidence)))
    sections.append(Section(title="From the report", lines=[value.get("basis") or ""]))
    quotes = [_quote(e, _quoted_at(e)) for e in bundle["evidence"]]
    buttons = [APPROVE, CHANGE, REJECT]
    if conflict:
        buttons = [Button(verb="approve", label="Take the new value"), Button(verb="reject", label="Keep the old value")]
    return Part(
        title=names.field(p.get("field_id") or ""), facts=facts, quotes=quotes, buttons=buttons, sections=_filled(sections), href="",
        reasons=[r for r in bundle["route_reasons"] if not r.startswith("check:")],
        change=None if conflict else _value_change(value, field, quote=not quotes),
    )


def _value_change(value: dict, field: dict, *, quote: bool) -> Change:
    current, unit = value.get("value"), value.get("unit")
    options = ["Yes", "No"] if field.get("data_type") == "boolean" or isinstance(current, bool) else [str(v) for v in field.get("allowed_values") or []]
    label = f"Right value in {unit}" if unit and not options else "Right value"
    return Change(
        kind="choice" if options else "text", label=label, options=options, value="" if current is None else shown(current),
        unit=None if options else unit, quote=quote,
    )


def _theme_part(item: ReviewItem) -> Part:
    p, verdict, exposure = item.payload, _verdict(item.payload), item.payload.get("exposure_estimate") or "none"
    share = SHARE.get(exposure, SHARE["none"])
    unclear = verdict == VERDICT["uncertain"]
    facts = [("Activity", p.get("activity_name")), ("ARP proposes", verdict), ("Share of business", share), ("Confidence", percent(p.get("confidence")))]
    choice = [Button(verb="change", label=v, value=v, reason=True) for v in (BELONGS, NOT_BELONGS)]
    return Part(
        title=p.get("name") or p.get("company_id") or item.item_key, facts=[PartFact(label=k, value=v) for k, v in facts if v], href="",
        sections=_filled([Section(title="Why", lines=[p.get("adjudicator_rationale") or p.get("rationale") or ""])]),
        quotes=[_quote(c, f"Page {c['page']}" if c.get("page") else "") for c in p.get("citations") or [] if c.get("quote")],
        buttons=choice if unclear else [APPROVE, CHANGE, REJECT],
        change=Change(kind="choice", label="Right answer", options=[BELONGS, NOT_BELONGS], share=unclear or share == SHARE["none"],
                      value=NOT_BELONGS if verdict == BELONGS else BELONGS),
    )


def _plain_text(key: str, value: object) -> str:
    if key == "doc_type":
        return words(value)
    return str(value) if key in ("reporting_year", "resolved_cik") else shown(value)  # `2025`, not `2,025`


def _plain_part(item: ReviewItem, names: _Names) -> Part:
    p, kind = item.payload, item.kind.value
    pairs = FACTS.get(kind) or [(words(k), k) for k, v in p.items() if isinstance(v, (str, int, float)) and not k.endswith(("_id", "_key", "_at"))]
    if first := _to_confirm(item):
        p = {**p, **{k: v for k, v in first["corrected_value"].items() if k != "value"}, "confirm": first["corrected_value"].get("value")}
        pairs = [*pairs, ("Changed to", "confirm")]
    facts = [PartFact(label=label, value=_plain_text(key, p[key])) for label, key in pairs if p.get(key) not in (None, "")]
    if p.get("confidence") is not None and kind == "identity":
        facts.append(PartFact(label="Confidence", value=percent(p["confidence"])))
    sections = [Section(title=title, lines=p.get(key) or []) for key, title in LISTS.items() if isinstance(p.get(key), list)]
    sections.append(Section(title="Why", lines=[p.get("rationale") or ""]))
    if first:
        sections.append(Section(title="Reason for the change", lines=[first["comment"] or ""]))
    reasons = [r for r in p.get("reason_codes") or [] if isinstance(r, str) and not r.startswith("check:")]
    return Part(title=_name(item, names), facts=facts, reasons=reasons, sections=_filled(sections), buttons=_BUTTONS.get(kind, [APPROVE, REJECT]),
                change=_CODE_CHANGE.get(kind), href="")


_CODE_CHANGE = {
    "sector_code": Change(kind="text", label="Right code"),
    "security": Change(kind="text", label="Right LEI"),
    "identity": Change(kind="text", label="Right website, CIK or LEI"),
}
_BUTTONS = {**{kind: [APPROVE, CHANGE, REJECT] for kind in _CODE_CHANGE}, "no_documents": [APPROVE]}


def _filled(sections: list[Section]) -> list[Section]:
    return [s for s in sections if any(s.lines)]


# --- Decisions ---------------------------------------------------------------------------------------------------


def lock(ctx: Context, task: str) -> AbstractContextManager[None]:
    """The run's lock: nobody decides an item of it meanwhile."""
    _, run_id = _parse(task)
    if ctx.run_store.load_manifest(run_id) is None:
        raise not_found()
    return ctx.run_store.lock(run_id)


def decide(ctx: Context, req: DecisionIn, shown_part: Part) -> DecisionOut:
    group, item = _item(ctx, req.task, req.key)
    label = _label(item, {"decision": req.verb})
    if group == "theme" or (group == "other" and item.run_type != "extraction"):
        decision, tier = _theme_decision(req, shown_part, item)
        submit_review(ctx.run_store, item.run_id, item_key=item.item_key, decision=decision, principal=ctx.principal,
                      edited_value={"value": tier} if tier else None, comment=req.reason.strip() or None)  # fmt: skip
        return DecisionOut(label=label, reopen=True, at=_decided_at(ctx, item))
    out = _corrected(ctx, item, req, shown_part) if req.verb == "change" else _plain_decision(ctx, item, req)
    note = {"first_done": "A second person confirms.", "disagreed": DISAGREE}.get(out["state"])
    return DecisionOut(label=label, waiting=note is not None, note=note, reopen=review.can_reopen(item.kind.value, out["state"]), at=_decided_at(ctx, item))


def _decided_at(ctx: Context, item: ReviewItem) -> str:
    return get_item(ctx.run_store, item.run_id, item.item_key, ctx.principal).decided_at or ""


def _theme_decision(req: DecisionIn, shown_part: Part, item: ReviewItem) -> tuple[str, str | None]:
    if req.verb != "change":
        return req.verb, None
    if req.value not in (BELONGS, NOT_BELONGS):
        raise HTTPException(422, "Not possible here")
    if req.value == NOT_BELONGS:
        return "edit", "None"
    share = req.share or (None if shown_part.change.share else SHARE.get(item.payload.get("exposure_estimate") or "none"))
    if share not in TIER:
        raise HTTPException(422, "Choose the share of business")
    return "edit", TIER[share]


def _send(ctx: Context, item: ReviewItem, etag: str, decision: str, reason_code: str | None, comment: str, corrected: dict | None = None,
          citation: Citation | None = None) -> dict:  # fmt: skip
    body = ItemDecisionRequest(
        decision=decision, reason_code=reason_code, comment=comment.strip() or None, corrected_value=corrected,
        correction_citation=citation, context_etag=etag,
    )
    return review.decide(ctx.run_store, item.run_id, item.item_key, body, ctx.principal, settings=ctx.settings, content_store=ctx.content_store)


def _refused(exc: review.DecisionError) -> HTTPException:
    """Today's refusal, in the Inbox's words where it is about the etag or the quote."""
    text = {
        review.CHANGED: STALE,
        review.NOT_IN_QUOTE: "This number is not in the quoted sentence. Paste the sentence that states it.",
        review.NOT_IN_SOURCE: "This sentence is not in the report. Copy it exactly.",
    }
    return HTTPException(exc.status, text.get(exc.message, exc.message))


def _plain_decision(ctx: Context, item: ReviewItem, req: DecisionIn) -> dict:
    etag = _bundle(ctx, item)["etag"]
    try:
        if req.verb == "approve" and (first := _to_confirm(item)):  # approve what the part shows: the first person's correction
            c = first["correction_citation"]
            citation = Citation(doc_id=c["doc_id"], doc_type=c["doc_type"], quote=c.get("span_text") or c["quote"]) if c else None
            return _send(ctx, item, etag, "correct", first["reason_code"], req.reason or first["comment"] or "", first["corrected_value"], citation)
        code = "confirmed" if req.verb == "approve" else None if item.kind.value == "conflict" else "other"
        return _send(ctx, item, etag, req.verb, code, req.reason)
    except review.DecisionError as exc:
        raise _refused(exc) from exc


def _quote(cited: dict, place: str) -> Quote:
    title, src = cited_document(cited)
    return Quote(text=cited["quote"] or "", place=place, src=src, title=cited.get("title") or title, page=cited.get("page"))


def _quoted_at(evidence: dict) -> str:
    place = f"Page {evidence['page']}" if evidence["page"] else evidence["title"] or ""
    return f"Critical review, {place}" if evidence.get("doubt") else place


def _corrected(ctx: Context, item: ReviewItem, req: DecisionIn, shown_part: Part) -> dict:
    typed, bundle = (req.value or "").strip(), _bundle(ctx, item)
    if not typed:
        raise HTTPException(422, "Enter the right value")
    make = _CODE_VALUE.get(item.kind.value)
    if make:
        tries: list[Citation | None] = [None]
        corrected, pasted = make(typed), ""
    else:
        corrected = _corrected_value(typed, bundle, shown_part.change)
        tries = _citations(bundle, pasted := (req.quote or "").strip())
    # a pasted sentence is looked for in one document after the other, the new number in one quote after the other
    elsewhere = (review.NOT_IN_SOURCE, review.NO_TEXT) if pasted else (review.NOT_IN_SOURCE, review.NO_TEXT, review.NOT_IN_QUOTE)
    for citation in tries:
        try:
            return _send(ctx, item, bundle["etag"], "correct", "wrong_value", req.reason, corrected, citation)
        except review.DecisionError as exc:
            if citation is tries[-1] or exc.message not in elsewhere:
                raise _refused(exc) from exc
    raise HTTPException(422, "Paste the sentence that states it.")


def _corrected_value(typed: str, bundle: dict, change: Change) -> dict:
    value, field = bundle["value"] or {}, bundle["field_definition"] or {}
    current = value.get("value")
    new: object = typed
    if change.options == ["Yes", "No"]:
        new = typed == "Yes"
    elif field.get("data_type") in NUMERIC_TYPES or (isinstance(current, (int, float)) and not isinstance(current, bool)):
        new = parse_number(typed)
        if new is None:
            raise HTTPException(422, "Enter a number")
    return {"value": new, "unit": value.get("unit"), "period_end": value.get("period_end")}


def _citations(bundle: dict, pasted: str) -> list[Citation | None]:
    if pasted:
        return [Citation(doc_id=d["doc_id"], doc_type=d["doc_type"], quote=pasted) for d in bundle["documents"]]
    return [Citation(doc_id=e["doc_id"], doc_type=e["doc_type"], quote=e["quote"]) for e in bundle["evidence"]]


def _identity(typed: str) -> dict:
    if re.fullmatch(r"[A-Za-z0-9]{20}", typed):
        return {"resolved_lei": typed}
    return {"resolved_cik": typed} if typed.isdigit() else {"resolved_website": typed}


_CODE_VALUE: dict[str, Callable[[str], dict]] = {
    "sector_code": lambda typed: {"isic_code": typed}, "security": lambda typed: {"value": typed}, "identity": _identity,
}


def _label(item: ReviewItem, decision: dict) -> str:
    kind = "correct" if decision["decision"] == "change" else decision["decision"]
    if item.kind.value == "conflict":
        return {"approve": "Changed", "reject": "Kept"}.get(kind, DECISION_LABEL[kind])
    return DECISION_LABEL[kind]


def _reason(item: ReviewItem, decision: dict) -> str:
    """The reason; a change puts the new value before it (`Belongs. Builds them`)."""
    new, comment = decision.get("corrected_value") or decision.get("edited_value"), decision.get("comment") or ""
    if decision["decision"] not in ("correct", "edit") or not new:
        return comment
    if group_of(item) == "theme":
        value = NOT_BELONGS if new.get("value") == "None" else BELONGS
    else:
        value = next((shown(v, new.get("unit"), item.currency) for k, v in new.items() if k not in ("unit", "period_end") and v is not None), "")
    return ". ".join(t for t in (value, comment) if t)


# --- Taking back -------------------------------------------------------------------------------------------------


def _reopen(ctx: Context, group: str, item: ReviewItem, at: str | None = None) -> None:
    try:
        review.reopen(ctx.run_store, item.run_id, item.item_key, ctx.principal, settings=ctx.settings, at=at)
    except review.DecisionError as exc:
        raise _refused(exc) if exc.message else used_elsewhere(GROUPS[group].workspace) from exc


def reopen(ctx: Context, task: str, key: str, at: str | None) -> None:
    _reopen(ctx, *_item(ctx, task, key), at)


def withdraw(ctx: Context, task: str) -> None:
    group, _, items = _group_items(ctx, task)
    mine = [i for i in items if i.state == "first_done" and i.reviewers[-1] == ctx.principal.user_id]
    if not mine:
        raise used_elsewhere(GROUPS[group].workspace)
    for item in mine:
        _reopen(ctx, group, item)


def done(ctx: Context, limit: int) -> list[DoneRow]:
    """The viewer's own live decisions on review items, wherever they were decided, newest run first."""
    out: list[DoneRow] = []
    for run_id in ctx.run_store.runs_decided_by(ctx.principal.user_id):
        run = ctx.run_store.load_manifest(run_id)
        if run is not None and run.run_type in REVIEWABLE_RUN_TYPES:
            out += _done_of_run(ctx, run)
        if len(out) >= limit:
            break
    return out


def _done_of_run(ctx: Context, run: RunManifest) -> list[DoneRow]:
    names = _Names(ctx, run.run_id)
    items = {i.item_key: i for i in run_items(ctx.run_store, run, ctx.principal)}
    out = []
    for key, rows in live_decisions(ctx.run_store, run.run_id).items():
        mine = [r for r in rows if r.get("user_id") == ctx.principal.user_id]
        if not mine or (item := items.get(key) or _unqueued(ctx, run, key)) is None:
            continue
        group, last = group_of(item), mine[-1]
        decision, own = public_decision(last, ctx.principal), rows[-1] is last
        reopen = own and review.can_reopen(item.kind.value, item.state)
        used = used_elsewhere(GROUPS[group].workspace).detail
        out.append(DoneRow(
            task=task_id(group, run.run_id), key=key, title=_part_title(group, item, names), workspace=GROUPS[group].workspace,
            label=_label(item, decision), reason=_reason(item, decision), at=last["decided_at"], reopen=reopen,
            note=None if reopen else used if own else "Somebody else decided after you.",
        ))
    return out


def _unqueued(ctx: Context, run: RunManifest, key: str) -> ReviewItem | None:
    """A value decided in Argus View without ever waiting in the queue."""
    if not any(results_field_key(r, f) == key for r in ctx.run_store.read_results(run.run_id) for f in r.get("fields", [])):
        return None
    return get_item(ctx.run_store, run.run_id, key, ctx.principal)


def _part_title(group: str, item: ReviewItem, names: _Names) -> str:
    if group in ("values", "restatement_candidate"):
        return f"{names.company(item.payload)}, {_field_label(item.payload, names)}"
    return _name(item, names)
