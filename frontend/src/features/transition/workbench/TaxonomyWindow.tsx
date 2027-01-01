import { GAP } from "../../../lib/gap";
import type { CSSProperties, ReactNode } from "react";
import type { InventoryRow } from "../../../lib/workbenchInventory";

/** The second list of the Schema Workbench: the taxonomies, in the same five-row window as the schemas. A name opens the taxonomy's theme. */
export function TaxonomyWindow({ rows, empty }: { rows: InventoryRow[]; empty: ReactNode }) {
  return (
    <div className="wb-scroll wb-fixed swb-window swb-taxonomies" role="region" aria-label="Taxonomies" style={{ "--rows": 5 } as CSSProperties}>
      <table className="plain-table">
        <thead><tr><th scope="col">Taxonomy</th><th scope="col">Activities</th><th scope="col">Version</th><th scope="col">Status</th></tr></thead>
        <tbody>
          {rows.map((r) => {
            const [version, status] = r.status.split(GAP);
            return <tr key={r.key}><td title={r.name}><a href={r.href}>{r.name}</a></td><td>{r.detail.split(" ")[0]}</td><td>{version}</td><td>{status}</td></tr>;
          })}
          {!rows.length && <tr><td colSpan={4} className="muted">{empty}</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
