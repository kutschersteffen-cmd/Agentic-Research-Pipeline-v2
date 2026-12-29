"""Pure authentication identity primitives shared across domains and entrypoints."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal, get_args

from pydantic import BaseModel, Field

ROLE_RANK: dict[str, int] = {"viewer": 0, "analyst": 1, "approver": 2}
Grant = Literal["snapshot_reader", "holdings_reader"]
GRANTS: tuple[str, ...] = get_args(Grant)


class Principal(BaseModel):
    user_id: str
    name: str
    role: Literal["viewer", "analyst", "approver"]
    roles: list[Grant] = Field(default_factory=list)  # grants beyond the role rank; a typo fails at load
    # D15 (spec agent-semantic-layer-ontology): vendor seat-licence filter over DataSource.slug, None = unrestricted;
    # and an optional information-barrier wall label.
    entitled_sources: list[str] | None = None
    wall_id: str | None = None
    # Only the dev sign-in without a token sets it: one person works alone there and may approve their own work.
    approves_own: bool = False


def person_key(user_id: str | None) -> str:
    """The form in which two user ids are compared: without case and outer spaces."""
    return (user_id or "").strip().lower()


def is_author(user_id: str | None, authors: Iterable[str | None]) -> bool:
    """Whether this person is one of the authors; an author nobody recorded is nobody."""
    key = person_key(user_id)
    return bool(key) and key in {person_key(author) for author in authors}


def needs_second_person(user_id: str | None, authors: Iterable[str | None], approves_own: bool = False) -> bool:
    """The four-eyes rule, for every approval in the app: whoever wrote something does not approve it. The caller says so
    in its own words. `approves_own`: see `Principal`."""
    return not approves_own and is_author(user_id, authors)
