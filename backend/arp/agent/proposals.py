"""Changes the person asks for in a question ("note that RWE promised …"; spec agent-layer-parity). ARP only prepares one:
the turn shows what would change, and nothing is written until the person sends it for approval and a person approves it
in the Inbox. The action itself runs in the domain that owns the record (`arp.platform.semantic.actions`)."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from arp.agent.read_args import ReadArgError, company_id
from arp.agent.router import failed, read_company_id
from arp.core.auth import ROLE_RANK, Principal
from arp.core.company_names import words
from arp.db.models import Company
from arp.db.postgres_models import StwEngagementModel
from arp.db.session import transaction
from arp.platform.semantic.actions import ActionKind, ActionProposal
from arp.platform.semantic.ontology import EntityKind

Change = Literal["commitment", "next_step"]
OPEN = ("open", "stalled")
_TITLE = {"commitment": "Add a commitment", "next_step": "Set the next step"}


class ActionArgs(BaseModel):
    """What the router model fills in; everything here is shown to the person before it goes anywhere."""

    model_config = ConfigDict(extra="ignore")
    company: str | None = None
    engagement: str | None = None
    text: str = Field(min_length=3, max_length=500)
    due: date | None = None


class ChangeRow(BaseModel):
    label: str
    before: str | None = None
    after: str


class ChangeProposal(BaseModel):
    """A prepared change as the turn stores it. `action_id` and `state` are set once the person sent it for approval; the `state` of a
    suggestion or a run is what its button did (spec calculation-workbench, "In the chat")."""

    title: str
    subject: str
    changes: list[ChangeRow]
    request: ActionProposal | None = None
    action_id: str | None = None
    state: Literal["PENDING_APPROVAL", "APPROVED", "REJECTED", "EXECUTED", "FAILED", "SAVED", "STARTED", "ALREADY_WAITING"] | None = None
    decided_by: str | None = None
    note: str | None = None
    kind: Literal["approval", "suggestion", "run", "new_field"] = "approval"  # a suggestion or a run is no action: it never reaches the Inbox
    command: dict[str, Any] | None = None  # what its button does, for a suggestion or a run
    link: str | None = None  # where the button led, once it was pressed
    pressed_by: str | None = None


def prepare(change: str | None, raw: dict[str, Any] | None, question: str, context: dict[str, Any], who: Principal) -> dict[str, Any]:
    """The turn's outcome: the change to look at, a choice, or why ARP cannot prepare it."""
    if ROLE_RANK.get(who.role, -1) < ROLE_RANK["analyst"]:
        return failed("Your role can read but not change records.")
    if change not in _TITLE:
        return failed("ARP can add a commitment or set the next step of an engagement. It cannot make this change from a question.")
    try:
        args = ActionArgs.model_validate(raw or {})
        named = company_id(args.company) if args.company else read_company_id(context.get("company_id") or "")
        cid = UUID(named)
    except ValidationError as exc:
        return failed(f"ARP could not read the change: {exc.errors()[0]['msg']}")
    except ReadArgError as exc:
        return failed(str(exc)) | ({"choice": exc.choice} if exc.choice else {})
    except ValueError:
        return failed("Name the company the change is for.")
    with transaction() as s:
        company = s.scalar(select(Company.name).where(Company.id == cid))
        found = list(s.scalars(select(StwEngagementModel).where(
            StwEngagementModel.company_uuid == cid, StwEngagementModel.status.in_(OPEN)).order_by(StwEngagementModel.started_at)))
        if not found:
            return failed(f"There is no open engagement with {company}. Start one in StewardIQ first.")
        labels = _labels(found)
        fitting = _fitting(args.engagement or "", found, labels)
        if len(fitting) > 1:
            names = [labels[e.engagement_id] for e in fitting]
            return failed(f"Which engagement with {company} do you mean? {', '.join(names)}") | {
                "choice": {"typed": args.engagement or "engagement", "names": names}}
        return {"status": "done", "proposal": _proposal(change, args, fitting[0], company, cid, question).model_dump(mode="json")}


def _labels(engagements: list[StwEngagementModel]) -> dict[str, str]:
    """What the person picks by: the theme, with the start date and else the id where two engagements share one."""
    def label(e: StwEngagementModel, *more: str) -> str:
        return " ".join((e.theme or "Engagement", *more))

    dated = {e.engagement_id: label(e, f"since {e.started_at:%Y-%m-%d}") if e.started_at else label(e, e.engagement_id) for e in engagements}
    out = {}
    for e in engagements:
        i = e.engagement_id
        same_theme = sum(o.theme == e.theme for o in engagements) > 1
        out[i] = label(e) if not same_theme else dated[i] if list(dated.values()).count(dated[i]) == 1 else label(e, i)
    return out


def _fitting(typed: str, engagements: list[StwEngagementModel], labels: dict[str, str]) -> list[StwEngagementModel]:
    """The engagements a topic can mean: the one it names in full, else those with all its words, else those with any."""
    said = set(words(typed))
    named = {e.engagement_id: set(words(labels[e.engagement_id])) for e in engagements}
    for fits in (lambda have: have == said, lambda have: said <= have, lambda have: bool(said & have)):
        if said and (found := [e for e in engagements if fits(named[e.engagement_id])]):
            return found
    return engagements


def _proposal(change: Change, args: ActionArgs, e: StwEngagementModel, company: str, cid: UUID, question: str) -> ChangeProposal:
    before = ((e.extension_metadata or {}).get("next_step") or {}) if change == "next_step" else {}
    rows = [ChangeRow(label="Commitment" if change == "commitment" else "Next step", before=before.get("text"), after=args.text.strip())]
    if args.due or before.get("due"):
        rows.append(ChangeRow(label="Due", before=before.get("due"), after=args.due.isoformat() if args.due else "No date"))
    request = ActionProposal(
        action_kind=ActionKind.PROPOSE_ENGAGEMENT_CHANGE, target_entity_kind=EntityKind.ENGAGEMENT, target_entity_id=e.engagement_id,
        company_id=str(cid), rationale=f"Asked in Agent ARP: {question}"[:2000],
        payload={"change": change, "company": company, "engagement": e.theme, "text": args.text.strip(),
                 "due": args.due.isoformat() if args.due else None, "replaces": before.get("text"), "replaces_due": before.get("due")})
    return ChangeProposal(title=_TITLE[change], subject=f"{company}: {e.theme}", changes=rows, request=request)
