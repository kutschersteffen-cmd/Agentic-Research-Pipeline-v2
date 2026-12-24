"""Own criteria, committees, values an analyst enters, and evaluating without storing (spec proxy-desk-rules-builder, slice 2).

Own criteria and committees live in `app_documents` (namespaces `vote_criteria`, `vote_committees`); an entered value is a fact of
the meeting with source `analyst`. Nothing here votes: ARP only recommends."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from fnmatch import fnmatchcase

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import AppDocument
from arp.db.postgres_models import VoteDocumentModel, VoteGovernanceFactModel, VoteMeetingModel, VoteRecommendationModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_context, vote_store
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.schemas.common import new_id
from arp.stewardship import voting, voting_policies
from arp.stewardship.config_store import PolicyStore
from arp.stewardship.sample import load_sample
from arp.stewardship.voting_rules_check import TOPICS, rule_keys

POLICY = "voting_guidelines"
CRITERIA = "vote_criteria"
COMMITTEES = vote_context.COMMITTEES
VALUES = "vote_values"  # who entered or removed which value of a meeting, for the log
MAX_NAME, MAX_QUESTION = 80, 500
SEVERITIES = ("environmental_severity", "social_severity")  # numbers from 0 to 5 an analyst enters without a quote
OPS = ("+", "-", "*", "/")


def _now() -> str:
    return datetime.now(UTC).isoformat()


# --- Own criteria ------------------------------------------------------------------------------------------------


def _repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, CRITERIA)


def all_definitions(dsn: str) -> dict[str, dict]:
    """The definition of every own criterion ever made, deleted ones included (a version may still carry it)."""
    return {key: doc["definition"] for key, doc in _repo(dsn).list_items()}


def definitions(dsn: str) -> dict[str, dict]:
    """The own criteria that exist."""
    return {key: doc["definition"] for key, doc in _repo(dsn).list_items() if not doc.get("deleted")}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_") or "criterion"


def _check_definition(body: dict, known: dict[str, dict]) -> dict:
    name = (body.get("name") or "").strip()
    if not 1 <= len(name) <= MAX_NAME:
        raise VoteRefused(422, f"The name has 1 to {MAX_NAME} characters")
    definition = {"name": name, "type": body.get("type"), "unit": body.get("unit") or None, "level": body.get("level"), "source": body.get("source")}
    if definition["type"] not in ("number", "bool"):
        raise VoteRefused(422, "The type is number or bool")
    if definition["level"] not in ("company", "director"):
        raise VoteRefused(422, "The level is company or director")
    source = definition["source"]
    if source == "filing":
        question = (body.get("question") or "").strip()
        if body.get("form") not in ("DEF 14A", "10-K") or not 1 <= len(question) <= MAX_QUESTION:
            raise VoteRefused(422, f"A criterion from a filing needs the form DEF 14A or 10-K and a question of 1 to {MAX_QUESTION} characters")
        definition |= {"form": body["form"], "question": question}
    elif source == "calculated":
        definition |= _check_calculation(body, definition, known)
    elif source != "analyst":
        raise VoteRefused(422, "The source is analyst, filing or calculated")
    return definition


def _check_calculation(body: dict, definition: dict, known: dict[str, dict]) -> dict:
    if definition["type"] != "number" or body.get("op") not in OPS:
        raise VoteRefused(422, "A calculated criterion is a number made with + - * or /")
    for part in ("a", "b"):
        entry = known.get(body.get(part) or "")
        if entry is None or entry["type"] != "number" or entry.get("source") == "calculated" or entry["level"] != definition["level"]:
            raise VoteRefused(422, "A calculated criterion needs two number criteria of its level that are not calculated")
    return {"a": body["a"], "op": body["op"], "b": body["b"]}


def add_criterion(dsn: str, body: dict, actor: str) -> dict:
    """Store a new own criterion; its key is never one an earlier criterion had, not even a deleted one."""
    repo = _repo(dsn)
    docs = dict(repo.list_items())
    stored = {k: d["definition"] for k, d in docs.items()}
    live = {k: d["definition"] for k, d in docs.items() if not d.get("deleted")}
    definition = _check_definition(body, {**voting.CATALOGUE, **live})
    if definition["name"].casefold() in {d["name"].casefold() for d in live.values()}:
        raise VoteRefused(422, "This criterion already exists")
    base, n = f"own_{_slug(definition['name'])}", 1
    while True:
        key = base if n == 1 else f"{base}_{n}"
        keyed = {"key": key, **definition}
        if key not in stored and repo.put_if_absent(key, {"definition": keyed, "by": actor, "at": _now(), "history": [{"action": "added", "by": actor, "at": _now()}]}):
            return keyed
        n += 1


def delete_criterion(dsn: str, key: str, contents: list[dict], actor: str) -> None:
    """Delete an own criterion that no rule of `contents` and no other criterion uses. The stored values stay."""
    repo, live = _repo(dsn), definitions(dsn)
    if key not in live:
        raise VoteRefused(404, f"Unknown criterion {key}")
    if uses := used_by(contents).get(key, 0):
        raise VoteRefused(409, f"Used in {uses} rule{'s' if uses != 1 else ''}")
    if user := next((d for d in live.values() if key in (d.get("a"), d.get("b"))), None):
        raise VoteRefused(409, f"Used by the criterion {user['name']}")

    def mark(doc: dict | None) -> dict:
        return {**(doc or {}), "deleted": True, "history": [*(doc or {}).get("history", []), {"action": "deleted", "by": actor, "at": _now()}]}

    repo.update(key, mark)


def used_by(contents: list[dict]) -> dict[str, int]:
    """How many rules read each fact key, over the contents given (the newest version of every policy shown)."""
    count: dict[str, int] = {}
    for content in contents:
        for rule in content.get("rules") or []:
            for key in rule_keys(rule):
                count[key] = count.get(key, 0) + 1
    return count


_GROUPS = (  # first match wins; the keys and patterns are those of the spec
    ("Controversies", ("controversy_severity", "human_rights_severity", "ungc_fail", "environmental_severity", "social_severity")),
    ("Engagement", ("engagement_escalating", "missed_commitments", "months_without_progress", "repeat_years_against")),
    ("Auditor", ("audit_fees", "non_audit_*", "auditor_*", "audit_fees_itemised", "lead_partner_*", "qualified_opinion", "material_weakness")),
    ("Pay", ("ceo_pay_*", "ceo_total_pay", "pay_*", "tsr_*", "prior_say_on_pay_*", "dissent_addressed", "long_term_*", "min_vesting_years", "*_in_pay",
             "severance_multiple", "single_trigger", "targets_disclosed", "undisclosed_discretion", "nonexec_*", "plan_*", "awards_outstanding",
             "*_in_place", "individual_pay_disclosed", "performance_period_years", "bonus_exceeds_long_term", "fixed_pay_share_pct")),
    ("Shareholder rights and capital", ("issuance_*", "buyback_*", "dual_class*", "unapproved_pill", "supermajority_required", "virtual_only_meeting",
                                        "majority_proposal_ignored", "related_party_reviewed", "shares_outstanding", "payout_ratio_pct", "item_text", "contested_election")),
)  # fmt: skip
_SOURCE_LABELS = {"analyst": "Entered by an analyst", "computed": "Calculated", "esg": "Climate data", "engagement": "Engagements", "sector": "Sector", "ballot": "Ballot"}


def group_of(entry: dict) -> str:
    if {"sector", "esg"} & set(entry["sources"]):
        return "Climate and nature"
    return next((name for name, patterns in _GROUPS if any(fnmatchcase(entry["key"], p) for p in patterns)), "Board")


def source_of(entry: dict) -> tuple[str, str]:
    """(`source`, `source_label`) of a catalogue criterion."""
    sources = entry["sources"]
    if entry["key"] == "repeat_years_against":
        return "context", "Own votes"
    labels = [_SOURCE_LABELS.get(s, s) for s in sources]
    if sources == ["analyst"]:
        return "analyst", labels[0]
    if sources == ["computed"]:
        return "calculated", labels[0]
    kind = "filing" if any(s in ("DEF 14A", "10-K", "8-K") for s in sources) else "context"
    return kind, " or ".join(labels)


def listing(dsn: str, contents: list[dict]) -> list[dict]:
    """The catalogue and the own criteria, each with the number of rules that read it."""
    used = used_by(contents)
    rows = []
    for key, entry in voting.CATALOGUE.items():
        source, label = source_of(entry)
        rows.append({"key": key, "name": None, "group": group_of(entry), "type": entry["type"], "unit": entry["unit"], "level": entry["level"], "source": source,
                     "source_label": label, "own": False, "definition": None, "used_by": used.get(key, 0)})  # fmt: skip
    for key, d in definitions(dsn).items():
        label = {"analyst": _SOURCE_LABELS["analyst"], "filing": d.get("form"), "calculated": _SOURCE_LABELS["computed"]}[d["source"]]
        rows.append({"key": key, "name": d["name"], "group": "Your criteria", "type": d["type"], "unit": d.get("unit"), "level": d["level"], "source": d["source"],
                     "source_label": label, "own": True, "definition": d, "used_by": used.get(key, 0)})  # fmt: skip
    return rows


def entries(s: Session) -> dict[str, dict]:
    """Every fact key a fact may carry: the catalogue and all own criteria."""
    found = {row.doc_key: row.payload["definition"] for row in s.scalars(select(AppDocument).where(AppDocument.namespace == CRITERIA))}
    return {**voting.CATALOGUE, **found}


# --- Values an analyst enters ------------------------------------------------------------------------------------


def put_value(s: Session, meeting_id: str, key: str, body: dict, actor: str) -> None:
    """Store (or, with a null value, remove) the value of a criterion that is entered by hand, as a fact with source `analyst`."""
    known = entries(s)
    entry = known.get(key)
    if entry is None:
        raise vote_store.NotFound(f"Unknown criterion {key}")
    meeting = vote_store._meeting(s, meeting_id)
    own = key not in voting.CATALOGUE
    source = entry["source"] if own else None
    if own and source == "calculated":
        raise VoteRefused(422, "This value is calculated")
    if not own and key not in SEVERITIES:
        raise VoteRefused(422, "Enter this value with a document and a quote" if entry["sources"] == ["analyst"] else "This value comes from a filing")
    require_unfrozen(s, meeting_id)
    director = (body.get("director_name") or "").strip() or None
    if entry["level"] == "director" and director is None:
        raise VoteRefused(422, "This criterion belongs to one director: give director_name")
    if entry["level"] != "director":
        director = None
    mine = [f for f in s.scalars(select(VoteGovernanceFactModel).where(VoteGovernanceFactModel.meeting_id == meeting_id, VoteGovernanceFactModel.fact_key == key))
            if (f.director_name or "").casefold() == (director or "").casefold()]  # fmt: skip
    if any(f.source != "analyst" and f.grounded for f in mine):
        raise VoteRefused(422, "This value comes from a filing")
    value = body.get("value")
    for fact in (f for f in mine if f.source == "analyst"):
        s.delete(fact)
    s.flush()
    note = {"key": key, "name": entry.get("name") or key, "director": director, "action": "entered" if value is not None else "removed", "by": actor, "at": _now()}
    JsonDocumentRepo(s.connection(), VALUES).update(meeting_id, lambda doc: {"history": [*(doc or {}).get("history", []), note]}, session=s)
    if value is None:
        return
    column = _column(entry, key, value)
    s.add(VoteGovernanceFactModel(fact_id=new_id("vfact"), meeting_id=meeting.meeting_id, director_name=director, fact_key=key, grounded=True, source="analyst",
                                  created_by=actor, created_at=datetime.now(UTC), **{column: value}))  # fmt: skip


def _column(entry: dict, key: str, value: object) -> str:
    if entry["type"] == "bool":
        if not isinstance(value, bool):
            raise VoteRefused(422, "Enter yes or no")
        return "value_bool"
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise VoteRefused(422, "Enter a number from 0 to 5" if key in SEVERITIES else "Enter a number")
    if key in SEVERITIES and not 0 <= value <= 5:
        raise VoteRefused(422, "Enter a number from 0 to 5")
    return "value_num"


def require_unfrozen(s: Session, meeting_id: str) -> None:
    if vote_store.frozen_at(s, meeting_id):
        raise VoteRefused(409, "Meeting is frozen")


# --- Committees --------------------------------------------------------------------------------------------------


def _squash(text: str) -> str:
    return " ".join(text.split())


def committees_of(s: Session, meeting_id: str) -> list[dict]:
    vote_store._meeting(s, meeting_id)
    return vote_context.committees(s, meeting_id)


def _is_proxy_of(document: VoteDocumentModel, meeting: VoteMeetingModel) -> bool:
    """Whether the document is a proxy statement of the meeting's company."""
    return document.form == "DEF 14A" and document.company_id == meeting.company_id


