import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { stepHref } from "./address";
import { Failure, Field, FileDrop, ListWindow, Loading, Note, SidePanel, StepPage, count, usePick, useRights } from "./parts";
import { ReadingChoice, useReadingChoice } from "./ReadingChoice";
import { RunProgress } from "./RunProgress";
import { chooseCompanies, refOf, startRun, useCompanyList, useCompanySources, useRunView, useThemeAction, type ThemeCompanies, type CompanyScope, type ThemeState } from "./themeApi";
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

function ChooseCompanies({ theme, onBack, onStarted }: { theme: ThemeState; onBack?: () => void; onStarted: () => void }) {
  const ref = refOf(theme);
  const { canEdit } = useRights();
  const sources = useCompanySources();
  const list = useCompanyList(ref);
  const { picked, pick, close } = usePick<Row>();
  const choose = useThemeAction((scope: CompanyScope) => chooseCompanies(ref, scope));
  const [reading, setReading] = useReadingChoice();
  const start = useThemeAction((ids: string[]) => startRun(ref, ids, reading), onStarted);
  const scope = list.data?.scope;
  const toRead = (list.data?.rows ?? []).filter((r) => r.action === "read").map((r) => r.company_id);
  const locked = theme.ratings.state === "in_review";
  return (
    <StepPage
      title="Companies" theme={theme} question={QUESTION} intro="Choose an index or portfolio, then narrow it down. The list shows at once who is left and whether a filing is there."
      actions={<>
        {onBack && <button type="button" className="secondary" onClick={onBack}><Icon name="Back" />Back to the run</button>}
        <button type="button" disabled={!canEdit || locked || toRead.length === 0 || choose.isPending || start.isPending} aria-busy={choose.isPending || start.isPending} onClick={() => start.mutate(toRead)}><Icon name="Start" />Start run</button>
      </>}
    >
      <Failure of={list.error ?? sources.error ?? choose.error ?? start.error} />
      {locked && <Note tone="warn">The ratings wait for approval. A new run can start after that.</Note>}
      {list.data && scope && (
        <div className="tb-fields">
          <Field label="Index or portfolio">
            <select value={scope.source_id ?? ""} disabled={!canEdit || choose.isPending} onChange={(e) => choose.mutate({ ...scope, source_id: e.target.value || null, regions: [], sectors: [] })}>
              <option value="">Choose one</option>
              {(sources.data ?? []).map((s) => <option key={s.source_id} value={s.source_id}>{s.name}{s.company_count != null ? ` (${count(s.company_count, "company", "companies")})` : ""}</option>)}
            </select>
          </Field>
          <Filter label="Regions" options={list.data.regions} chosen={scope.regions ?? []} disabled={!canEdit || !scope.source_id || choose.isPending} onChange={(regions) => choose.mutate({ ...scope, regions })} />
          <Filter label="Sectors" options={list.data.sectors} chosen={scope.sectors ?? []} disabled={!canEdit || !scope.source_id || choose.isPending} onChange={(sectors) => choose.mutate({ ...scope, sectors })} />
        </div>
      )}
      {list.data && <ReadingChoice value={reading} onChange={setReading} disabled={!canEdit || locked} />}
      {(list.isPending || choose.isPending) && <Loading />}
      {list.data && !choose.isPending && !scope?.source_id && <Note>Choose an index or portfolio to see its companies.</Note>}
      {list.data && !choose.isPending && scope?.source_id && <Note>{summary(list.data)}</Note>}
      {!!list.data?.rows.length && !choose.isPending && (
        <ListWindow rows={list.data.rows} name={(r) => r.name} find="Find a company">{(shown) => (
          <table className="tb-table phone-rows" aria-label="Companies">
            <thead><tr><th>Company</th><th className="tb-w-filing">Filing</th><th className="tb-w-next">What happens</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.company_id} aria-selected={picked?.company_id === r.company_id}>
                  <td>{r.name}</td>
                  <td>{r.filing ?? <span className="tb-warn">Missing</span>}</td>
                  <td>
                    <div className="tb-actions">
                      <span>{r.action === "missing" ? !canEdit && "Left out" : r.action === "has_result" ? "Result is there, not read again" : r.new_filing ? "New filing, will be read again" : "Will be read"}</span>
                      {canEdit && r.action !== "has_result" && <button type="button" className="secondary" aria-label={`Upload report for ${r.name}`} onClick={() => pick(r)}><Icon name="Upload" />Upload report</button>}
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

/** Several values of one kind: a closed field that says `All` or `2 chosen` and opens a short list to tick; none ticked means all. */
function Filter({ label, options, chosen, disabled, onChange }: { label: string; options: string[]; chosen: string[]; disabled: boolean; onChange: (next: string[]) => void }) {
  const box = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = (e: PointerEvent) => { if (box.current?.open && !box.current.contains(e.target as Node)) box.current.open = false; };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);
  return (
    <div className="tb-pick">
      <span>{label}</span>
      <details ref={box} aria-disabled={disabled || undefined}>
        <summary aria-label={label} onClick={(e) => disabled && e.preventDefault()}>{chosen.length === 0 ? "All" : `${chosen.length} chosen`}</summary>
        <fieldset className="tb-pick-list" disabled={disabled}>
          <legend className="visually-hidden">{label}</legend>
          {options.map((o) => (
            <label key={o}><input type="checkbox" checked={chosen.includes(o)} onChange={(e) => onChange(e.target.checked ? [...chosen, o] : chosen.filter((x) => x !== o))} />{o}</label>
          ))}
          {options.length === 0 && <p className="muted">Choose an index or portfolio first.</p>}
        </fieldset>
      </details>
    </div>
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
