"""Ask ARP cards on Argus steps 1, 2 and 5 (step 3 is in assist_step_three.py): what needs a look, as facts and buttons the server computes.

The model only words a paragraph from these facts (arp/argus/assist_text.py); every count and every button comes
from here, so a card never offers what the server cannot do."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from arp.argus.documents import FlowFile
from arp.argus.rows import FlowRow
from arp.schemas.datapoints import FieldDefinition
from arp.schemas.rules import FieldRule

CONFIDENT = 0.8  # a value at or above this score, with one passage and no verifier disagreement, only needs a yes


class AssistAction(BaseModel):
    kind: Literal["edit_company", "find_documents", "add_field", "use_profile"]
    label: str
    company_id: str | None = None  # edit_company, find_documents
    field: FieldDefinition | None = None  # add_field, with the rules that came with it
    rules: list[FieldRule] = []
    profile: str | None = None  # use_profile


class AssistCard(BaseModel):
    issues: int
    actions: list[AssistAction]
    template: str
    facts: dict[str, Any]


def step_one(rows: list[FlowRow]) -> AssistCard:
    """Companies whose identity row has a problem, each with an Edit button."""
    bad = [r for r in rows if r.problem]
    template = " ".join(f"{r.name}: {r.problem}." for r in bad) or "Every company matches one issuer."
    return AssistCard(
        issues=len(bad),
        actions=[AssistAction(kind="edit_company", label=f"Edit {r.name}", company_id=r.company_id) for r in bad],
        template=template, facts={"step": 1, "problems": [{"company": r.name, "problem": r.problem} for r in bad]})


def step_two(rows: list[FlowRow], files: list[FlowFile]) -> AssistCard:
    """Companies with no file in this flow get a Find documents button; scanned pages are named in the text."""
    real = [f for f in files if f.duplicate_of is None]
    have = {f.company_id for f in real}
    missing = [r for r in rows if r.company_id not in have]
    scanned = [f for f in real if f.scanned_pages]
    parts = [f"{r.name} has no document yet." for r in missing]
    parts += [f"{f.company_name}'s {f.filename} has {f.scanned_pages} scanned pages, so they will be read with OCR." for f in scanned]
    return AssistCard(
        issues=len(missing),
        actions=[AssistAction(kind="find_documents", label=f"Find documents for {r.name}", company_id=r.company_id) for r in missing],
        template=" ".join(parts) or f"I found {len(real)} documents for {len(rows)} companies.",
        facts={"step": 2, "documents": len(real), "companies": len(rows), "without_documents": [r.name for r in missing],
               "scanned": [{"file": f.filename, "pages": f.scanned_pages} for f in scanned]})


def is_quick_yes(field: dict) -> bool:
    """A score of at least 0.8 on the results row, exactly one citation and no `verifier_disagrees`."""
    reasons = [str(r) for r in field.get("review_reasons") or []]
    return (field.get("confidence") or 0) >= CONFIDENT and len(field.get("citations") or []) == 1 and "verifier_disagrees" not in reasons


def step_five(open_fields: list[dict], keys: list[str] | None = None) -> AssistCard:
    """The Review bar: how many of the open values only need a yes. The text is the template, never the model's.
    `keys` are the item keys of `open_fields`; those of the quick ones travel in `facts["keys"]`."""
    quick = [is_quick_yes(f) for f in open_fields]
    n = sum(quick)
    template = (f"{n} of the {len(open_fields)} open values only need a yes: high score, one passage, "
                "second model agrees. Want to go through those first?")
    return AssistCard(issues=n, actions=[], template=template, facts={
        "step": 5, "quick": n, "open": len(open_fields), "keys": [k for k, q in zip(keys or [], quick, strict=False) if q]})