def put_committees(s: Session, meeting_id: str, given: list[dict], actor: str) -> list[dict]:
    """Replace the committees of a meeting. A committee needs a name, a topic, a chair and a quote that stands in the proxy statement."""
    meeting = vote_store._meeting(s, meeting_id)
    require_unfrozen(s, meeting_id)
    at, out = _now(), []
    for c in given:
        name, chair, quote = (c.get("name") or "").strip(), (c.get("chair") or "").strip(), (c.get("quote") or "").strip()
        topics = list(dict.fromkeys(c.get("topics") or []))
        if not name or not chair or not quote or not topics or any(t not in TOPICS for t in topics):
            raise VoteRefused(422, f"A committee needs a name, a chair, a quote and at least one topic of {', '.join(TOPICS)}")
        document = s.get(VoteDocumentModel, c.get("document_id") or "")
        if document is None or not _is_proxy_of(document, meeting) or _squash(quote) not in _squash(document.text or ""):
            raise VoteRefused(422, "The quote is not in the proxy statement")
        members = [m.strip() for m in c.get("members") or [] if m.strip()]
        out.append({"name": name, "topics": topics, "chair": chair, "members": members, "page": c.get("page"), "quote": quote,
                    "document_id": document.document_id, "by": actor, "at": at})  # fmt: skip
    JsonDocumentRepo(s.connection(), COMMITTEES).update(
        meeting_id, lambda doc: {"committees": out, "history": [*(doc or {}).get("history", []), {"action": "committees entered", "by": actor, "at": at, "count": len(out)}]}, session=s)
    return out


