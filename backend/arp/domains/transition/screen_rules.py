"""Screen rules of Design Studio (spec design-studio-redesign, slice 5): one catalog metric tested against a threshold,
used to filter company rows in Portfolio analytics. A rule is a `draft` until a second person ratifies it; a ratified
rule never changes and is never deleted. Pure functions: `screen_rule_store.py` reads and writes the documents."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from arp.core.auth import ROLE_RANK, Principal
from arp.domains.transition.store import Conflict, Forbidden


class ScreenRuleCreate(BaseModel):
    name: str
    metric_id: str
    comparator: Literal["gt", "gte", "lt", "lte"]
    threshold: Annotated[float, Field(strict=True)]

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, name: str) -> str:
        if not name.strip():
            raise ValueError("name must not be blank")
        return name.strip()


class ScreenRule(ScreenRuleCreate):
    rule_id: str
    status: Literal["draft", "ratified"]
    author: str
    created_at: str
    ratified_by: str | None
    ratified_at: str | None


class ScreenRuleList(BaseModel):
    rules: list[ScreenRule]


def start(new: ScreenRuleCreate, user: Principal) -> dict:
    return {**new.model_dump(), "rule_id": f"srule_{uuid.uuid4().hex[:12]}", "status": "draft", "author": user.user_id,
            "created_at": datetime.now(UTC).isoformat(timespec="microseconds"), "ratified_by": None, "ratified_at": None}


def ratify(doc: dict, user: Principal) -> dict:
    """Four eyes: an approver who is not the author."""
    if ROLE_RANK[user.role] < ROLE_RANK["approver"]:
        raise Forbidden("Only an approver can ratify.")
    if doc["author"] == user.user_id:
        raise Forbidden("A second person must ratify this rule.")
    if doc["status"] == "ratified":
        raise Conflict("Rule already ratified.")
    return {**doc, "status": "ratified", "ratified_by": user.user_id, "ratified_at": datetime.now(UTC).isoformat(timespec="microseconds")}


def deletable(doc: dict) -> bool:
    return doc["status"] == "draft"


def newest_first(docs: list[dict]) -> list[dict]:
    """`created_at` descending, ties by `rule_id`."""
    return sorted(sorted(docs, key=lambda d: d["rule_id"]), key=lambda d: d["created_at"], reverse=True)
