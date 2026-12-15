import { useQuery } from "@tanstack/react-query";
import { companyListPage } from "./api";
import { bySector } from "./companyRows";
import { ledgerHref } from "./ledgerFormat";
import { useCompanyGroups, useGroupRows } from "./useCompanyGroups";

/** The list pane of Companies (spec research-workbench, slice 3): All companies, My coverage by sector, and the saved groups. `onPick` runs
 * when a link is followed (a phone then shows the page, not the list). */
export function CompaniesListPane({ hash, onPick }: { hash: string; onPick: () => void }) {
  const groups = useCompanyGroups();
  const coverage = useGroupRows(groups.coverage);
  const count = useQuery({ queryKey: ["company-list", "total"], queryFn: async () => (await companyListPage({ q: "", country: null, nace: null }, 0)).total, staleTime: 60_000 });
  const members = groups.coverage?.members?.length ?? 0;
  return (
    <aside className="wb-list" aria-label="Companies" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2>Companies</h2>
      <ul>
        <li><a href="#/companies?scope=all" aria-current={hash === "#/companies" ? "page" : undefined}>All companies{count.data != null && <span className="wb-count-text"> {count.data}</span>}</a></li>
      </ul>
      <h3>My coverage</h3>
      {groups.error && <p role="alert">{groups.error.message}</p>}
      {coverage.pending && <p role="status">Loading coverage…</p>}
      {coverage.failed && <p role="alert">Some company records are unavailable.</p>}
      {coverage.truncated && <p className="wb-list-note">Showing the first 50 members.</p>}
      {groups.loaded && !groups.coverage && (
        <>
          <p className="wb-list-note">No coverage group yet.</p>
          <button type="button" className="wb-list-action" disabled={groups.create.isPending} onClick={() => groups.create.mutate()}>Create</button>
          {groups.create.isError && <p className="error-text" role="alert">{groups.create.error.message}</p>}
        </>
      )}
      {groups.coverage && members === 0 && <p className="wb-list-note">No companies in your coverage yet.</p>}
      {bySector(coverage.rows).map(([sector, rows]) => (
        <div key={sector}>
          <p className="wb-list-sub">{sector}</p>
          <ul>
            {rows.map((r) => <li key={r.id}><a href={ledgerHref(r.id)} aria-current={hash.startsWith(ledgerHref(r.id)) ? "page" : undefined}>{r.name}</a></li>)}
          </ul>
        </div>
      ))}
      {groups.saved.length > 0 && (
        <>
          <h3>Saved</h3>
          <ul>
            {groups.saved.map((g) => <li key={g.group_id ?? g.name}><a href={`#/companies?group=${encodeURIComponent(g.group_id ?? "")}`}>{g.name}</a></li>)}
          </ul>
        </>
      )}
    </aside>
  );
}
