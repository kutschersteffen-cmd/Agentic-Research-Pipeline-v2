"""Skills: reviewed text files that give a turn instructions and narrow what it may use (spec agent-skills).

One folder per skill, `<id>/SKILL.md`: a front matter block of `key: value` lines between two `---` lines, then the
instructions. `wire()` loads them once; a bad file stops the app from starting.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from arp.platform.agent.catalog import catalog
from arp.platform.semantic.trust import _FLOOR_DEPTH

SKILLS_DIR = Path(__file__).parent
ROUTE_ORDER = ("read", "code", "documents", "plan")  # the routes a skill may list, in the order the prompt shows them
ID = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
MAX_DESCRIPTION, MAX_BODY = 200, 4000
MAX_TRIGGERS, MAX_TRIGGER_CHARS = 10, 80
FIELDS = ("name", "description", "routes", "capabilities")


@dataclass(frozen=True)
class Skill:
    id: str
    description: str
    routes: list[str]
    capabilities: list[str]
    instructions: str
    triggers: tuple[str, ...] = ()
    advisory: bool = False  # matched from the question, not picked: it adds its instructions and limits nothing
    min_trust_floor: str | None = None
    required_metrics: tuple[str, ...] = ()
    target_agents: tuple[str, ...] = ()
    output_contract: str | None = None

    def prompt_block(self) -> str:
        return f"\n\nSkill {self.id}:\n{self.instructions}"

    def effective_trust_floor(self, caller_floor: str) -> str:
        """A skill may tighten the epistemic trust floor (lower depth = stricter, e.g. `published`), never loosen it."""
        if not self.min_trust_floor or self.min_trust_floor not in _FLOOR_DEPTH:
            return caller_floor
        if caller_floor not in _FLOOR_DEPTH:
            return self.min_trust_floor
        if _FLOOR_DEPTH[self.min_trust_floor] < _FLOOR_DEPTH[caller_floor]:
            return self.min_trust_floor
        return caller_floor

    def refusal(self, route: str, capability: str | None) -> str | None:
        """Why this skill does not allow the routed turn, or None."""
        if self.advisory:
            return None
        if route not in self.routes:
            return f"route {route} is not allowed by skill {self.id}"
        if route == "read" and capability not in self.capabilities:
            return f"{capability} is not allowed by skill {self.id}"
        return None

    @property
    def limited_capabilities(self) -> list[str] | None:
        """The capabilities a turn under this skill may use, or None for all."""
        return None if self.advisory else list(self.capabilities)


def _split(text: str) -> tuple[dict[str, str], str]:
    """The front matter's fields and the body; ValueError with the problem."""
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("no front matter")
    end = lines.index("---", 1)
    fields: dict[str, str] = {}
    for number, line in enumerate(lines[1:end], start=2):
        if ": " not in line:
            raise ValueError(f"bad line {number}")
        key, value = line.split(": ", 1)
        fields[key] = value.strip()
    return fields, "\n".join(lines[end + 1:]).strip()


def _csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _parse_triggers(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    items = _csv(raw)
    if len(items) > MAX_TRIGGERS:
        raise ValueError(f"triggers has {len(items)} entries, max {MAX_TRIGGERS}")
    for item in items:
        if len(item) > MAX_TRIGGER_CHARS:
            raise ValueError(f"trigger {item!r} is {len(item)} chars, max {MAX_TRIGGER_CHARS}")
    return tuple(items)


def _is_read_or_plan_step(cap) -> bool:
    return (cap.effect == "read" and cap.lane in ("sandbox", "router")) or (cap.effect == "run" and cap.lane == "plan")


def _check_capabilities(ids: list[str]) -> None:
    known = {c.id: c for c in catalog()}
    for cap_id in ids:
        if cap_id not in known:
            raise ValueError(f"unknown capability {cap_id}")
        if not _is_read_or_plan_step(known[cap_id]):
            raise ValueError(f"capability {cap_id} is not a read or plan step")


def _load(path: Path) -> Skill:
    fields, body = _split(path.read_text(encoding="utf-8"))
    for field in FIELDS:
        if not fields.get(field):
            raise ValueError(f"missing field {field}")
    if len(fields["description"]) > MAX_DESCRIPTION:
        raise ValueError(f"description is {len(fields['description'])} chars, max {MAX_DESCRIPTION}")
    folder = path.parent.name
    if not ID.match(folder):
        raise ValueError(f"bad id {folder}")
    if fields["name"] != folder:
        raise ValueError(f"name {fields['name']} does not match folder {folder}")
    routes, capabilities = _csv(fields["routes"]), _csv(fields["capabilities"])
    for route in routes:
        if route not in ROUTE_ORDER:
            raise ValueError(f"unknown route {route}")
    _check_capabilities(capabilities)
    triggers = _parse_triggers(fields.get("triggers"))
    min_floor = fields.get("min_trust_floor") or None
    if min_floor is not None and min_floor not in _FLOOR_DEPTH:
        raise ValueError(f"unknown min_trust_floor {min_floor}")
    required_metrics = tuple(_csv(fields["required_metrics"])) if fields.get("required_metrics") else ()
    target_agents = tuple(_csv(fields["target_agents"])) if fields.get("target_agents") else ()
    output_contract = fields.get("output_contract") or None
    if not body:
        raise ValueError("body is empty")
    if len(body) > MAX_BODY:
        raise ValueError(f"body is {len(body)} chars, max {MAX_BODY}")
    return Skill(
        folder, fields["description"], routes, capabilities, body, triggers,
        min_trust_floor=min_floor,
        required_metrics=required_metrics,
        target_agents=target_agents,
        output_contract=output_contract,
    )


def load_skills(folder: Path = SKILLS_DIR) -> list[Skill]:
    """Every `<id>/SKILL.md` under `folder`, sorted by id. The first problem raises
    `ValueError("skill <file path>: <problem>")`."""
    skills = []
    for path in sorted(folder.glob("*/SKILL.md")):
        try:
            skills.append(_load(path))
        except ValueError as exc:
            raise ValueError(f"skill {path}: {exc}") from exc
    return skills


_SKILLS: list[Skill] = []


def set_skills(skills: list[Skill]) -> None:
    _SKILLS[:] = skills


def skills() -> list[Skill]:
    """The loaded skills; empty until `wire()` has run."""
    return list(_SKILLS)


def match_skill(question: str, available: Sequence[Skill] | None = None) -> Skill | None:
    """Deterministic progressive-disclosure matcher: returns at most one skill whose trigger phrases appear in
    `question` as whole words (case-insensitive: "VOICE" is not in "invoice"). Most matched triggers win, then
    longest matched phrase, then skill id."""
    text = question.casefold()
    pool = skills() if available is None else available
    best: tuple[tuple[int, int, str], Skill] | None = None
    for skill in pool:
        hits = [t for t in skill.triggers if re.search(rf"(?<!\w){re.escape(t.casefold())}(?!\w)", text)]
        if not hits:
            continue
        score = (len(hits), max(len(h) for h in hits), skill.id)
        if best is None or (score[:2] > best[0][:2]) or (score[:2] == best[0][:2] and score[2] < best[0][2]):
            best = (score, skill)
    return best[1] if best is not None else None
