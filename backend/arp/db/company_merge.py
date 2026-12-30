"""Moving a merged-away company's rows onto the survivor: `merge` calls `move_rows`."""

from __future__ import annotations

import json
from collections import Counter
from uuid import UUID

from sqlalchemy import Text as SqlText
from sqlalchemy import and_, cast, delete, exists, func, or_, select, text, update
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session, aliased

from arp.db.models import Company, CompanyClassification, CompanyIdentifier, CompanyRelation, IdScheme
from arp.db.observations import close_for_merge
from arp.db.postgres_models import Base

# Text columns that hold a company UUID as a string (no foreign key, so the ORM loop misses them).
TEXT_ID_COLUMNS = (
    ("document_chunks", "company_id"),
    ("portfolio_events", "company_id"),
    ("portfolio_observations", "company_id"),
    ("stw_events", "company_id"),
    ("desk_uploads", "saved_company_id"),
    ("desk_uploads", "detected_company_id"),
    ("ontology_action_logs", "company_id"),
)
# The same in rows whose `company_uuid` or `company_id` names the company too: moved, but not counted a second time.
SECOND_ID_COLUMNS = (
    ("securities", "company_id"),
    ("security_resolutions", "company_id"),
    ("stw_client_exceptions", "legacy_company_id"),
    ("portfolio_events", "scope_id"),
)
# (table, JSON column, condition) of the rows that also name the company inside a document.
JSON_COLUMNS = (
    ("portfolio_events", "payload", "true"),
    ("portfolio_observations", "payload", "company_id = :keep"),  # after its text column moved
    ("app_log_rows", "body", "log LIKE 'stewardship\\_%'"),
)
ENGAGEMENT_LISTS = "engagement_lists"
JSON_NAMESPACES = ("theme_tracking", ENGAGEMENT_LISTS, "engagement_expectations", "engagement_campaigns", "tracker_meetings",
                   "alert_rules", "portfolio_groups", "stewardship_drafts")  # app_documents namespaces whose payload names companies by UUID
_TRIGGER_ID = "left(encode(sha256(convert_to({} || '|' || (t->>'rule'), 'UTF8')), 'hex'), 16)"  # `trigger_store.trigger_id`


def merged_into(session: Session, company_id: UUID) -> UUID | None:
    """The company `company_id` was merged into, or None. A legacy alias that names its own company is not a merge."""
    survivor = session.scalar(select(CompanyIdentifier.company_id).where(
        CompanyIdentifier.scheme == str(IdScheme.MERGED_INTO), CompanyIdentifier.value == str(company_id).upper(),
        CompanyIdentifier.valid_to.is_(None), CompanyIdentifier.company_id != company_id))
    return survivor


def not_merged_away():
    """Filter for `Company`: no other company absorbed it."""
    alias = aliased(CompanyIdentifier)
    return ~exists().where(
        alias.scheme == str(IdScheme.MERGED_INTO), alias.valid_to.is_(None),
        alias.value == func.upper(cast(Company.id, SqlText)), alias.company_id != Company.id)


def refuse_unless_mergeable(session: Session, keep: UUID, drop: UUID) -> None:
    if keep == drop:
        raise ValueError("cannot merge a company into itself")
    # Both rows stay locked until the merge is written, so a second merge of either company waits and then sees it.
    session.execute(select(Company.id).where(Company.id.in_([keep, drop])).order_by(Company.id).with_for_update())
    for company_id in (keep, drop):
        if session.get(Company, company_id) is None:
            raise ValueError(f"unknown company {company_id}")
        if survivor := merged_into(session, company_id):
            raise ValueError(f"{company_id} was merged into {survivor}")


def _company_columns(session: Session) -> list[tuple[str, str]]:
    """(table, column) of every UUID foreign key to `companies.id` and every `company_uuid` uuid column."""
    pairs = {(t.name, fk.parent.name) for t in Base.metadata.sorted_tables for fk in t.foreign_keys
             if fk.column.table.name == "companies" and fk.column.name == "id"}
    pairs |= set(session.execute(text(
        "SELECT c.table_name, c.column_name FROM information_schema.columns c "
        "JOIN information_schema.tables t USING (table_schema, table_name) "
        "WHERE c.table_schema = current_schema() AND c.column_name = 'company_uuid' "
        "AND c.data_type = 'uuid' AND t.table_type = 'BASE TABLE'")).all())
    return sorted(pairs)


