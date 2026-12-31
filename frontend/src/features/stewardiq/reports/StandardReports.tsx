import { useEffect, useLayoutEffect, useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { API_BASE, api, fetchFile, saveBlob, type ReportMiss } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { projectApi } from "../../../lib/argusProjects";
import type { PanelSelection } from "../../../lib/contextPanel";
import { StepList } from "../../agent/StepList";
import { companyLedger } from "../../data_hub/companies/api";
import { votingApi } from "../voting/api";
import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";
import { Combobox } from "../../../components/ui/Combobox";
import { Select, type Option } from "../../../components/ui/Select";
import { apiMessage } from "../../../lib/apiError";
import { useDebounced } from "../../../lib/useDebounced";

const SEARCH_DELAY_MS = 300;
const FORMATS = [["pptx", "PowerPoint"], ["docx", "Word"], ["pdf", "PDF"], ["xlsx", "Excel"]] as const;
type Format = (typeof FORMATS)[number][0];
type Scope = Record<string, string>;
type Report = { id: string; title: string; scope: { name: string; label: string; required: boolean }[] };

const reportsQuery = { queryKey: ["reports", "standard"], queryFn: async () => unwrap(await typedApi.GET("/api/reports/standard")) as Report[] };

/** The company the scope names: picked by name, or arriving as an id from the "Export report" link. */
function CompanyField({ label, value, onChange }: { label: string; value: string; onChange: (id: string) => void }) {
  const [text, setText] = useState("");
  const q = useDebounced(text.trim(), SEARCH_DELAY_MS);
  const [picked, setPicked] = useState<Option | null>(null);
  const named = useQuery({ queryKey: ["reports", "company-name", value], enabled: !!value && picked?.value !== value, queryFn: async () => (await companyLedger(value, "profile")).head.name });
  const found = useQuery({ queryKey: ["companies", "search", q], enabled: q.length > 0, queryFn: () => api.searchCompanies(q) });
  const options = (found.data ?? []).map((c) => ({ value: c.id, label: c.name }));
  const chosen = !value ? null : picked?.value === value ? picked : named.data ? { value, label: named.data } : null;
  const searching = q !== text.trim() || (q !== "" && found.isPending);
  return (
    <label>{label}
      <Combobox name={label} searching={searching} placeholder="Start typing a company name" options={options} value={chosen} onType={setText} none={!text.trim() ? "Type a name." : searching ? "Searching…" : undefined}
        onChange={(company) => { setPicked(company); onChange(company?.value ?? ""); }} />
    </label>
  );
}

function Field({ name, label, value, onChange }: { name: string; label: string; value: string; onChange: (v: string) => void }) {
  const funds = useQuery({ queryKey: ["reports", "funds"], enabled: name === "fund", queryFn: votingApi.funds });
  const projects = useQuery({ queryKey: ["reports", "projects"], enabled: name === "project", queryFn: projectApi.list });
  if (name === "company") return <CompanyField label={label} value={value} onChange={onChange} />;
  if (name === "year") return <label>{label}<input type="number" min={1990} max={2100} value={value} onChange={(e) => onChange(e.target.value)} /></label>;
  if (name === "addon" || name === "sector") return null; // set by the Results page's link, never typed
  const options: [string, string][] = name === "fund" ? (funds.data ?? []).map((f) => [f.fund_id, f.name]) : (projects.data ?? []).map((p) => [p.project_id, p.name]);
  return (
    <label>{label}
      <Select value={value} onChange={onChange} options={[{ value: "", label: name === "fund" ? "All funds" : "Choose a project" }, ...options.map(([id, text]) => ({ value: id, label: text }))]} />
    </label>
  );
}

function RefusedReport({ error }: { error: Error & { misses?: ReportMiss[] } }) {
  return (
    <div className="error-text" role="alert">
      <p>{apiMessage(error)}</p>
      {error.misses?.length ? (
        <ul className="stdrep-misses">
          {error.misses.map((m, i) => <li key={i}>{m.where}: {m.text ? `"${m.text}"` : "nothing"}{m.expected ? `, the data says "${m.expected}"` : ""} ({m.reason})</li>)}
        </ul>
      ) : null}
    </div>
  );
}

/** What each report is for, and its icon, on the card that picks it. */
const ABOUT: Record<string, { icon: "Engagement" | "Review" | "Company" | "Results"; text: string }> = {
  stewardship: { icon: "Engagement", text: "Engagements, votes and results of one year" },
  "voting-season": { icon: "Review", text: "All votes of one season, for one fund or all" },
  company: { icon: "Company", text: "Everything about one company on a few pages" },
  "project-results": { icon: "Results", text: "The reviewed values of one Argus project" },
};
type Made = { report: string; name: string; at: string; blob: Blob };

/** `#/reports`, a document page of Agent ARP: pick one of the fixed reports, set it up, create its file. `?report=…&company=<id>` (or
 * `project=<id>`) picks the report and fills in its scope. `onSelection` takes what the side panel shows. */
export function StandardReports({ onSelection }: { onSelection?: (selection: PanelSelection | null) => void }) {
  const { search } = useLocation();
  const reports = useQuery(reportsQuery);
  const wanted = new URLSearchParams(search).get("report");
  const [picked, setPicked] = useState<string | null>(wanted);
  useEffect(() => { if (wanted) setPicked(wanted); }, [wanted, search]);
  const [made, setMade] = useState<Made[]>([]); // the files of this visit
  const report = reports.data?.find((r) => r.id === picked) ?? reports.data?.[0] ?? null;
  const done = report !== null && made.some((m) => m.report === report.id);
  const selection = useMemo<PanelSelection>(() => ({ title: "Steps and sources", tabs: {}, panes: [{ id: "steps", label: "Steps", content: (
    <div className="ag-pane">
      {done ? <StepList steps={[{ mark: "ok", text: "Read the current data" }, { mark: "ok", text: "Filled in the report layout" }, { mark: "ok", text: "Checked the figures against the data" }]} />
        : <p className="ag-lead">The steps of a report show up here once you create it.</p>}
    </div>
  ) }] }), [done]);
  useLayoutEffect(() => {
    onSelection?.(selection);
    return () => onSelection?.(null);
  }, [onSelection, selection]);

  if (reports.isError) return <LoadError what="The reports" error={reports.error} />;
  if (!reports.data) return <p className="ag-lead loading" role="status">Loading the reports…</p>;
  return (
    <>
      <p className="ag-lead">Fixed layout with the current data. The figures come from the data, not from a model.</p>
      <div className="sr-cards" role="group" aria-label="Standard reports">
        {reports.data.map((r) => (
          <button key={r.id} type="button" className="secondary sr-card" data-box="card" aria-label={r.title} aria-describedby={`sr-${r.id}`} aria-pressed={r === report} onClick={() => setPicked(r.id)}>
            <strong>{ABOUT[r.id] && <Icon name={ABOUT[r.id].icon} />}{r.title}</strong>
            <span id={`sr-${r.id}`}>{ABOUT[r.id]?.text}</span>
          </button>
        ))}
      </div>
      {report && <ReportForm key={`${report.id}${search}`} report={report} initial={initialScope(report.id, search)} onMade={(m) => setMade((all) => [m, ...all])} />}
      <section className="sr-made" aria-labelledby="sr-made-title">
        <h2 id="sr-made-title">Created here</h2>
        {made.length === 0 ? <p className="muted">Your reports appear here with a download button.</p> : (
          <div className="ag-rows ag-picker">
            <table aria-label="Files">
              <thead><tr><th>File</th><th>Created</th><th><span className="visually-hidden">Download</span></th></tr></thead>
              <tbody>
                {made.map((m, i) => (
                  <tr key={made.length - i}>
                    <td className="ag-file">{m.name}</td>
                    <td>{m.at}</td>
                    <td className="ag-num"><button type="button" onClick={() => saveBlob(m.blob, m.name)}><Icon name="Download" />Download</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

/** The scope a report starts with: this year where it needs one, and what the link names. */
function initialScope(id: string, search: string): Scope {
  const query = new URLSearchParams(search);
  const fixed: Scope = id === "stewardship" || id === "voting-season" ? { year: String(new Date().getFullYear()) } : {};
  if (query.get("report") !== id) return fixed;
  return { ...fixed, ...Object.fromEntries(["company", "project", "addon", "sector"].filter((k) => query.get(k)).map((k) => [k, query.get(k)!])) };
}

/** The picked report's settings; its button keeps its place while the file is made. */
function ReportForm({ report, initial, onMade }: { report: Report; initial: Scope; onMade: (m: Made) => void }) {
  const [scope, setScope] = useState<Scope>(initial);
  const [format, setFormat] = useState<Format>("pptx");
  const build = useMutation({
    mutationFn: async ({ f, scope }: { f: Format; scope: Scope }) => {
      const { blob, filename } = await fetchFile(`${API_BASE}/api/reports/standard/${report.id}`, { format: f, scope });
      return { report: report.id, name: filename ?? `${report.id}.${f}`, at: new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }), blob };
    },
    onSuccess: (m) => { saveBlob(m.blob, m.name); onMade(m); },
  });
  const missing = report.scope.some((f) => f.required && !scope[f.name]);
  return (
    <section className="ag-form" aria-label={report.title}>
      <h2>{report.title}</h2>
      <form onSubmit={(e) => { e.preventDefault(); build.mutate({ f: format, scope: Object.fromEntries(Object.entries(scope).filter(([, v]) => v)) }); }}>
        {report.scope.map((f) => <Field key={f.name} name={f.name} label={f.label} value={scope[f.name] ?? ""} onChange={(v) => setScope((s) => ({ ...s, [f.name]: v }))} />)}
        <div className="sr-file"><span id="sr-file">File</span>
          <div className="seg" role="group" aria-labelledby="sr-file">
            {FORMATS.map(([value, text]) => <button key={value} type="button" aria-pressed={format === value} onClick={() => setFormat(value)}>{text}</button>)}
          </div>
        </div>
        <button className="ag-btn secondary" disabled={missing || build.isPending} aria-busy={build.isPending}><Icon name="Report" />Create report</button>
      </form>
      {build.isError && <RefusedReport error={build.error} />}
    </section>
  );
}
