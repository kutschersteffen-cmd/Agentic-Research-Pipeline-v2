import { useContext, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { PanelHideContext } from "../../../lib/contextPanel";
import { useListSearch } from "../../../lib/useListSearch";
import { FigureTable, type Column } from "../portfolios/FigureTable";
import { MatchPanel } from "./MatchPanel";
import { toMatchQuery, type Unmatched } from "./queries";
import type { Done } from "./SecurityMasterPage";
import { NotRead, euros, plural, total } from "./Shared";

type Row = Unmatched & { key: string; label: string };
const heldIn = ({ held_in }: Pick<Unmatched, "held_in">) => (held_in.length === 1 ? held_in[0].portfolio : `${held_in.length} portfolios`);
const cut = (text: string) => <span className="sm-cut" title={text}>{text}</span>;
const COLUMNS: Column<Row>[] = [
  { label: "ISIN", text: (r) => r.isin ?? "–" },
  { label: "Kind", text: (r) => r.asset_class },
  { label: "Held in", text: heldIn, cell: (r) => cut(heldIn(r)) },
  { label: "Value", figure: true, text: (r) => euros(total(r.held_in)) },
];
const SUGGESTS: Column<Row> = { label: "ARP suggests", text: (r) => r.suggestion?.name ?? "–", cell: (r) => cut(r.suggestion?.name ?? "–") };

/** Held securities without a company. A person matches each to one or sets it aside. */
export function ToMatch({ onDone }: { onDone: Done }) {
  const query = useQuery(toMatchQuery);
  const [open, setOpen] = useState<string | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const rows = (query.data?.rows ?? []).map((r) => ({ ...r, key: r.security_id, label: r.name }));
  const { shown, search } = useListSearch(rows, (r) => `${r.name} ${r.isin ?? ""} ${r.held_in.map((h) => h.portfolio).join(" ")}`, "Search name, ISIN or portfolio");
  if (!query.data) return <NotRead query={query} what="the securities" />;
  const { cash, set_aside } = query.data;
  const chosen = rows.find((r) => r.security_id === open);
  return (
    <>
      {rows.length === 0 && <p>No held security is without a company.</p>}
      {rows.length > 0 && <div>{search}<FigureTable name="Security" rows={shown} columns={[SUGGESTS, ...COLUMNS]} onOpen={(r) => setOpen(r.security_id)} /></div>}
      {(cash.lines > 0 || set_aside.length > 0) && (
        <details className="sm-aside">
          <summary>{`Set aside: ${[cash.lines > 0 && plural(cash.lines, "cash line"), set_aside.length > 0 && plural(set_aside.length, "security", "securities")].filter(Boolean).join(", ")}`}</summary>
          {cash.lines > 0 && <p className="muted">{`Cash belongs to no company. Currencies: ${cash.currencies.join(", ")}.`}</p>}
          {set_aside.length > 0 && <FigureTable name="Security" rows={set_aside.map((r) => ({ ...r, suggestion: null, key: r.security_id, label: r.name }))} columns={COLUMNS} />}
        </details>
      )}
      {chosen && (
        <MatchPanel
          key={chosen.security_id}
          security={chosen}
          alike={rows.filter((r) => r.asset_class === chosen.asset_class && r !== chosen && !r.suggestion)}
          onDone={(text, changes) => { setOpen(null); onDone(text, changes); }}
          onClose={() => { setOpen(null); hidePanel(); }}
        />
      )}
    </>
  );
}
