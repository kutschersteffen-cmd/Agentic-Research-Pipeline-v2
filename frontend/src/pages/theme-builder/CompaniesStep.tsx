import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { stepHref } from "./address";
import { Failure, FileDrop, ListWindow, Loading, Note, SidePanel, StepPage, count, usePick, useRights } from "./parts";
import { LEFT_OUT_BY, RunProgress } from "./RunProgress";
import { SaveBar, SavedSelects } from "./SavedSettings";
import { SettingsTable } from "./SettingsTable";
import { applyFilters, chooseCompanies, refOf, startRun, useCompanyList, useCompanySources, useRatings, useRunView, useThemeAction, type ThemeCompanies, type CompanyScope, type FullScope, type ThemeState } from "./themeApi";
import { Icon } from "../../components/Icon";

const QUESTION = "Which companies do we check?";
type Row = ThemeCompanies["rows"][number];

/** Step 4: the companies are chosen, their filings are read, and assignments the run was not sure about are decided. */
export function CompaniesStep({ theme }: { theme: ThemeState | null }) {
  if (theme?.status !== "approved") {
    return (
      <StepPage title="Companies" theme={theme ?? undefined} question={QUESTION} intro="You can choose companies once the theme is approved.">
        <Note action={<a className="button-link" href={stepHref("activities", theme && refOf(theme))}>Go to Activities</a>}>The theme is not approved yet. A run needs the schema, and that comes from the approved graph.</Note>
      </StepPage>
    );
  }
  return <RunOrChoose theme={theme} />;
}

function RunOrChoose({ theme }: { theme: ThemeState }) {
  const run = useRunView(refOf(theme));
  // After a run the step shows the run; a new filing, or the person, brings the list back.
  const [choosing, setChoosing] = useState(theme.new_filings > 0);
  if (run.isPending) return <StepPage title="Companies" theme={theme} question={QUESTION}><Loading /></StepPage>;
  if (run.data && !choosing) return <RunProgress theme={theme} run={run.data} question={QUESTION} onChoose={() => setChoosing(true)} />;
  return <ChooseCompanies theme={theme} onBack={run.data ? () => setChoosing(false) : undefined} onStarted={() => setChoosing(false)} />;
}


/** What the start of a run will do with the list, in one sentence. */
function summary(list: ThemeCompanies): string {
  const of = (action: Row["action"]) => list.rows.filter((r) => r.action === action).length;
  const [read, there, missing] = [of("read"), of("has_result"), of("missing")];
  const parts = [`${read} will be read`, there && `${count(there, "has", "have")} a result`, missing && `${count(missing, "has no filing and is", "have no filing and are")} left out`].filter(Boolean);
  const passed = list.rows.length === list.total ? "" : `, ${count(list.rows.length, "passes", "pass")} the filters`;
  return `${count(list.total, "company", "companies")} in the list${passed}: ${parts.join(", ")}.`;
}

/** Each company to read costs one call for each of the three reading steps of an activity, two more with the company reading and one with the type of link. */
const modelCalls = (list: ThemeCompanies, toRead: number): number => toRead * (list.activities * 3 + (list.scope.company_reading ? 2 : 0) + (list.scope.link_types ? 1 : 0));

/** The companies of the list that pass the filters, and the ones a filter left out, by name. */
type Listed = { company_id: string; name: string; row?: Row; by?: NonNullable<ThemeCompanies["left_out"][number]["by"]> };
const listed = (list: ThemeCompanies): Listed[] =>
  [...list.rows.map((r): Listed => ({ company_id: r.company_id, name: r.name, row: r })), ...list.left_out.map((c): Listed => ({ company_id: c.company_id, name: c.name, by: c.by }))]
    .sort((a, b) => a.name.localeCompare(b.name));

