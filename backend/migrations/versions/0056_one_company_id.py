"""One company id, part 1 (ADR 0004): portfolio values, securities, document chunks and StewardIQ name a company by its registry id.

Every older key (`isin_US0378331005`) becomes the id of the company it names, and stays a `UNIVERSE` alias, so that old
links and files still find the company. A key of `legacy_companies` that no company has yet gets one, except cash, funds
and derivatives: those securities stay without a company. The registry's sector `Tech` becomes `Information Technology`
and its country codes become names; what it lacks is filled from `legacy_companies`.

Where two older keys name one company, a value both have is kept once. Of two different values for one field and day the
one of the older key counts; the other row stays and says so in its notes.

Stops before writing anything when a key names two companies. `legacy_companies` stays as `legacy_companies_backup`,
with the company and the securities of each row; an empty one is dropped. Idempotent. Imports nothing from `arp`.

The change journal follows, so that a merge or load recorded before can still be undone: its rows of `securities` name the
company of `company_uuid`, its rows of the old table belong to the backup table.

The downgrade restores the table, gives every security its key back and every other row one key of its company. The values
kept once stay so, and document chunks keep the registry id, under which most of them were stored before.

Revision ID: 0056_one_company_id
Revises: 0055_calculations
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

revision: str = "0056_one_company_id"
down_revision: str | Sequence[str] | None = "0055_calculations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COUNTRIES = {
    "AT": "Austria", "AU": "Australia", "BE": "Belgium", "BM": "Bermuda", "BR": "Brazil", "CA": "Canada", "CH": "Switzerland",
    "CL": "Chile", "CN": "China", "CZ": "Czech Republic", "DE": "Germany", "DK": "Denmark", "ES": "Spain", "FI": "Finland",
    "FR": "France", "GB": "United Kingdom", "GR": "Greece", "HK": "Hong Kong", "HU": "Hungary", "ID": "Indonesia",
    "IE": "Ireland", "IL": "Israel", "IN": "India", "IT": "Italy", "JP": "Japan", "KR": "South Korea", "KY": "Cayman Islands",
    "LU": "Luxembourg", "MX": "Mexico", "MY": "Malaysia", "NL": "Netherlands", "NO": "Norway", "NZ": "New Zealand",
    "PH": "Philippines", "PL": "Poland", "PT": "Portugal", "SA": "Saudi Arabia", "SE": "Sweden", "SG": "Singapore",
    "TH": "Thailand", "TR": "Turkey", "TW": "Taiwan", "US": "United States", "ZA": "South Africa",
}  # fmt: skip

_STEWARDSHIP_TABLES = ("stw_engagements", "stw_contacts", "stw_evidence_suggestions", "stw_events", "vote_meetings", "vote_documents")
_TRIGGER_ID = "left(encode(sha256(convert_to({0}, 'UTF8')), 'hex'), 16)"
_KEY = "upper(regexp_replace({0}, '\\s', '', 'g'))"  # how `company_identifiers` spells a UNIVERSE alias

# Every older key in use, with the company it names: by its alias, else by the company of its securities, else by its ISIN,
# else by the one company of the securities resolved to it.
_KEYS = f"""
CREATE TEMP TABLE older_keys ON COMMIT DROP AS
WITH used AS (
    SELECT company_id AS key FROM legacy_companies
    UNION SELECT company_id FROM securities WHERE company_id IS NOT NULL
    UNION SELECT company_id FROM security_resolutions WHERE company_id IS NOT NULL
    UNION SELECT company_id FROM portfolio_observations
    UNION SELECT company_id FROM portfolio_events WHERE company_id IS NOT NULL
    UNION SELECT company_id FROM document_chunks WHERE company_id IS NOT NULL
    UNION SELECT company_id FROM stw_companies
    UNION SELECT legacy_company_id FROM stw_client_exceptions WHERE legacy_company_id IS NOT NULL
    UNION SELECT substr(subject, 9) FROM value_chain_link_rules WHERE subject LIKE 'company:%'
), by_security AS (
    SELECT company_id AS key, array_agg(DISTINCT company_uuid) AS companies
    FROM securities WHERE company_id IS NOT NULL AND company_uuid IS NOT NULL GROUP BY company_id
), by_resolution AS (  -- an issuer id of the Security Master file
    SELECT r.company_id AS key, min(s.company_uuid::text)::uuid AS company_id FROM security_resolutions r JOIN securities s USING (security_id)
    WHERE NOT r.needs_review AND s.company_uuid IS NOT NULL GROUP BY r.company_id HAVING count(DISTINCT s.company_uuid) = 1
)
SELECT u.key, coalesce(a.company_id, own.id, s.companies[1], i.company_id, r.company_id) AS company_id, a.id AS age,
       CASE WHEN a.company_id IS NULL AND own.id IS NULL THEN cardinality(s.companies) > 1
            ELSE EXISTS (SELECT 1 FROM unnest(s.companies) c WHERE c <> coalesce(a.company_id, own.id)) END AS unclear
