"""Evaluating without storing (spec proxy-desk-rules-builder, slice 2): a policy on many meetings, and one rule on up to three with
values assumed. Nothing here writes."""

from __future__ import annotations

from dataclasses import replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.postgres_models import VoteGovernanceFactModel, VoteItemModel, VoteMeetingModel
from arp.domains.stewardiq import vote_store
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.stewardship import voting_rules
from arp.stewardship.voting_rules_check import check, criteria_of

MAX_MEETINGS = 200
_SHOWN = ("fired", "undisclosed", "missing", "excepted", "passed")


def _meetings(s: Session, meeting_ids: list[str] | None) -> list[VoteMeetingModel]:
    if meeting_ids is not None:
        found = {m.meeting_id: m for m in s.scalars(select(VoteMeetingModel).where(VoteMeetingModel.meeting_id.in_(meeting_ids)))}
        if missing := next((i for i in meeting_ids if i not in found), None):
            raise vote_store.NotFound(f"Unknown meeting {missing}")
        return [found[i] for i in meeting_ids]
    researched = select(VoteGovernanceFactModel.meeting_id).distinct()
    q = select(VoteMeetingModel).where(VoteMeetingModel.meeting_id.in_(researched)).order_by(VoteMeetingModel.meeting_date.desc().nulls_last(), VoteMeetingModel.meeting_id)
    return list(s.scalars(q.limit(MAX_MEETINGS)))


def _items(s: Session, meeting_id: str) -> list[VoteItemModel]:
    return list(s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id).order_by(VoteItemModel.item_id)))


def first_error(content: dict) -> None:
    if errors := check(content).errors:
        raise VoteRefused(422, errors[0])


def evaluations(s: Session, content: dict, baseline: dict | None, meeting_ids: list[str] | None) -> dict:
    """The direction of every item under `content` and under `baseline`; traces and unplaced findings only when meetings are named."""
    first_error(content)
    out, changed = [], 0
    for meeting in _meetings(s, meeting_ids):
        facts, context = vote_store._facts(s, meeting.meeting_id), vote_store.meeting_context(s, meeting)
        rows = []
        for item in _items(s, meeting.meeting_id):
            text = vote_store.item_text(item)
            new = voting_rules.evaluate_item(content, text, facts, context).evaluation
            old = voting_rules.evaluate_item(baseline, text, facts, context).evaluation.direction if baseline is not None else None
            changed += old is not None and old != new.direction
            rows.append({"item_id": item.item_id, "direction": new.direction, "baseline_direction": old, **({"trace": new.trace} if meeting_ids is not None else {})})
        entry = {"meeting_id": meeting.meeting_id, "items": rows}
        if meeting_ids is not None:
            entry["unplaced"] = voting_rules.unplaced(content, facts, context)
        out.append(entry)
    return {"meetings": out, "changed": changed}


def _assumed_facts(known: dict[str, dict], values: dict, nominees: tuple[str, ...]) -> list[dict]:
    """A fact for each assumed value; for a director criterion one for every director on the ballot."""
    facts = []
    for key, value in values.items():
        entry = known.get(key)
        if entry is None:
            raise VoteRefused(422, f"unknown fact key '{key}'")
        column = {"bool": "value_bool", "text": "value_text"}.get(entry["type"], "value_num")
        for director in dict.fromkeys(nominees) if entry["level"] == "director" else [None]:
            facts.append({"fact_id": f"assumed_{key}_{director}", "fact_key": key, "director_name": director, "grounded": True, "fiscal_period": None,
                          "value_num": None, "value_bool": None, "value_text": None, "document_form": None, "source": "analyst", column: value})  # fmt: skip
    return facts


def _assumed_context(context: voting_rules.MeetingContext, committee: str) -> voting_rules.MeetingContext:
    if committee == "unknown":
        return replace(context, committees=())
    if committee == "not_up":
        away = {" ".join(p.split()).casefold() for c in context.committees for p in (c["chair"], *(c.get("members") or ()))}
        return replace(context, nominees=tuple(n for n in context.nominees if " ".join(n.split()).casefold() not in away))
    return context


def _finding(entries: list, rule_id: str, unplaced: list[dict]) -> tuple[bool | str, list[str]]:
    live = [e for e in entries if e.outcome in ("fired", "undisclosed")]
    gone = [m for e in entries for m in e.missing]
    if live:
        return True, gone
    if any(e.outcome == "missing" for e in entries):
        return "missing", gone
    if lost := [u for u in unplaced if u["rule_id"] == rule_id]:
        return ("missing", lost[0]["missing"]) if lost[0]["missing"] else (True, [])
    return False, []


def try_rule(s: Session, body: dict) -> list[dict]:
    """What one rule does on up to three meetings, with values assumed instead of found; nothing is stored."""
    rule = body["rule"]
    content = {"positions": body["positions"], "rules": [rule], "criteria": body.get("criteria") or [], "tests": []}
    first_error(content)
    known, assume = criteria_of(content), body.get("assume") or {}
    out = []
    for meeting in _meetings(s, body["meeting_ids"]):
        context = _assumed_context(vote_store.meeting_context(s, meeting), assume.get("committee", "as_filed"))
        facts = [*vote_store._facts(s, meeting.meeting_id), *_assumed_facts(known, assume.get("values") or {}, context.nominees)]
        entries, items = [], []
        for item in _items(s, meeting.meeting_id):
            entry = voting_rules.rule_entry(content, vote_store.item_text(item), facts, context, rule["rule_id"])
            if entry is None or entry.outcome not in _SHOWN:
                continue
            entries.append(entry)
            items.append({"item_id": item.item_id, "direction": entry.result if entry.outcome in ("fired", "undisclosed") else "refer" if entry.outcome == "missing" else None})
        lost = voting_rules.unplaced(content, facts, context)
        finding, missing = _finding(entries, rule["rule_id"], lost)
        responsible = next((e.responsible for e in entries if e.responsible), None)
        out.append({"meeting_id": meeting.meeting_id, "finding": finding, "missing": list(dict.fromkeys(missing)), "excepted": any(e.outcome == "excepted" for e in entries),
                    "responsible": responsible, "items": items, "unplaced": lost})  # fmt: skip
    return out
