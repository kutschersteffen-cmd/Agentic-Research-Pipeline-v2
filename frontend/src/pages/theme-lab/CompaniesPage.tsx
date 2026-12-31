import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import { Icon } from "../../components/Icon";
import { PAGES, machineHref, searchHref } from "../theme-builder/address";
import { Failure, FileDrop, ListWindow, Loading, Note, SidePanel, StepPage, count, usePick, useRights } from "../theme-builder/parts";
import { SavedSelects } from "../theme-builder/SavedSettings";
import { SettingsTable } from "../theme-builder/SettingsTable";
import { refOf, useCompanySources, useRatings, type ThemeCompanies, type ThemeState } from "../theme-builder/themeApi";
import { useCoverage, type Coverage } from "./coverage";
import { LEFT_OUT_BY } from "./RunTab";
import { useScope } from "./useScope";

const TITLE = PAGES[1][1];
const QUESTION = "Which companies do we look at?";
type Row = ThemeCompanies["rows"][number];
type Upload = { company_id: string; name: string; filing?: string | null };

/** Page 2 of a theme: the index and its filters, and for every company what ARP already has: reports and the Company Ledger. */
export function CompaniesPage({ theme }: { theme: ThemeState | null }) {
  if (theme?.status !== "approved") {
    return (
      <StepPage title={TITLE} theme={theme ?? undefined} question={QUESTION} intro="You can choose companies once the theme is approved.">
        <Note action={<a className="button-link" href={machineHref(theme && refOf(theme))}>Go to Theme Machine</a>}>The theme is not approved yet. A run needs the schema, and that comes from the approved graph.</Note>
      </StepPage>
    );
  }
  return <ChooseCompanies theme={theme} />;
}

const SHOWS = [
  ["all", "All", () => true], ["both", "Report and ledger", (c: Coverage) => c.reports > 0 && c.values > 0], ["report", "Report only", (c: Coverage) => c.reports > 0 && c.values === 0],
  ["ledger", "Ledger only", (c: Coverage) => c.reports === 0 && c.values > 0], ["neither", "Neither", (c: Coverage) => c.reports === 0 && c.values === 0],
] as const;
type Show = (typeof SHOWS)[number][0];

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
/** The day of a report: when it was published, else the end of its period, else the fiscal year its title names. */
const reportDay = (r: { day: string | null; year?: number | null }) => (r.day || !r.year ? dayText(r.day) : `FY ${r.year}`);
const dayText = (iso: string | null | undefined) => (iso ? DAY.format(new Date(`${iso.slice(0, 10)}T12:00:00Z`)) : "No date");

/** The companies of the index, with the names the list knows, and the ones a filter left out with the filter. */
type Listed = { company_id: string; name: string; row?: Row; by?: string };
const namesOf = (list: ThemeCompanies): Map<string, Listed> =>
  new Map([...list.rows.map((r): [string, Listed] => [r.company_id, { company_id: r.company_id, name: r.name, row: r }]), ...list.left_out.map((c): [string, Listed] => [c.company_id, { company_id: c.company_id, name: c.name, by: c.by }])]);