def _unique_keys(session: Session, table: str, column: str) -> list[list[str]]:
    """Column lists of the primary key, unique constraints and non-partial unique indexes of `table` that include `column`."""
    insp = sa_inspect(session.connection())
    keys = [insp.get_pk_constraint(table)["constrained_columns"]]
    keys += [u["column_names"] for u in insp.get_unique_constraints(table)]
    keys += [i["column_names"] for i in insp.get_indexes(table)
             if i.get("unique") and not i.get("dialect_options", {}).get("postgresql_where")]
    return [k for k in keys if column in k]


def _delete_colliding(session: Session, table: str, column: str, keep: UUID, drop: UUID) -> int:
    """Deletes `drop`'s rows that would duplicate one of `keep`'s once re-pointed (the kept company's row wins)."""
    deleted = 0
    for key in _unique_keys(session, table, column):
        same = "".join(f' AND d."{c}" IS NOT DISTINCT FROM k."{c}"' for c in key if c != column)
        deleted += session.execute(
            text(f'DELETE FROM "{table}" d USING "{table}" k WHERE d."{column}" = :drop AND k."{column}" = :keep{same}'),
            {"keep": keep, "drop": drop}).rowcount
    return deleted


def _move_text_ids(session: Session, keep: UUID, drop: UUID) -> Counter:
    moved: Counter = Counter()
    spellings = [str(drop), str(drop).upper()]
    for table, column in (*TEXT_ID_COLUMNS, *SECOND_ID_COLUMNS):
        n = session.execute(text(f'UPDATE "{table}" SET "{column}" = :keep WHERE "{column}" = ANY(:old)'),
                            {"keep": str(keep), "old": spellings}).rowcount
        if n and (table, column) in TEXT_ID_COLUMNS:
            moved[f"{table}.{column}"] = n
    _move_stewardship_company(session, str(keep), str(drop))
    _move_decisions(session, str(keep), str(drop))
    _move_link_rule(session, str(keep), str(drop))
    _join_list_entries(session, str(keep), str(drop))
    _leave_out_of_lists(session, str(keep), str(drop))
    for table, column, condition in JSON_COLUMNS:
        session.execute(text(f"""UPDATE "{table}" SET "{column}" = replace("{column}"::text, :old, :keep)::jsonb
                                 WHERE {condition} AND position(:old in "{column}"::text) > 0"""), {"keep": str(keep), "old": str(drop)})
    for namespace in JSON_NAMESPACES:
        n = session.execute(
            text("UPDATE app_documents SET payload = replace(payload::text, :old, :keep)::jsonb "
                 "WHERE namespace = :ns AND position(:old in payload::text) > 0"),
            {"keep": str(keep), "old": str(drop), "ns": namespace}).rowcount
        if n:
            moved[f"app_documents.payload[{namespace}]"] = n
    return moved


def _move_stewardship_company(session: Session, keep: str, drop: str) -> None:
    """The stewardship company stored under `drop`'s id becomes `keep`'s, or its rows join the one `keep` has."""
    names = {"keep": keep, "drop": drop}
    external_id = session.scalar(text("SELECT external_id FROM stw_companies WHERE company_id = :drop"), names)
    session.execute(text("""
        INSERT INTO stw_companies SELECT (jsonb_populate_record(c, jsonb_build_object('company_id', CAST(:keep AS text), 'external_id', NULL))).*
        FROM stw_companies c WHERE company_id = :drop ON CONFLICT DO NOTHING"""), names)
    children = [(t.name, fk.parent.name) for t in Base.metadata.sorted_tables for fk in t.foreign_keys if fk.column.table.name == "stw_companies"]
    for table, column in children:
        session.execute(text(f'UPDATE "{table}" SET "{column}" = :keep WHERE "{column}" = :drop'), names)
    session.execute(text("DELETE FROM stw_companies WHERE company_id = :drop"), names)
    if external_id:  # unique, so only once the other row is gone
        session.execute(text("UPDATE stw_companies SET external_id = :external_id WHERE company_id = :keep AND external_id IS NULL"), names | {"external_id": external_id})


def _move_decisions(session: Session, keep: str, drop: str) -> None:
    """A decision names its stewardship trigger by an id made of company and rule, so it gets the id `keep`'s trigger has."""
    session.execute(text(f"""
        UPDATE app_log_rows r SET body = r.body || jsonb_build_object('trigger_id', ids.new) FROM (
            SELECT DISTINCT {_TRIGGER_ID.format("CAST(:drop AS text)")} AS old, {_TRIGGER_ID.format("CAST(:keep AS text)")} AS new
            FROM app_log_rows, jsonb_array_elements(body->'triggers') t WHERE log = 'stewardship_triggers' AND t->>'issuer_id' = :drop) ids
        WHERE r.log = 'stewardship_triggers' AND r.body->>'trigger_id' = ids.old"""), {"keep": keep, "drop": drop})