FROM used u
LEFT JOIN company_identifiers a ON a.scheme = 'UNIVERSE' AND a.valid_to IS NULL AND a.value = {_KEY.format('u.key')}
LEFT JOIN companies own ON own.id::text = lower(u.key)
LEFT JOIN by_security s ON s.key = u.key
LEFT JOIN company_identifiers i ON i.scheme = 'ISIN' AND i.valid_to IS NULL AND 'isin_' || i.value = u.key
LEFT JOIN by_resolution r ON r.key = u.key
"""

# A company for each remaining row of the old table that stands for one.
_NEW_COMPANIES = """
CREATE TEMP TABLE new_companies ON COMMIT DROP AS
SELECT k.key, gen_random_uuid() AS company_id, l.name, l.country, l.sector, l.isic_code
FROM older_keys k JOIN legacy_companies l ON l.company_id = k.key
WHERE k.company_id IS NULL AND NOT (
    EXISTS (SELECT 1 FROM securities s WHERE s.company_id = k.key)
    AND NOT EXISTS (SELECT 1 FROM securities s WHERE s.company_id = k.key AND s.asset_class NOT IN ('cash', 'fund', 'derivative')))
"""

# Rows of companies with several keys, the row that counts last: those of the older key after those of the younger.
_SAME_COMPANY = """
CREATE TEMP TABLE same_company ON COMMIT DROP AS
WITH many AS (SELECT company_id FROM older_keys WHERE company_id IS NOT NULL AND key IN (SELECT company_id FROM portfolio_observations)
              GROUP BY company_id HAVING count(*) > 1)
SELECT o.id, k.company_id, k.key, o.field_id, o.source, left(o.observed_at, 10) AS day, o.payload - 'company_id' AS said,
       o.payload->'value' AS value, dense_rank() OVER (PARTITION BY k.company_id ORDER BY k.age NULLS LAST, k.key) AS place
