"""`arp ontology check`: count the stored rows that break a rule of the ontology. Reads only."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text

from arp.db.engine import get_engine
from arp.domains.data_hub.ontology.rules import RULES, Rule
from arp.platform.semantic.ontology import EntityKind
from arp.platform.semantic.ontology_storage import KINDS, RELATIONS


@dataclass(frozen=True)
class RuleResult:
    rule: Rule
    count: int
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


def _ends_sql() -> str:
    """One row per relation row with a missing end: `<RELATION> <from key> -> <to key>`."""
    parts = []
    for (relation, from_kind, to_kind), storage in RELATIONS.items():
        from_storage, to_storage = KINDS[from_kind], KINDS[to_kind]
        if not (storage.sql and from_storage.sql and to_storage.sql):
            continue
        missing = [
            f"not exists (select 1 from ({end.sql}) k where " + " and ".join(f"k.{c} = r.{side}_{c}" for c in end.key) + ")"
            for side, end in (("from", from_storage), ("to", to_storage))
        ]
        parts.append(f"select '{relation.value} ' || {_key('r', from_storage.key, 'from_')} || ' -> '"
                     f" || {_key('r', to_storage.key, 'to_')} as ex from ({storage.sql}) r where {' or '.join(missing)}")
    return " union all ".join(parts)


def _violations_sql(rule: Rule) -> str:
    """A query for the keys of the rows that break `rule`, as `ex`."""
    if rule.kind is None:
        return _ends_sql()
    storage = KINDS[rule.kind]
    if rule.not_matching:
        attribute = rule.not_matching[0]
        broken = f"q.{attribute} ~* :pattern"
    else:
        broken = "not (" + " or ".join(_needed(rule.kind, n) for n in rule.needs) + ")"
    return f"select {_key('q', storage.key)} as ex from ({storage.sql}) q where {broken}"


def _run_rule(conn: Connection, rule: Rule, examples: int) -> RuleResult:
    sql = _violations_sql(rule)
    params = {"pattern": rule.not_matching[1]} if rule.not_matching else {}
    count = conn.execute(text(f"select count(*) from ({sql}) v"), params).scalar_one()
    if not count or not examples:
        return RuleResult(rule, count, [])
    rows = conn.execute(text(f'select ex from ({sql}) v order by ex collate "C" limit {int(examples)}'), params)
    return RuleResult(rule, count, [row[0] for row in rows])


def check_ontology(dsn: str, *, examples: int = 5) -> list[RuleResult]:
    """Every rule in order, in one read-only transaction."""
    with get_engine(dsn).connect() as conn:
        conn.execute(text("set transaction read only"))
        return [_run_rule(conn, rule, examples) for rule in RULES]