# --- Example policies --------------------------------------------------------------------------------------------


class NoRules(Exception):
    """The active guidelines have no rules, so no example can start from them."""


def add_examples(dsn: str, actor: str) -> list[str]:
    """Save the example policies whose names no version has yet, each starting from the active version; the names added."""
    store = PolicyStore(dsn)
    base = store.content(POLICY, store.active_version(POLICY))
    if not base.get("rules"):
        raise NoRules
    added = []
    with transaction(dsn) as s:
        voting_policies.lock_saving(s)  # two clicks at once save each example once
        have = {n.casefold() for n in store.names(POLICY).values()}
        for name, content in voting_policies.example_contents(base).items():
            if name.casefold() in have:
                continue
            version = store.save(POLICY, {**content, "name": name, "description": voting_policies.DESCRIPTIONS[name]}, f"{name}, example", actor, load_sample())
            voting_policies.mark_example(dsn, name, version)
            added.append(name)
    return added


def reevaluate(s: Session, meeting_id: str, content: dict, version: int, actor: str, role: str) -> None:
    """Evaluate the meeting again under `content` when it has recommendations and is not frozen: what a person changed shows at once."""
    if s.scalar(select(VoteRecommendationModel.rec_id).where(VoteRecommendationModel.meeting_id == meeting_id).limit(1)) is not None:
        vote_store.evaluate_meeting(s, meeting_id, content, version, actor, role)


# --- Own criteria in the search for missing facts ----------------------------------------------------------------


def filing_entries(dsn: str) -> dict[str, dict]:
    """The own criteria that a filing states, shaped like catalogue entries: the question is the prompt, the form the source."""
    return {key: {"key": key, "type": d["type"], "unit": d.get("unit"), "level": d["level"], "sources": [d["form"]], "prompt": d["question"], "period_field": None, "own": True}
            for key, d in definitions(dsn).items() if d["source"] == "filing"}  # fmt: skip


def read_by_policies(dsn: str, own: dict[str, dict], nominees: tuple[str, ...]) -> list[tuple[str, str | None]]:
    """(key, director) of the own filing criteria that a rule of the active policy or of an own policy that is shown reads."""
    store = PolicyStore(dsn)
    activated = {a["version"] for a in store.activations(POLICY)}
    contents = [store.content(POLICY, store.active_version(POLICY)), *(p["content"] for p in voting_policies.shown(dsn, store.named(POLICY), activated))]
    keys = dict.fromkeys(k for c in contents for r in c.get("rules") or [] for k in rule_keys(r) if k in own)
    return [(k, d) for k in keys for d in (dict.fromkeys(nominees) if own[k]["level"] == "director" else [None])]