def _move_link_rule(session: Session, keep: str, drop: str) -> None:
    names = {"keep": f"company:{keep}", "drop": f"company:{drop}"}
    session.execute(text("DELETE FROM value_chain_link_rules WHERE subject = :drop AND EXISTS (SELECT 1 FROM value_chain_link_rules WHERE subject = :keep)"), names)
    session.execute(text("UPDATE value_chain_link_rules SET subject = :keep WHERE subject = :drop"), names)


def _leave_out_of_lists(session: Session, keep: str, drop: str) -> None:
    """Where an alert rule or a version of a company group names both companies, only `keep` stays."""
    rows = session.execute(text("""SELECT namespace, doc_key, payload FROM app_documents WHERE namespace IN ('alert_rules', 'portfolio_groups')
        AND position(:keep in payload::text) > 0 AND position(:drop in payload::text) > 0 FOR UPDATE"""), {"keep": keep, "drop": drop})
    for namespace, key, payload in rows.all():
        for ids in [payload.get("company_ids") or [], *(v["members"] for v in payload.get("versions") or [])]:
            if keep in ids and drop in ids:
                ids.remove(drop)
        session.execute(text("UPDATE app_documents SET payload = CAST(:payload AS jsonb) WHERE namespace = :ns AND doc_key = :key"),
                        {"payload": json.dumps(payload), "ns": namespace, "key": key})


def _join_list_entries(session: Session, keep: str, drop: str) -> None:
    """Where an engagement list names both companies, `keep`'s entry stays and takes the themes only `drop` had."""
    rows = session.execute(text("SELECT doc_key, payload FROM app_documents WHERE namespace = :ns FOR UPDATE"), {"ns": ENGAGEMENT_LISTS})
    for key, payload in rows.all():
        entries = {e["company_uuid"]: e for e in payload["entries"]}
        if keep not in entries or drop not in entries:
            continue
        kept, gone = entries[keep], entries.pop(drop)
        kept["themes"] = list(dict.fromkeys(kept["themes"] + gone["themes"]))
        kept["individual_theme"] = kept.get("individual_theme") or gone.get("individual_theme")
        session.execute(text("UPDATE app_documents SET payload = CAST(:payload AS jsonb) WHERE namespace = :ns AND doc_key = :key"),
                        {"payload": json.dumps({**payload, "entries": list(entries.values())}), "ns": ENGAGEMENT_LISTS, "key": key})


def _close_shared_classifications(session: Session, keep: UUID, drop: UUID) -> int:
    """Closes `drop`'s current classification when `keep` has the same (scheme, code) current, so the
    re-point does not leave two current rows (`uq_company_classifications_current`)."""
    kept = aliased(CompanyClassification)
    return session.execute(
        update(CompanyClassification)
        .where(
            CompanyClassification.company_id == drop, CompanyClassification.valid_to.is_(None),
            exists().where(
                kept.company_id == keep, kept.scheme == CompanyClassification.scheme,
                kept.code == CompanyClassification.code, kept.valid_to.is_(None),
            ),
        )
        .values(valid_to=func.current_date())
    ).rowcount


def move_rows(session: Session, keep: UUID, drop: UUID) -> Counter:
    """Re-points every row that names `drop` at `keep` and returns the row counts by `table.column`
    (`.closed` for facts and classifications closed in favour of the other company's). First removes what the
    re-point would turn into a duplicate: relations between the two, `drop`'s rows that collide on a unique key,
    shared classifications, shared current facts (the better-reviewed fact wins, `keep`'s on a tie)."""
    counts: Counter = Counter()
    session.execute(
        delete(CompanyRelation).where(
            or_(
                and_(CompanyRelation.subject_id == keep, CompanyRelation.object_id == drop),
                and_(CompanyRelation.subject_id == drop, CompanyRelation.object_id == keep),
            )
        )
    )
    counts["company_classifications.closed"] = _close_shared_classifications(session, keep, drop)
    counts["company_facts.closed"] = close_for_merge(session, keep, drop)
    for table, column in _company_columns(session):
        n = _delete_colliding(session, table, column, keep, drop)
        n += session.execute(text(f'UPDATE "{table}" SET "{column}" = :keep WHERE "{column}" = :drop'),
                             {"keep": keep, "drop": drop}).rowcount
        counts[f"{table}.{column}"] = n
    counts.update(_move_text_ids(session, keep, drop))
    return +counts  # drops the zero counts