function ChooseCompanies({ theme, onBack, onStarted }: { theme: ThemeState; onBack?: () => void; onStarted: () => void }) {
  const ref = refOf(theme);
  const qc = useQueryClient();
  const { canEdit } = useRights();
  const sources = useCompanySources();
  const list = useCompanyList(ref);
  const ratings = useRatings(ref, theme.ratings.submission);
  const { picked, pick, close } = usePick<Row>();
  const [applied, setApplied] = useState(false);
  // A choice made while another is saved or the page reads again waits and goes out when that is done; the buttons show both, so none is lost.
  const [queued, setQueued] = useState<Partial<CompanyScope> | null>(null);
  const waiting = useRef<Partial<CompanyScope> | null>(null);
  const again = useRef<(patch: Partial<CompanyScope>) => void>(() => undefined);
  const key = ["theme-builder", "companies", ref.taxonomyId, ref.version];
  const choose = useThemeAction(async (patch: Partial<CompanyScope>) => {
    const next = await chooseCompanies(ref, { ...qc.getQueryData<ThemeCompanies>(key)!.scope, ...patch });
    qc.setQueryData(key, next); // the buttons answer at once, the refetch confirms
    return next;
  }, () => {
    setApplied(false);
    const later = waiting.current;
    waiting.current = null;
    if (later) again.current(later); else setQueued(null);
  });
  const change = (patch: Partial<CompanyScope>) => {
    again.current = choose.mutate;
    if (!choose.isPending) { waiting.current = null; setQueued(null); choose.mutate(patch); return; }
    waiting.current = { ...waiting.current, ...patch };
    setQueued((q) => ({ ...q, ...patch }));
  };
  const start = useThemeAction((ids: string[]) => startRun(ref, ids), onStarted);
  const apply = useThemeAction(() => applyFilters(ref), () => setApplied(true));
  const saved = list.data?.scope as FullScope | undefined;
  const scope = saved && { ...saved, ...(choose.isPending ? { ...choose.variables, ...queued } : null) };
  const toRead = (list.data?.rows ?? []).filter((r) => r.action === "read").map((r) => r.company_id);
  const locked = theme.ratings.state === "in_review";
  const applying = toRead.length === 0 && !!list.data?.filters_changed;
  const busy = choose.isPending || start.isPending || apply.isPending;
  const noSearchWord = ratings.data?.length ? ratings.data.filter((r) => r.not_read === "no_search_word").length : null;
  const anyway = scope?.check_anyway ?? [];
  return (
    <StepPage
      title="Companies" theme={theme} question={QUESTION} intro="Choose an index or portfolio, then narrow it down. The list shows at once who is left and whether a filing is there."
      actions={<>
        {onBack && <button type="button" className="secondary" onClick={onBack}><Icon name="Back" />Back to the run</button>}
        {applying
          ? <button type="button" disabled={!canEdit || locked || busy} aria-busy={apply.isPending} onClick={() => apply.mutate()}><Icon name="Check" />Apply filters</button>
          : <button type="button" disabled={!canEdit || locked || toRead.length === 0 || busy} aria-busy={choose.isPending || start.isPending} onClick={() => start.mutate(toRead)}><Icon name="Start" />Start run</button>}
      </>}
    >
      <Failure of={list.error ?? sources.error ?? choose.error ?? start.error ?? apply.error} />
      {locked && <Note tone="warn">The ratings wait for approval. A new run can start after that.</Note>}
      {applied && !applying && <Note tone="good">Filters applied. Results now shows the companies that pass.</Note>}
      {list.data && scope && (
        <>
          <SavedSelects theme={theme} scope={scope} disabled={!canEdit} busy={busy} onLoaded={() => setApplied(false)} />
          <SettingsTable key={`${scope.profile}|${scope.study}`} list={list.data} scope={scope} sources={sources.data ?? []} disabled={!canEdit} noSearchWord={noSearchWord} ratings={ratings.data} onChange={change} />
          <SaveBar theme={theme} scope={scope} disabled={!canEdit} />
        </>
      )}
      {list.isPending && <Loading />}
      {list.data && !scope?.source_id && <Note>Choose an index or portfolio to see its companies.</Note>}
      {list.data && scope?.source_id && <Note><span>{summary(list.data)}</span> <span>Up to {modelCalls(list.data, toRead.length).toLocaleString("en-US")} model {modelCalls(list.data, toRead.length) === 1 ? "call" : "calls"}.</span>{scope.links && !scope.link_types && <> <span>The next run does not read the type of link, so new companies count as the theme says.</span></>}</Note>}
      {list.data && scope?.source_id && list.data.rows.length + list.data.left_out.length > 0 && (
        <ListWindow rows={listed(list.data)} name={(r) => r.name} find="Find a company">{(shown) => (
          <table className="tb-table phone-rows" aria-label="Companies">
            <thead><tr><th>Company</th><th className="tb-w-filing">Filing</th><th className="tb-w-next">What happens</th></tr></thead>
            <tbody>
              {shown.map(({ company_id, name, row: r, by }) => (
                <tr key={company_id} aria-selected={picked?.company_id === company_id}>
                  <td>{name}</td>
                  <td>{r ? r.filing ?? <span className="tb-warn">Missing</span> : "–"}</td>
                  <td>
                    <div className="tb-actions">
                      <span>{by ? `Left out: ${LEFT_OUT_BY[by]}` : r!.action === "missing" ? !canEdit && "Left out" : r!.action === "has_result" ? "Result is there, not read again" : r!.new_filing ? "New filing, will be read again" : "Will be read"}</span>
                      {canEdit && by && <button type="button" className="secondary" aria-label={`Check ${name} anyway`} disabled={busy} onClick={() => choose.mutate({ check_anyway: [...anyway, company_id] })}>Check anyway</button>}
                      {canEdit && anyway.includes(company_id) && <button type="button" className="secondary" aria-label={`Undo checking ${name} anyway`} disabled={busy} onClick={() => choose.mutate({ check_anyway: anyway.filter((id) => id !== company_id) })}><Icon name="Undo" />Undo</button>}
                      {canEdit && r && r.action !== "has_result" && <button type="button" className="secondary" aria-label={`Upload report for ${name}`} onClick={() => pick(r)}><Icon name="Upload" />Upload report</button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}</ListWindow>
      )}
      {picked && <UploadReport row={picked} onClose={close} />}
    </StepPage>
  );
}

function UploadReport({ row, onClose }: { row: Row; onClose: () => void }) {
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
