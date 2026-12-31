"""`arp ontology check`: count the stored rows that break a rule of the ontology. Reads only."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Connection, text

from arp.db.engine import get_engine
from arp.domains.data_hub.ontology.rules import RULES, Rule
from arp.platform.semantic.ontology import EntityKind
from arp.platform.semantic.ontology_storage import KINDS, RELATIONS


@dataclass(frozen=True)
class RuleResult:
    """`of`: the rows the rule looked at (for `link_ends_exist`, the relation rows it reads); `count` of them break it."""

    rule: Rule
    count: int
    of: int
    examples: list[str]


def _key(alias: str, columns: tuple[str, ...], prefix: str = "") -> str:
    """The key of a thing as text: its columns joined by `/`."""
    return "concat_ws('/', " + ", ".join(f"{alias}.{prefix}{c}::text" for c in columns) + ")"


def _needed(kind: EntityKind, need: str) -> str:
    """A test, on the row `q` of the kind's query, that the attribute or relation `need` is there."""
    storage = KINDS[kind]
    if need in storage.attributes:
        return f"q.{need} is not null"
    entries = [s.sql for (relation, from_kind, _to), s in RELATIONS.items()
               if relation.value == need and from_kind == kind and s.sql]
    if not entries:
        raise ValueError(f"rule needs {need!r}, which {kind.value} neither has as attribute nor as relation")
    return " or ".join(
        f"exists (select 1 from ({sql}) r where " + " and ".join(f"r.from_{c} = q.{c}" for c in storage.key) + ")"
        for sql in entries)


def _readable_relations():
    """(relation, from storage, to storage, relation storage) of the entries whose three queries exist."""
    for (relation, from_kind, to_kind), storage in RELATIONS.items():
        from_storage, to_storage = KINDS[from_kind], KINDS[to_kind]
        if storage.sql and from_storage.sql and to_storage.sql:
            yield relation, from_storage, to_storage, storage


def _ends_sql() -> str:
    """One row per relation row with a missing end: `<RELATION> <from key> -> <to key>`."""
    parts = []
    for relation, from_storage, to_storage, storage in _readable_relations():
        missing = [
            f"not exists (select 1 from ({end.sql}) k where " + " and ".join(f"k.{c} = r.{side}_{c}" for c in end.key) + ")"
            for side, end in (("from", from_storage), ("to", to_storage))
        ]
        parts.append(f"select '{relation.value} ' || {_key('r', from_storage.key, 'from_')} || ' -> '"
                     f" || {_key('r', to_storage.key, 'to_')} as ex from ({storage.sql}) r where {' or '.join(missing)}")
    return " union all ".join(parts)


def _checked(rule: Rule) -> str:
    """A test, on the row `q` of the rule's kind, that the row is looked at: it has none of the attributes to skip."""
    return "not (" + " or ".join(f"q.{a} is not null" for a in rule.skip) + ")" if rule.skip else "true"


def violations_sql(rule: Rule) -> str:
    """A query for the keys of the rows that break `rule`, as `ex`. `:pattern` is bound for a `not_matching` rule."""
    if rule.kind is None:
        return _ends_sql()
    storage = KINDS[rule.kind]
    if rule.not_matching:
        broken = f"q.{rule.not_matching[0]} ~* :pattern"
    else:
        broken = "not (" + " or ".join(_needed(rule.kind, n) for n in rule.needs) + ")"
    return f"select {_key('q', storage.key)} as ex from ({storage.sql}) q where {_checked(rule)} and {broken}"


def pattern_of(rule: Rule) -> dict:
    return {"pattern": rule.not_matching[1]} if rule.not_matching else {}


def rows_checked(conn: Connection, rule: Rule) -> int:
    """How many rows the rule looks at."""
    if rule.kind is not None:
        return conn.execute(text(f"select count(*) from ({KINDS[rule.kind].sql}) q where {_checked(rule)}")).scalar_one()
    return sum(conn.execute(text(f"select count(*) from ({storage.sql}) r")).scalar_one()
               for *_, storage in _readable_relations())


def run_rule(conn: Connection, rule: Rule, examples: int = 5, accepted: tuple[str, ...] = ()) -> RuleResult:
    """`accepted`: keys that are not counted (the gaps a person accepted)."""
    sql = f"select ex from ({violations_sql(rule)}) v where not (ex = any(cast(:accepted as text[])))"
    params = {**pattern_of(rule), "accepted": list(accepted)}
    count = conn.execute(text(f"select count(*) from ({sql}) w"), params).scalar_one()
    of = rows_checked(conn, rule)
    if not count or not examples:
        return RuleResult(rule, count, of, [])
    rows = conn.execute(text(f'select ex from ({sql}) w order by ex collate "C" limit {int(examples)}'), params)
    return RuleResult(rule, count, of, [row[0] for row in rows])


def check_ontology(dsn: str, *, examples: int = 5, accepted: dict[str, tuple[str, ...]] | None = None,
                   on_rule: Callable[[int], None] | None = None) -> list[RuleResult]:
    """Every rule in order, each in its own read-only transaction. `accepted`: the keys of a rule (by rule id) that are not counted.
    `on_rule(n)` is called before the n-th rule (1 to 6), while no transaction is open: what it
    writes could otherwise wait for ever behind a migration that waits for the locks of this check."""
    results = []
    with get_engine(dsn).connect() as conn:
        for number, rule in enumerate(RULES, 1):
            if on_rule:
                on_rule(number)
            with conn.begin():
                conn.execute(text("set transaction read only"))
                results.append(run_rule(conn, rule, examples, (accepted or {}).get(rule.id, ())))
    return results