function ChooseCompanies({ theme }: { theme: ThemeState }) {
  const ref = refOf(theme);
  const { canEdit } = useRights();
  const sources = useCompanySources();
  const ratings = useRatings(ref, theme.ratings.submission);
  const { list, scope, change, choose } = useScope(theme);
  const coverage = useCoverage(ref, !!scope?.source_id);
  const { picked, pick, close } = usePick<Upload>();
  const [show, setShow] = useState<Show>("all");
  const locked = theme.ratings.state === "in_review";
  const anyway = scope?.check_anyway ?? [];
  const rated = new Set((ratings.data ?? []).map((r) => r.company_id));
  const names = list.data ? namesOf(list.data) : new Map<string, Listed>();
  const rows = coverage.data ?? [];
  const shown = rows.filter(SHOWS.find(([id]) => id === show)![2]);
  const left = list.data?.left_out.length ?? 0;
  /** What the run does with a company. */
  const inRun = ({ row, by }: Listed | { row?: undefined; by?: undefined }, c: Coverage): string => {
    if (by) return `Left out: ${LEFT_OUT_BY[by as keyof typeof LEFT_OUT_BY] ?? by}`;
    if (!row) return "–";
    if (row.action === "has_result") return "Has a result";
    if (row.action === "missing") return c.fetchable ? "ARP looks for its report" : "No report";
    if (row.new_filing) return "New report, will be read";
    if (rated.has(row.company_id)) return "Read again";
    if (c.reports === 0 && c.fetchable) return "ARP looks for its report";
    return row.filing ? "Will be read" : "ARP knows something";
  };
  return (
    <StepPage
      title={TITLE} theme={theme} question={QUESTION} intro="Choose an index or portfolio, then narrow it down. Below you see for each company which reports are stored and what the Company Ledger knows."
      actions={scope?.source_id
        ? <a className="button-link" href={searchHref(ref, "search")}>Next: Search</a>
        : <button type="button" disabled>Next: Search</button>}
    >
      <Failure of={list.error ?? sources.error ?? choose.error ?? coverage.error} />
      {locked && <Note tone="warn">The ratings wait for approval. A new run can start after that.</Note>}
      {list.data && scope && (
        <>
          <SavedSelects theme={theme} scope={scope} disabled={!canEdit} busy={choose.isPending} onLoaded={() => undefined} profileToo={false} />
          <SettingsTable part="companies" key={`${scope.profile}|${scope.study}`} list={list.data} scope={scope} sources={sources.data ?? []} disabled={!canEdit} noSearchWord={null} onChange={change} />
        </>
      )}
      {list.isPending && <Loading />}
      {list.data && !scope?.source_id && <Note>Choose an index or portfolio to see its companies.</Note>}
      {scope?.source_id && (
        <section className="tb-section">
          <div className="tb-section-head"><h2>What ARP already has</h2><span className="muted">{count(rows.length, "company", "companies")} in the index{left ? `, ${left} left out by your filters` : ""}</span></div>
          {coverage.isPending && <Loading />}
          {coverage.data && (
            <ListWindow
              rows={shown} of={rows.length} name={(c) => names.get(c.company_id)?.name ?? c.company_id} find="Find a company"
              head={<div className="seg" role="group" aria-label="What ARP already has">{SHOWS.map(([id, label, fits]) => <button key={id} type="button" aria-pressed={show === id} onClick={() => setShow(id)}>{label} {rows.filter(fits).length}</button>)}</div>}
            >{(list) => (
              <table className="tb-table phone-rows" aria-label="Companies">
                <thead><tr><th>Company</th><th>Newest report</th><th>Oldest report</th><th>In the ledger</th><th>Newest value</th><th>Oldest value</th><th>In the run</th><th className="tb-w-action"><span className="visually-hidden">Actions</span></th></tr></thead>
                <tbody>
                  {list.map((c) => {
                    const entry = names.get(c.company_id) ?? { company_id: c.company_id, name: c.company_id };
                    const none = <span className="muted">–</span>;
                    return (
                      <tr key={c.company_id} aria-selected={picked?.company_id === c.company_id}>
                        <td>{entry.name}</td>
                        <td data-label="Newest report">{c.newest_report ? <>{reportDay(c.newest_report)}<small> {c.newest_report.kind}</small></> : none}</td>
                        <td data-label="Oldest report">{c.reports > 1 && c.oldest_report ? <>{reportDay(c.oldest_report)}<small> {c.oldest_report.kind}</small></> : c.reports === 1 ? <span className="muted">Only this one</span> : none}</td>
                        <td data-label="In the ledger">{c.values > 0 ? count(c.values, "value", "values") : none}</td>
                        <td data-label="Newest value">{c.newest_value ? dayText(c.newest_value) : none}</td>
                        <td data-label="Oldest value">{c.oldest_value ? dayText(c.oldest_value) : none}</td>
                        <td data-label="In the run">{inRun(entry, c)}</td>
                        <td>
                          <div className="tb-actions">
                            {canEdit && entry.by && entry.by !== "no_report" && <button type="button" className="secondary" aria-label={`Check ${entry.name} anyway`} disabled={choose.isPending} onClick={() => change({ check_anyway: [...anyway, c.company_id] })}>Check anyway</button>}
                            {canEdit && anyway.includes(c.company_id) && <button type="button" className="secondary" aria-label={`Undo checking ${entry.name} anyway`} disabled={choose.isPending} onClick={() => change({ check_anyway: anyway.filter((id) => id !== c.company_id) })}><Icon name="Undo" />Undo</button>}
                            {canEdit && (entry.by === "no_report" || (entry.row && entry.row.action !== "has_result")) && <button type="button" className="secondary" aria-label={`Upload report for ${entry.name}`} onClick={() => pick(entry.row ?? entry)}><Icon name="Upload" />Upload report</button>}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}</ListWindow>
          )}
          <p className="muted">A company without a report is not ruled out. It waits until there is one, or ARP looks for it in the run.</p>
        </section>
      )}
      {picked && <UploadReport row={picked} onClose={close} />}
    </StepPage>
  );
}

function UploadReport({ row, onClose }: { row: Upload; onClose: () => void }) {
  const qc = useQueryClient();
  const upload = useMutation({
    mutationFn: (file: File) => api.uploadDocument(row.company_id, "10-K", file),
    onSuccess: async () => { await qc.invalidateQueries({ queryKey: ["theme-builder"] }); onClose(); },
  });
  return (
    <SidePanel title={row.name} onClose={onClose}>
      <p>{row.filing ? `There is already: ${row.filing}. If it is too old or the run could not read it, upload the latest annual report as a PDF. The run then reads it as well.` : "There is no filing for this company. Upload its latest annual report as a PDF."}</p>
      <FileDrop label="Choose a PDF or drop it here" busy={upload.isPending} onFile={(file) => upload.mutate(file)} />
      <Failure of={upload.error} />
      <div className="tb-actions"><button type="button" className="secondary" onClick={onClose}>{row.filing ? "Cancel" : "Leave out"}</button></div>
    </SidePanel>
  );
}
