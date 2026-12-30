import { LineIcon } from "../../../components/LineIcon";
import { Icon, PaneIcon } from "../../../components/Icon";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { companyListPage } from "./api";
import { bySector } from "./companyRows";
import { IssuerPane } from "./IssuerPane";
import { ledgerHref } from "./ledgerFormat";
import { useCompanyGroups, useGroupRows } from "./useCompanyGroups";
import { apiMessage } from "../../../lib/apiError";

/** Someone who arrives on the Stewardship tab of a company or a contact page starts with the issuers, elsewhere with coverage and saved groups. */
const STEWARDSHIP = /^#\/companies\/[^/]+\/stewardship(\/|$)/;

function Groups({ hash }: { hash: string }) {
  const groups = useCompanyGroups();
  const coverage = useGroupRows(groups.coverage).rows;
  const members = groups.coverage?.members?.length ?? 0;
  return (
    <>
      <h3>My coverage</h3>
      {groups.loaded && !groups.coverage && (
        <>
          <p className="wb-list-note">No coverage group yet.</p>
          <button type="button" className="wb-list-action" disabled={groups.create.isPending} aria-busy={groups.create.isPending} onClick={() => groups.create.mutate()}><Icon name="Add" />Create</button>
          {groups.create.isError && <p className="error-text" role="alert">{apiMessage(groups.create.error)}</p>}
        </>
      )}
      {groups.coverage && members === 0 && <p className="wb-list-note">No companies in your coverage yet.</p>}
      {bySector(coverage).map(([sector, rows]) => (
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
    </>
  );
}

/** The list pane of Companies (spec research-workbench, slice 3): All companies, My coverage by sector, and the saved groups. `onPick` runs
 * when a link is followed (a phone then shows the page, not the list). */
export function CompaniesListPane({ hash, onPick }: { hash: string; onPick: () => void }) {
  const count = useQuery({ queryKey: ["company-list", "total"], queryFn: async () => (await companyListPage({ q: "", country: null, nace: null }, 0)).total, staleTime: 60_000 });
  const [list, setList] = useState<"coverage" | "issuers">(STEWARDSHIP.test(hash) ? "issuers" : "coverage"); // stays when the tab changes
  return (
    <aside className="wb-list" aria-label="Companies" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2><LineIcon name="Companies" size={16} />Companies</h2>
      <ul>
        <li><a href="#/companies?scope=all" aria-current={hash === "#/companies" ? "page" : undefined}><PaneIcon page="All companies" />All companies{count.data != null && <span className="wb-count-text"> {count.data.toLocaleString("en-US")}</span>}</a></li>
      </ul>
      <div className="seg" role="group" aria-label="List">
        <button type="button" aria-pressed={list === "coverage"} onClick={() => setList("coverage")}>Coverage</button>
        <button type="button" aria-pressed={list === "issuers"} onClick={() => setList("issuers")}>Issuers</button>
      </div>
      {list === "issuers" ? <IssuerPane hash={hash} /> : <Groups hash={hash} />}
    </aside>
  );
}
