"""Clone companies (and everything keyed by them) until the DB holds `target` companies. usage: scale.py DSN TARGET"""
import sys

import psycopg

dsn, target = sys.argv[1], int(sys.argv[2])
c = psycopg.connect(dsn, autocommit=False)


def q(s, *a):
    return c.execute(s, a).fetchall()


def cols(t):
    return [r[0] for r in q("select column_name from information_schema.columns where table_name=%s order by ordinal_position", t)]


def ident(t):
    return q("select is_identity, column_default from information_schema.columns where table_name=%s and column_name='id'", t)


def clone(t, sub, where, i):
    cs = cols(t)
    idinfo = ident(t)
    exprs, names = [], []
    for col in cs:
        if col == "id" and idinfo and "id" not in sub:
            if idinfo[0][0] == "YES" or idinfo[0][1]:
                continue
            exprs.append(f"(select coalesce(max(id),0) from {t}) + row_number() over ()")
            names.append(col)
            continue
        names.append(col)
        exprs.append(sub.get(col, col).replace("{i}", str(i)))
    sql = f"insert into {t} ({', '.join(names)}) select {', '.join(exprs)} from {t} where {where}"
    return c.execute(sql).rowcount


n0 = q("select count(*) from companies")[0][0]
base = [r[0] for r in q("select distinct company_uuid from securities s where company_uuid is not null and company_id not like '%%~s%%' order by 1")]
i = 0
while True:
    have = q("select count(*) from companies")[0][0]
    if have >= target:
        break
    i += 1
    take = base[: target - have]
    c.execute("create temp table if not exists pick (u uuid primary key)")
    c.execute("truncate pick")
    with c.cursor().copy("copy pick (u) from stdin") as cp:
        for u in take:
            cp.write_row((u,))
    U = "md5(company_id::text||'s{i}')::uuid"
    sec_where = "company_uuid in (select u from pick) and security_id not like '%~s%'"
    L = "company_id||'~s{i}'"
    out = {}
    out["companies"] = clone("companies", {"id": "md5(id::text||'s{i}')::uuid", "name": "name||' S{i}'"}, "id in (select u from pick)", i)
    out["legacy_companies"] = clone("legacy_companies", {"company_id": L, "name": "name||' S{i}'", "ticker": "ticker||'{i}'"},
        "company_id in (select company_id from securities where " + sec_where + ")", i)
    out["securities"] = clone("securities", {"security_id": "security_id||'~s{i}'", "isin": "isin||'~s{i}'", "company_id": L,
        "company_uuid": "md5(company_uuid::text||'s{i}')::uuid"}, sec_where, i)
    out["company_identifiers"] = clone("company_identifiers", {"company_id": U, "value": "value||'~s{i}'"}, "company_id in (select u from pick) and valid_to is null", i)
    out["company_classifications"] = clone("company_classifications", {"company_id": U}, "company_id in (select u from pick)", i)
    out["holdings"] = clone("holdings", {"security_id": "security_id||'~s{i}'", "isin": "isin||'~s{i}'", "company_id": U,
        "issuer_key": "case when issuer_key is null then null else issuer_key||'~s{i}' end"},
        "company_id in (select u from pick) and security_id in (select security_id from securities where " + sec_where + ")", i)
    out["portfolio_observations"] = clone("portfolio_observations", {"company_id": L},
        "company_id in (select company_id from securities where " + sec_where + ")", i)
    out["vote_meetings"] = clone("vote_meetings", {"meeting_id": "meeting_id||'~s{i}'", "external_id": "external_id||'~s{i}'",
        "company_uuid": "md5(company_uuid::text||'s{i}')::uuid", "company_id": "case when company_id is null then null else company_id||'~s{i}' end"},
        "company_uuid in (select u from pick)", i)
    out["vote_items"] = clone("vote_items", {"item_id": "item_id||'~s{i}'", "external_id": "external_id||'~s{i}'", "meeting_id": "meeting_id||'~s{i}'",
        "company_uuid": "md5(company_uuid::text||'s{i}')::uuid"}, "company_uuid in (select u from pick) and meeting_id in (select meeting_id from vote_meetings where company_uuid in (select u from pick))", i)
    out["vote_decisions"] = clone("vote_decisions", {"decision_id": "decision_id||'~s{i}'", "external_id": "external_id||'~s{i}'", "item_id": "item_id||'~s{i}'",
        "company_uuid": "md5(company_uuid::text||'s{i}')::uuid"}, "company_uuid in (select u from pick) and item_id in (select item_id from vote_items where company_uuid in (select u from pick) and item_id not like '%~s%')", i)
    c.commit()
    print("round", i, out, flush=True)
print("companies", n0, "->", q("select count(*) from companies")[0][0])
c.execute("analyze")
c.commit()
