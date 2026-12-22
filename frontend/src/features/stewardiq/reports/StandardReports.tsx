import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { API_BASE, downloadFile, type ReportMiss } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { projectApi } from "../../../lib/argusProjects";
import { companyListPage, companyLedger } from "../../data_hub/companies/api";
import { votingStatsApi } from "../proxybeacon/votingStats";

const FORMATS = [["pptx", "PowerPoint"], ["docx", "Word"], ["pdf", "PDF"], ["xlsx", "Excel"]] as const;
type Format = (typeof FORMATS)[number][0];
type Scope = Record<string, string>;
type Report = { id: string; title: string; scope: { name: string; label: string; required: boolean }[] };

const reportsQuery = { queryKey: ["reports", "standard"], queryFn: async () => unwrap(await typedApi.GET("/api/reports/standard")) as Report[] };

/** The company the scope names: typed by name, or arriving as an id from the "Export report" link. */
function CompanyField({ label, value, onChange }: { label: string; value: string; onChange: (id: string) => void }) {
  const [text, setText] = useState("");
  const named = useQuery({ queryKey: ["reports", "company-name", value], enabled: !!value && !text, queryFn: async () => (await companyLedger(value, "profile")).head.name });
  const found = useQuery({ queryKey: ["reports", "companies", text], enabled: text.length > 0, queryFn: () => companyListPage({ q: text, country: null, nace: null }, 0) });
  const shown = text || named.data || "";
  // The id is known once the search for the typed name has answered, and only for a name that matches exactly.
  useEffect(() => {
    if (text) onChange(found.data?.rows.find((r) => r.name.toLowerCase() === text.trim().toLowerCase())?.id ?? "");
  }, [text, found.data]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <label className="field-label">{label}
      <input type="search" list="stdrep-companies" value={shown} onChange={(e) => { setText(e.target.value); if (!e.target.value) onChange(""); }} placeholder="Start typing a company name" />
      <datalist id="stdrep-companies">{found.data?.rows.map((r) => <option key={r.id} value={r.name} />)}</datalist>
    </label>
  );
}

function Field({ name, label, value, onChange }: { name: string; label: string; value: string; onChange: (v: string) => void }) {
  const funds = useQuery({ queryKey: ["reports", "funds"], enabled: name === "fund", queryFn: votingStatsApi.funds });
  const projects = useQuery({ queryKey: ["reports", "projects"], enabled: name === "project", queryFn: projectApi.list });
  if (name === "company") return <CompanyField label={label} value={value} onChange={onChange} />;
  if (name === "year") return <label className="field-label">{label}<input type="number" min={1990} max={2100} value={value} onChange={(e) => onChange(e.target.value)} /></label>;
  if (name === "addon" || name === "sector") return null; // set by the Results page's link, never typed
  const options: [string, string][] = name === "fund" ? (funds.data ?? []).map((f) => [f.fund_id, f.name]) : (projects.data ?? []).map((p) => [p.project_id, p.name]);
  return (
    <label className="field-label">{label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{name === "fund" ? "All funds" : "Choose a project"}</option>
        {options.map(([id, text]) => <option key={id} value={id}>{text}</option>)}
      </select>
    </label>
  );
}

function RefusedReport({ error }: { error: Error & { misses?: ReportMiss[] } }) {
  return (
    <div className="error-text" role="alert">
      <p>{error.message}</p>
      {error.misses?.length ? (
        <ul className="stdrep-misses">
          {error.misses.map((m, i) => <li key={i}>{m.where}: {m.text ? `"${m.text}"` : "nothing"}{m.expected ? `, the data says "${m.expected}"` : ""} ({m.reason})</li>)}
        </ul>
      ) : null}
    </div>
  );
}

function ReportCard({ report, initial }: { report: Report; initial: Scope }) {
  const [scope, setScope] = useState<Scope>(initial); // the card is keyed by its link, so a new link starts a new card
  // the scope travels with the click: a mutationFn that reads it from the render is taken over in an effect, one render late
  const build = useMutation({
    mutationFn: ({ f, scope }: { f: Format; scope: Scope }) => downloadFile(`${API_BASE}/api/reports/standard/${report.id}`, `${report.id}.${f}`, { format: f, scope }),
  });
  const missing = report.scope.some((f) => f.required && !scope[f.name]);
  return (
    <section className="card stdrep-card" aria-labelledby={`stdrep-${report.id}`}>
      <h2 id={`stdrep-${report.id}`}>{report.title}</h2>
      {report.scope.map((f) => <Field key={f.name} name={f.name} label={f.label} value={scope[f.name] ?? ""} onChange={(v) => setScope((s) => ({ ...s, [f.name]: v }))} />)}
      <div className="stdrep-formats" role="group" aria-label={`${report.title} format`}>
        {FORMATS.map(([id, label]) => (
          <button key={id} type="button" className="secondary" disabled={missing || build.isPending} aria-busy={build.isPending && build.variables?.f === id} onClick={() => build.mutate({ f: id, scope })}>
            {build.isPending && build.variables?.f === id ? "Building…" : label}
          </button>
        ))}
      </div>
      {build.isError && <RefusedReport error={build.error as Error & { misses?: ReportMiss[] }} />}
    </section>
  );
}

/** `#/reports`: the four standard reports, each built from the data while you wait. `?report=…&company=<id>` (or `project=<id>`) fills in the scope. */
export function StandardReports() {
  const { search } = useLocation();
  const query = new URLSearchParams(search);
  const reports = useQuery(reportsQuery);
  const year = String(new Date().getFullYear());
  const initial = (id: string): Scope => {
    const fixed: Scope = id === "stewardship" || id === "voting-season" ? { year } : {};
    if (query.get("report") !== id) return fixed;
    return { ...fixed, ...Object.fromEntries(["company", "project", "addon", "sector"].filter((k) => query.get(k)).map((k) => [k, query.get(k)!])) };
  };
  return (
    <div className="page scr-page scr-flat stdrep-page">
      <header className="wb-head"><h1>Standard reports</h1><p className="muted"><a href="#/agent">Notes &amp; reports</a></p></header>
      <p className="muted">Four fixed reports, built from the data when you press a format. The figures come from the data, not from a model.</p>
      {reports.isError && <p className="error-text" role="alert">The reports could not be loaded: {reports.error.message}</p>}
      <div className="stdrep-grid">
        {reports.data?.map((r) => <ReportCard key={`${r.id}${search}`} report={r} initial={initial(r.id)} />)}
      </div>
    </div>
  );
}
