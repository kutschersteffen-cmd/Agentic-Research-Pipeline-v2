"""What breaks a rule now: the rows behind a count, with what a person needs to fix them."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from arp.domains.data_hub.ontology.check import pattern_of, violations_sql
from arp.domains.data_hub.ontology.rules import Rule
from arp.platform.semantic.ontology import EntityKind

HIT_CUT = 5000  # a list is cut here; `total` says how many there are
NUMBER_SCHEMES = "'ISIN', 'LEI', 'CIK', 'TICKER'"

# Portfolios and indices whose newest snapshot holds a company, by name (the companies a security belongs to: its own, or the
# one a person matched it to).
_HELD = """
held as materialized (
    select distinct c.company_id, coalesce(p.name, d.payload->>'name', h.portfolio_id) as name
    from (select kind, portfolio_id, max(as_of_date) as as_of_date from holdings group by kind, portfolio_id) latest
    join holdings h using (kind, portfolio_id, as_of_date)
    join securities s on s.security_id = h.security_id
    join lateral (select s.company_uuid as company_id union select r.company_uuid from security_resolutions r
                  where r.security_id = s.security_id) c on c.company_id is not null
    left join portfolios p on p.portfolio_id = h.portfolio_id and h.kind = 'portfolio'
    left join app_documents d on d.namespace = 'holders' and d.doc_key = h.kind || ':' || h.portfolio_id and d.payload->>'name' <> '')
"""

_COMPANIES = f"""
with v as ({{keys}}), {_HELD}
select c.id::text as key, coalesce(c.name, '') as name, c.country,
       (select i.value from company_identifiers i where i.company_id = c.id and i.valid_to is null
        and i.scheme in ({NUMBER_SCHEMES})
        order by array_position(array[{NUMBER_SCHEMES}], i.scheme::text), i.value limit 1) as number,
       coalesce((select array_agg(h.name order by lower(h.name), h.name) from held h where h.company_id = c.id), '{{}}') as held_in,
       (select coalesce(nullif(d.title, ''), d.doc_id) from documents d where d.company_id = c.id
        order by d.published_at desc nulls last, d.first_seen_at desc limit 1) as document,
       exists (select 1 from company_facts f where f.company_id = c.id and f.valid_to is null
               and f.field_id like 'theme:%') as theme_run
from companies c join v on v.ex = c.id::text
order by lower(c.name), c.id limit :cut"""

_FACTS = """
with v as ({keys})
select f.id::text as key, coalesce(c.name, '') as name, f.company_id::text as company_id,
       coalesce(fd.name, f.field_id) as field, f.period_end,
       case when f.field_id like 'theme:%' and f.value->>'verdict' is not null then f.value->>'verdict'
            else f.value #>> '{}' end as value,
       nullif(f.canonical_unit, '') as unit, f.status::text as status, o.run_id, r.run_type,
       cit.doc_id, cit.document, cit.page, cit.quote
from company_facts f join v on v.ex = f.id::text
join companies c on c.id = f.company_id
join field_observations o on o.id = f.observation_id
left join runs r on r.run_id = o.run_id
left join lateral (select name from field_definitions d where d.field_id = f.field_id
                   order by (d.released_at is not null) desc, d.version desc limit 1) fd on true
left join lateral (select coalesce(nullif(d.title, ''), ci.doc_id) as document, ci.doc_id, ci.page, ci.quote
                   from value_citations ci left join documents d on d.doc_id = ci.doc_id
                   where ci.observation_id = o.id order by ci.id limit 1) cit on true
order by lower(c.name), coalesce(fd.name, f.field_id), f.period_end desc nulls last, f.id limit :cut"""

_KEYS_ONLY = 'select ex as key from v order by ex collate "C" limit :cut'


def _known_from(row: dict) -> dict | None:
    if row["document"] is not None:
        return {"kind": "document", "title": row["document"]}
    return {"kind": "theme_run"} if row["theme_run"] else None


def _company_hit(row: dict) -> dict:
    return {"key": row["key"], "name": row["name"], "country": row["country"], "number": row["number"],
            "held_in": list(row["held_in"]), "known_from": _known_from(row)}


def _link_hit(row: dict) -> dict:
    relation, _, ends = row["key"].partition(" ")
    from_key, _, to_key = ends.partition(" -> ")
    return {"key": row["key"], "relation": relation, "from": from_key, "to": to_key}


def _rows(conn: Connection, sql: str, params: dict) -> list[dict]:
    return [dict(r._mapping) for r in conn.execute(text(sql), params)]


def hits_of(conn: Connection, rule: Rule, keys: tuple[str, ...], *, accepted: bool) -> tuple[int, list[dict]]:
    """(how many, the first `HIT_CUT`) of the rows that break `rule` and whose key is (`accepted`) or is not among `keys`."""
    test = "ex = any(cast(:keys as text[]))" if accepted else "not (ex = any(cast(:keys as text[])))"
    keys_sql = f"select ex from ({violations_sql(rule)}) w where {test}"
    params = {**pattern_of(rule), "keys": list(keys), "cut": HIT_CUT}
    total = conn.execute(text(f"select count(*) from ({keys_sql}) k"), params).scalar_one()
    if not total:
        return 0, []
    if rule.kind == EntityKind.COMPANY:
        return total, [_company_hit(r) for r in _rows(conn, _COMPANIES.replace("{keys}", keys_sql), params)]
    if rule.kind == EntityKind.FACT:
        return total, [_fact_hit(r) for r in _rows(conn, _FACTS.replace("{keys}", keys_sql), params)]
    keys_only = _rows(conn, f"with v as ({keys_sql}) {_KEYS_ONLY}", params)
    return total, [_link_hit(r) for r in keys_only] if rule.kind is None else keys_only


def _fact_hit(row: dict) -> dict[str, Any]:
    period = row["period_end"]
    return {**row, "period_end": period.isoformat() if period else None}
