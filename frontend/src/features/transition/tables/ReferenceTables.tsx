import "./tables.css";
import { useQuery } from "@tanstack/react-query";
import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";
import { ScreenHead } from "../../../components/ScreenHead";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import { TableEditor } from "./TableEditor";
import { tableHref, tableQuery, tablesQuery } from "./tables";

function OpenTable({ id, canEdit }: { id: string; canEdit: boolean }) {
  const table = useQuery(tableQuery(id));
  if (table.isError) return <LoadError what="The table" error={table.error} />;
  if (!table.data) return <p className="muted loading" role="status">Loading…</p>;
  return <TableEditor key={`${id}/${table.data.rev}`} table={table.data} canEdit={canEdit} />;
}

/** `#/transition/tables[/<table id> or /new]`: the factors and limits formulas read with `lookup`. */
export function ReferenceTables({ params: [id] }: { params: string[] }) {
  const canEdit = (useMe()?.role ?? "viewer") !== "viewer";
  const list = useQuery(tablesQuery);
  const tables = list.data?.tables ?? [];
  const { shown, search } = useListSearch(tables, (t) => t.name, "Search tables", true);
  const open = id ?? tables[0]?.table_id;
  return (
    <div className="page scr-page scr-flat ds-page rt-page">
      <ScreenHead reportTitle title="Reference Tables" />
      <div className="page-sub">
        <p className="page-what">Factors and limits from outside the reports. A formula reads them with <span className="mono">lookup</span>.</p>
        {canEdit && <div className="scr-actions"><a className="button-link" href={tableHref("new")}><Icon name="Add" />New table</a></div>}
      </div>
      {list.isError && <LoadError what="The tables" error={list.error} />}
      <div className="rt-split">
        <nav aria-label="Tables">
          {search}
          <ul className="scroll-box rt-list">
            {shown.map((t) => (
              <li key={t.table_id}><a href={tableHref(t.table_id)} aria-current={t.table_id === open ? "true" : undefined}>{t.name}
                <small>{[t.key_name ? `${t.rows.toLocaleString("en-US")} ${t.rows === 1 ? "row" : "rows"}` : "Single value", t.version ? `version ${t.version}` : null, t.has_draft && "draft"].filter(Boolean).join(", ")}</small></a></li>
            ))}
          </ul>
        </nav>
        {open === "new" && canEdit ? <TableEditor key="new" table={null} canEdit /> : open && open !== "new" ? <OpenTable id={open} canEdit={canEdit} />
          : list.data && <p className="muted">No table yet. A table holds factors or limits, each with its source.</p>}
      </div>
    </div>
  );
}