FROM portfolio_observations o JOIN older_keys k ON k.key = o.company_id JOIN many ON many.company_id = k.company_id
"""

_BY_COMPANY_UUID = "{0}->'company_uuid'"
_BY_SECURITY = "(SELECT min(l.company_id) FROM legacy_companies l WHERE l.securities @> ARRAY[{0}->>'security_id'])"


def _table_exists(name: str) -> bool:
    return bool(op.get_bind().scalar(sa.text("SELECT to_regclass(:name) IS NOT NULL"), {"name": name}))


def _run(*statements: str) -> None:
    for statement in statements:
        op.execute(sa.text(statement))


def upgrade() -> None:
    if context.is_offline_mode():  # a script of SQL has no rows to read
        return
    if not _table_exists("legacy_companies"):
        return
    op.execute(sa.text(_KEYS))
    unclear = op.get_bind().scalars(sa.text("SELECT key FROM older_keys WHERE unclear ORDER BY key")).all()
    if unclear:
        raise RuntimeError(f"{len(unclear)} older company ids name two companies, e.g. {', '.join(unclear[:5])}. Nothing was changed. "
                           "Merge these companies in the Data Hub, then run the upgrade again.")
    _registry()
    _run("ANALYZE older_keys")
    _observations()
    _other_rows()
    _run("CREATE TEMP TABLE new_ids ON COMMIT DROP AS SELECT key AS old, company_id::text AS new, company_id, age FROM older_keys"
         " WHERE company_id IS NOT NULL AND company_id::text <> key")
    _alerts()
    _stewardship()
    _old_table()
    _journal(_BY_COMPANY_UUID, "legacy_companies", "legacy_companies_backup")


def _registry() -> None:
    _run(
        _NEW_COMPANIES,
        "INSERT INTO companies (id, name, country, sector, isic_code) SELECT company_id, name, country, sector, isic_code FROM new_companies",
        "UPDATE older_keys k SET company_id = n.company_id FROM new_companies n WHERE n.key = k.key",
        f"""INSERT INTO company_identifiers (company_id, scheme, value)
            SELECT DISTINCT ON ({_KEY.format('key')}) company_id, 'UNIVERSE', {_KEY.format('key')}
            FROM older_keys WHERE company_id IS NOT NULL AND age IS NULL AND lower(key) <> company_id::text ORDER BY {_KEY.format('key')}, key
            ON CONFLICT DO NOTHING""",
        """UPDATE companies c SET country = coalesce(c.country, l.country), sector = coalesce(nullif(c.sector, 'Unknown'), l.sector, c.sector), isic_code = coalesce(c.isic_code, l.isic_code)
           FROM (SELECT DISTINCT ON (k.company_id) k.company_id, l.country, l.sector, l.isic_code
                 FROM older_keys k JOIN legacy_companies l ON l.company_id = k.key ORDER BY k.company_id, k.age NULLS LAST, k.key) l
           WHERE c.id = l.company_id AND (c.country IS NULL OR coalesce(c.sector, 'Unknown') = 'Unknown' OR c.isic_code IS NULL)""",
        "UPDATE companies SET sector = 'Information Technology' WHERE sector = 'Tech'",
    )
    codes = sa.text("UPDATE companies SET country = v.name FROM unnest(CAST(:codes AS text[]), CAST(:names AS text[])) AS v(code, name) WHERE country = v.code")
    op.get_bind().execute(codes, {"codes": list(_COUNTRIES), "names": list(_COUNTRIES.values())})


def _observations() -> None:
    _run(
        _SAME_COMPANY,
        "CREATE INDEX ON same_company (company_id, field_id, source, day)",
        """DELETE FROM portfolio_observations o USING same_company young, same_company old
           WHERE o.id = young.id AND old.company_id = young.company_id AND old.field_id = young.field_id AND old.source = young.source
             AND old.day = young.day AND old.said = young.said AND old.place < young.place""",
        "DELETE FROM same_company s WHERE NOT EXISTS (SELECT 1 FROM portfolio_observations o WHERE o.id = s.id)",
        """UPDATE portfolio_observations o SET payload = o.payload || jsonb_build_object('notes', concat_ws('; ', nullif(o.payload->>'notes', ''),
               'Value of the former id ' || young.key || '; the value of ' || young.counts || ' counts'))
           FROM (SELECT DISTINCT ON (young.id) young.id, young.key, old.key AS counts FROM same_company young JOIN same_company old
                 USING (company_id, field_id, source, day) WHERE old.place < young.place AND old.value IS DISTINCT FROM young.value
                 ORDER BY young.id, old.place) young
           WHERE o.id = young.id""",
        # the same ids, handed out so that the row that counts comes last; negative first, because ids are unique
        """CREATE TEMP TABLE new_place ON COMMIT DROP AS
           SELECT had.id, gets.id AS new_id
           FROM (SELECT id, row_number() OVER (ORDER BY company_id, field_id, place DESC, id) AS n, company_id FROM same_company) had
           JOIN (SELECT id, row_number() OVER (ORDER BY company_id, field_id, id) AS n FROM same_company) gets USING (n)""",
        "UPDATE portfolio_observations o SET id = -p.new_id FROM new_place p WHERE o.id = p.id",
        "UPDATE portfolio_observations SET id = -id WHERE id < 0",
        """UPDATE portfolio_observations o SET company_id = k.company_id::text, payload = o.payload || jsonb_build_object('company_id', k.company_id::text)
           FROM older_keys k WHERE k.key = o.company_id AND k.company_id::text <> k.key""",
    )


def _other_rows() -> None:
    _run(
        """UPDATE portfolio_events e SET company_id = k.company_id::text, payload = e.payload || jsonb_build_object('company_id', k.company_id::text)
           FROM older_keys k WHERE k.key = e.company_id AND k.company_id::text <> k.key""",
        "UPDATE document_chunks c SET company_id = k.company_id::text FROM older_keys k WHERE k.key = c.company_id AND k.company_id::text <> k.key",
        """UPDATE value_chain_link_rules r SET subject = 'company:' || k.company_id FROM (
               SELECT DISTINCT ON (company_id) key, company_id FROM older_keys JOIN value_chain_link_rules ON subject = 'company:' || key
               WHERE company_id IS NOT NULL ORDER BY company_id, age NULLS LAST, key) k
           WHERE r.subject = 'company:' || k.key AND k.company_id::text <> k.key""",
        """UPDATE security_resolutions r SET company_id = k.company_id::text, company_uuid = k.company_id
           FROM older_keys k WHERE k.key = r.company_id AND k.company_id IS NOT NULL""",
        "CREATE TEMP TABLE key_securities ON COMMIT DROP AS SELECT company_id AS key, array_agg(security_id ORDER BY security_id) AS ids"
        " FROM securities WHERE company_id IS NOT NULL GROUP BY company_id",
        "ALTER TABLE securities DROP CONSTRAINT IF EXISTS securities_company_id_fkey",
        """UPDATE securities s SET company_id = k.company_id::text, company_uuid = k.company_id
           FROM older_keys k WHERE k.key = s.company_id""",
        "UPDATE securities SET company_id = company_uuid::text WHERE company_id IS NULL AND company_uuid IS NOT NULL",
    )


def _alerts() -> None:
    """Portfolio alerts under the ids of `new_ids`, also in the text of a concentration alert, and the companies that alert rules
    and saved company groups name.
    Without it an open alert would be raised a second time."""
    _run(
        """UPDATE portfolio_events e SET payload = jsonb_set(e.payload, '{alert}', e.payload->'alert' || jsonb_build_object('company_id', n.new,
               'rationale', replace(e.payload#>>'{alert,rationale}', ': ' || n.old || ' = ', ': ' || n.new || ' = ')))
           FROM new_ids n WHERE e.stream = 'alert' AND n.old = e.payload#>>'{alert,company_id}'""",
        """UPDATE portfolio_events e SET payload = jsonb_set(e.payload, '{alert,scope_id}', to_jsonb(n.new))
           FROM new_ids n WHERE e.stream = 'alert' AND n.old = e.payload#>>'{alert,scope_id}'""",
        "UPDATE portfolio_events e SET scope_id = n.new FROM new_ids n WHERE e.stream = 'alert' AND n.old = e.scope_id",
        """UPDATE app_documents d SET payload = d.payload || jsonb_build_object('company_ids', (
               SELECT jsonb_agg(id ORDER BY place) FROM (
                   SELECT coalesce(n.new, c.id) AS id, min(place) AS place
                   FROM jsonb_array_elements_text(d.payload->'company_ids') WITH ORDINALITY AS c(id, place) LEFT JOIN new_ids n ON n.old = c.id GROUP BY 1) once))
           WHERE d.namespace = 'alert_rules' AND jsonb_array_length(d.payload->'company_ids') > 0""",
        """UPDATE app_documents d SET payload = jsonb_set(d.payload, '{versions}', (
               SELECT jsonb_agg(v || jsonb_build_object('members', (SELECT coalesce(jsonb_agg(DISTINCT coalesce(n.new, m)), '[]')
                                FROM jsonb_array_elements_text(v->'members') m LEFT JOIN new_ids n ON n.old = m)) ORDER BY place)
               FROM jsonb_array_elements(d.payload->'versions') WITH ORDINALITY AS a(v, place)))
           WHERE d.namespace = 'portfolio_groups' AND d.payload#>>'{versions,0,kind}' = 'companies'""",
    )


def _stewardship() -> None:
    """StewardIQ's companies, notes, selections and triggers under the ids of `new_ids`. A stewardship company that is linked
    to another registry company than its id names stays as it is."""
    _run(
        """CREATE TEMP TABLE moved ON COMMIT DROP AS SELECT c.*, n.new, n.age FROM stw_companies c JOIN new_ids n ON n.old = c.company_id
           WHERE c.company_uuid IS NULL OR c.company_uuid = n.company_id""",
        """INSERT INTO stw_companies (company_id, source, name, sector, created_at, updated_at, company_uuid)
           SELECT DISTINCT ON (m.new) m.new, m.source, m.name, m.sector, m.created_at, m.updated_at, n.company_id
           FROM moved m JOIN new_ids n ON n.old = m.company_id ORDER BY m.new, m.age NULLS LAST, m.company_id ON CONFLICT DO NOTHING""",
        *(f"UPDATE {table} t SET company_id = m.new FROM moved m WHERE m.company_id = t.company_id" for table in _STEWARDSHIP_TABLES),
        "DELETE FROM stw_companies c USING moved m WHERE m.company_id = c.company_id",
        """UPDATE stw_companies c SET external_id = m.external_id FROM (SELECT DISTINCT ON (new) new, external_id FROM moved
               WHERE external_id IS NOT NULL ORDER BY new, age NULLS LAST, company_id) m WHERE c.company_id = m.new AND c.external_id IS NULL""",
        "UPDATE stw_client_exceptions e SET legacy_company_id = n.new FROM new_ids n WHERE n.old = e.legacy_company_id",
        """UPDATE app_documents d SET payload = d.payload || jsonb_build_object('company_id', n.new)
           FROM new_ids n WHERE d.namespace = 'stewardship_drafts' AND n.old = d.payload->>'company_id'""",
        """UPDATE app_log_rows r SET body = r.body || jsonb_build_object('company_id', n.new)
           FROM new_ids n WHERE r.log = 'stewardship_notes' AND n.old = r.body->>'company_id'""",
        """UPDATE app_log_rows r SET body = r.body || jsonb_build_object('issuer_id', n.new)
           FROM new_ids n WHERE r.log IN ('stewardship_selection', 'stewardship_programmes') AND n.old = r.body->>'issuer_id'""",
        # a trigger's id is made of its company and rule (`trigger_store.trigger_id`), and decisions name it by that id
        f"""CREATE TEMP TABLE new_triggers ON COMMIT DROP AS
            SELECT DISTINCT {_TRIGGER_ID.format("n.old || '|' || (t->>'rule')")} AS old, {_TRIGGER_ID.format("n.new || '|' || (t->>'rule')")} AS new
            FROM app_log_rows r, jsonb_array_elements(r.body->'triggers') t JOIN new_ids n ON n.old = t->>'issuer_id'
            WHERE r.log = 'stewardship_triggers' AND r.body ? 'triggers'""",
        """UPDATE app_log_rows r SET body = r.body || jsonb_build_object('trigger_id', t.new)
           FROM new_triggers t WHERE r.log = 'stewardship_triggers' AND t.old = r.body->>'trigger_id'""",
        """UPDATE app_log_rows r SET body = jsonb_set(r.body, '{triggers}', (
               SELECT jsonb_agg(CASE WHEN n.new IS NULL THEN t ELSE t || jsonb_build_object('issuer_id', n.new) END ORDER BY place)
               FROM jsonb_array_elements(r.body->'triggers') WITH ORDINALITY AS a(t, place) LEFT JOIN new_ids n ON n.old = t->>'issuer_id'))
           WHERE r.log = 'stewardship_triggers' AND jsonb_array_length(r.body->'triggers') > 0""",
    )


def _old_table() -> None:
    if not op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM legacy_companies)")):
        op.drop_table("legacy_companies")
        return
    _run(
        "ALTER TABLE legacy_companies RENAME TO legacy_companies_backup",
        "ALTER TABLE legacy_companies_backup ADD COLUMN company_uuid uuid, ADD COLUMN securities text[]",
        "UPDATE legacy_companies_backup l SET company_uuid = k.company_id FROM older_keys k WHERE k.key = l.company_id",
        "UPDATE legacy_companies_backup l SET securities = s.ids FROM key_securities s WHERE s.key = l.company_id",
    )


def _journal(company_id: str, old_table: str, new_table: str) -> None:
    """`company_id`: SQL for the `company_id` of a journaled row of `securities`, `{0}`."""
    for row in ("old_row", "new_row"):
        _run(f"UPDATE change_journal j SET {row} = j.{row} || jsonb_build_object('company_id', {company_id.format('j.' + row)})"
             f" WHERE table_name = 'securities' AND {row} IS NOT NULL")
    _run(f"UPDATE change_journal SET table_name = '{new_table}' WHERE table_name = '{old_table}'")


def downgrade() -> None:
    if _table_exists("legacy_companies"):
        return
    if _table_exists("legacy_companies_backup"):
        _run("ALTER TABLE legacy_companies_backup RENAME TO legacy_companies")
    else:
        _run("""CREATE TABLE legacy_companies (company_id text PRIMARY KEY, name text NOT NULL, ticker text, website text, cik text, country text,
                sector text, isic_code text, nace_code text, nace_rev text, gics_code text, company_uuid uuid, securities text[])""",
             "SELECT arp_count_changes('legacy_companies')")
    _run(
        "CREATE TEMP TABLE older_keys ON COMMIT DROP AS SELECT DISTINCT ON (company_uuid) company_uuid::text AS id, company_id AS key"
        " FROM legacy_companies WHERE company_uuid IS NOT NULL ORDER BY company_uuid, company_id",
        "INSERT INTO legacy_companies (company_id, name, country, sector, isic_code, company_uuid)"
        " SELECT DISTINCT s.company_id, c.name, c.country, c.sector, c.isic_code, c.id FROM securities s JOIN companies c ON c.id::text = s.company_id"
        " WHERE s.company_id NOT IN (SELECT id FROM older_keys)",
        "UPDATE securities s SET company_id = l.company_id FROM (SELECT company_id, company_uuid, unnest(securities) AS security_id FROM legacy_companies) l"
        " WHERE l.security_id = s.security_id AND s.company_id IS NOT DISTINCT FROM l.company_uuid::text",
        "UPDATE securities s SET company_id = k.key FROM older_keys k WHERE k.id = s.company_id",
        "UPDATE security_resolutions r SET company_id = k.key FROM older_keys k WHERE k.id = r.company_id",
        "UPDATE portfolio_observations o SET company_id = k.key, payload = o.payload || jsonb_build_object('company_id', k.key) FROM older_keys k WHERE k.id = o.company_id",
        "UPDATE portfolio_events e SET company_id = k.key, payload = e.payload || jsonb_build_object('company_id', k.key) FROM older_keys k WHERE k.id = e.company_id",
        "UPDATE value_chain_link_rules r SET subject = 'company:' || k.key FROM older_keys k WHERE r.subject = 'company:' || k.id",
        "CREATE TEMP TABLE new_ids ON COMMIT DROP AS SELECT id AS old, key AS new, id::uuid AS company_id, 0 AS age FROM older_keys",
    )
    _alerts()
    _stewardship()
    _journal(_BY_SECURITY, "legacy_companies_backup", "legacy_companies")
    _run(
        "ALTER TABLE legacy_companies DROP COLUMN company_uuid, DROP COLUMN securities",
        "UPDATE securities SET company_id = NULL WHERE company_id NOT IN (SELECT company_id FROM legacy_companies)",
        "ALTER TABLE securities ADD CONSTRAINT securities_company_id_fkey FOREIGN KEY (company_id) REFERENCES legacy_companies (company_id)",
    )
