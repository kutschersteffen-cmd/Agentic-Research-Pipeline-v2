"""The page Data Checks: the state of the six rules, what breaks one, and the gaps a person accepted."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import Connection, text

from arp.core.errors import ClientInputError
from arp.db.engine import get_engine
from arp.domains.data_hub.checks import store
from arp.domains.data_hub.checks.hits import hits_of
from arp.domains.data_hub.ontology.check import pattern_of, rows_checked, run_rule, violations_sql
from arp.domains.data_hub.ontology.export import ontology_size
from arp.domains.data_hub.ontology.rules import RULES, RULES_BY_ID, Rule

MAX_REASON = 500


class UnknownRule(ClientInputError):
    status_code = 404


class NotAGap(ClientInputError):
    status_code = 422


class NotAnOpenGap(ClientInputError):
    status_code = 404


class NotAccepted(ClientInputError):
    status_code = 404


class RuleEntry(BaseModel):
    """`of` rows were looked at and `count` of them break the rule; `before` is `count` in the result before the last one."""

    id: str
    title: str
    counted: str
    why: str
    level: Literal["error", "gap"]
    of: int | None
    count: int | None
    before: int | None


class Checking(BaseModel):
    rule: int  # 0 while the job is queued, else the number (1 to 6) of the rule it is at


class Last(BaseModel):
    at: str
    took_s: int


class ModelSize(BaseModel):
    kinds: int
    relations: int
    rules: int


class ChecksState(BaseModel):
    checking: Checking | None
    failed: bool
    last: Last | None
    errors: int
    rules: list[RuleEntry]
    model: ModelSize


class RulePage(BaseModel):
    rule: RuleEntry
    total: int
    hits: list[dict[str, Any]]
    accepted: list[dict[str, Any]]


def rule_of(rule_id: str) -> Rule:
    if rule_id not in RULES_BY_ID:
        raise UnknownRule("Unknown rule.")
    return RULES_BY_ID[rule_id]


def _read_only(dsn: str) -> Connection:
    conn = get_engine(dsn).connect()
    conn.execute(text("set transaction read only"))
    return conn


def _entry(rule: Rule, stored: dict | None, now: tuple[int, int] | None) -> RuleEntry:
    """`now`: (of, count) counted now, for a gap; else they come from the last result."""
    last, before = (stored or {}).get("last"), (stored or {}).get("before")
    counted = now or ((last["rules"][rule.id]["of"], last["rules"][rule.id]["count"]) if last else (None, None))
    return RuleEntry(
        id=rule.id, title=rule.title, counted=rule.counted, why=rule.why, level="error" if rule.level == "violation" else "gap",
        of=counted[0], count=counted[1], before=before["rules"][rule.id]["count"] if before else None)


def _jobs(dsn: str) -> tuple[Checking | None, bool]:
    """(the check that is queued or running, whether the newest one ended without a result)."""
    with get_engine(dsn).connect() as conn:
        newest = conn.execute(text("select id, status from jobs where kind = 'data_check' order by id desc limit 1")).first()
    if newest is None:
        return None, False
    if newest.status in ("queued", "running"):
        progress = store.read_progress(dsn) or {}
        at = progress["rule"] if progress.get("job_id") == newest.id else 1
        return Checking(rule=0 if newest.status == "queued" else at), False
    return None, newest.status in ("failed", "cancelled")


def read_state(dsn: str) -> ChecksState:
    stored = store.read_result(dsn)
    accepted = {rule.id: tuple(store.accepted_gaps(dsn, rule.id)) for rule in RULES if rule.level == "warning"}  # before the transaction
    with _read_only(dsn) as conn:
        fresh = {rule.id: run_rule(conn, rule, 0, accepted[rule.id]) for rule in RULES if rule.id in accepted}
    rules = [_entry(rule, stored, (fresh[rule.id].of, fresh[rule.id].count) if rule.id in fresh else None) for rule in RULES]
    checking, failed = _jobs(dsn)
    last = stored["last"] if stored else None
    kinds, relations = ontology_size()
    return ChecksState(
        checking=checking, failed=failed, last=Last(at=last["at"], took_s=last["took_s"]) if last else None,
        errors=sum(r.count or 0 for r in rules if r.level == "error"), rules=rules,
        model=ModelSize(kinds=kinds, relations=relations, rules=len(RULES)))


def read_rule(dsn: str, rule_id: str) -> RulePage:
    rule = rule_of(rule_id)
    accepted = store.accepted_gaps(dsn, rule.id) if rule.level == "warning" else {}
    with _read_only(dsn) as conn:
        total, hits = hits_of(conn, rule, tuple(accepted), accepted=False)
        _, shown = hits_of(conn, rule, tuple(accepted), accepted=True) if accepted else (0, [])
        of = rows_checked(conn, rule)
    return RulePage(
        rule=_entry(rule, store.read_result(dsn), (of, total)), total=total, hits=hits,
        accepted=[{**hit, **accepted[hit["key"]]} for hit in shown])


def accept(dsn: str, rule_id: str, key: str, reason: str, by: str) -> dict:
    """A person accepts a gap that is open now, with a reason."""
    rule = rule_of(rule_id)
    if rule.level != "warning":
        raise NotAGap("Only gaps can be accepted.")
    reason = reason.strip()
    if not reason:
        raise NotAGap("Give a reason.")
    if len(reason) > MAX_REASON:
        raise NotAGap(f"The reason may have at most {MAX_REASON} characters.")
    taken = tuple(store.accepted_gaps(dsn, rule.id))
    with _read_only(dsn) as conn:
        is_open = conn.execute(
            text(f"select exists (select 1 from ({violations_sql(rule)}) w where ex = :key and not (ex = any(cast(:taken as text[]))))"),
            {**pattern_of(rule), "key": key, "taken": list(taken)}).scalar_one()
    if not is_open:
        raise NotAnOpenGap("This is not an open gap.")
    return {"key": key, **store.accept_gap(dsn, rule.id, key, reason, by)}


def reopen(dsn: str, rule_id: str, key: str) -> None:
    if not store.reopen_gap(dsn, rule_of(rule_id).id, key):
        raise NotAccepted("This gap is not accepted.")
