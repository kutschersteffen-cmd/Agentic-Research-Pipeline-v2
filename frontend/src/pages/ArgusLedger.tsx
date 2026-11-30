import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { errorDetail } from "../lib/barrier";
import { cellText, ledgerCsv, ledgerHref, ledgerYears } from "../lib/argusLedger";
import { flowReviewHref } from "../lib/argusFlow";
import type { Ledger, LedgerCompany } from "../types";

const MIN_LETTERS = 2;

/** `Switch company: name, ticker, LEI`: three letters list the companies of Argus runs that match. */
function CompanySwitch() {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<LedgerCompany[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0); // only the newest search's answer is shown
  const typed = q.trim();

  useEffect(() => {
    const n = ++latest.current;
    if (typed.length < MIN_LETTERS) { setHits(null); return; }
    api.searchArgusLedger(typed).then(
      (r) => { if (n === latest.current) { setHits(r); setError(null); } },
      (err) => { if (n === latest.current) setError(errorDetail(err as Error)); },
    );
  }, [typed]);

  return (
    <div className="argus-ledger-switch">
      <input type="search" aria-label="Switch company: name, ticker, LEI" placeholder="Switch company: name, ticker, LEI" value={q} onChange={(e) => setQ(e.target.value)} />
      {error && <p className="error-text" role="alert">{error}</p>}
      {hits && (
        <ul aria-label="Matching companies">
          {hits.length === 0 && <li className="muted">No company of an Argus run matches.</li>}
          {hits.map((c) => (
            <li key={c.company_id}>
              <a href={ledgerHref(c.company_id)}>{c.name}</a>{c.ticker && <span className="muted mono"> {c.ticker}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function download(l: Ledger) {
  const href = URL.createObjectURL(new Blob([ledgerCsv(l) + "\n"], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = href;
  link.download = `${l.company_id}-ledger.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

function LedgerTable({ ledger }: { ledger: Ledger }) {
  const years = ledgerYears(ledger);
  const [questions, setQuestions] = useState<Map<string, string>>(new Map());
  // a transition-plan indicator's field name is its id: Results shows its question, and so does the ledger
  useEffect(() => {
    let live = true;
    api.getTransitionPlanIndicators().then((l) => { if (live) setQuestions(new Map(l.map((i) => [i.identifier, i.question]))); }, () => {});
    return () => { live = false; };
  }, []);
  const rows = [...ledger.rows].sort((a, b) => Number(questions.has(a.field)) - Number(questions.has(b.field))); // the figures first
  return (
    <section className="card argus-ledger-values" aria-labelledby="ledger-values">
      <h2 id="ledger-values">Approved values over time</h2>
      <p className="help-text">Only approved values. The newest run wins.</p>
      {ledger.rows.length === 0 ? (
        <p className="muted">No value of this company has been approved yet.</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table" aria-labelledby="ledger-values">
            <thead>
              <tr>
                <th scope="col">FIELD</th>
                {years.map((y) => <th key={y} scope="col" className="num">{y}</th>)}
                <th scope="col">CHANGE</th>
                <th scope="col">LAST RUN</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.field}>
                  <td className="argus-ledger-field">{questions.get(r.field) ? <>{questions.get(r.field)} <span className="mono muted">{r.field}</span></> : r.field}</td>
                  {years.map((y) => {
                    const open = r.values[y] === null || r.values[y] === undefined;
                    return <td key={y} className={open ? "num await-text" : "num mono"}>{cellText(r.values[y])}</td>;
                  })}
                  <td className="mono">{r.change ?? "–"}</td>
                  <td className="muted">{r.last_run}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function LedgerRuns({ ledger }: { ledger: Ledger }) {
  return (
    <section className="card argus-ledger-runs" aria-labelledby="ledger-runs">
      <h2 id="ledger-runs">Runs with {ledger.name} <span className="muted mono">{ledger.runs.length}</span></h2>
      {ledger.runs.length === 0 ? <p className="muted">No run holds an approved value of this company.</p> : (
        <ul>
          {ledger.runs.map((r) => (
            <li key={r.run_id}>
              <span>{r.label}</span>
              <span className="muted">{r.date}</span>
              <a href={flowReviewHref(null, r.run_id)}>Open</a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** #/argus/ledger[/<company>]: one company's approved values by year across all Argus runs. Reads only. */
export function ArgusLedger({ companyId }: { companyId: string | null }) {
  const [ledger, setLedger] = useState<Ledger | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLedger(null);
    setError(null);
    if (!companyId) return;
    let live = true;
    api.getArgusLedger(companyId).then(
      (l) => { if (live) setLedger(l); },
      (err) => { if (live) setError(errorDetail(err as Error)); },
    );
    return () => { live = false; };
  }, [companyId]);

  return (
    <div className="page hub argus-ledger">
      <div className="argus-ledger-head">
        <div>
          <p className="argus-kicker">COMPANY LEDGER</p>
          <h1>{ledger ? ledger.name : companyId ? "Company ledger" : "Choose a company"}</h1>
        </div>
        <div className="argus-ledger-actions">
          <CompanySwitch />
          {ledger && <button type="button" className="secondary" onClick={() => download(ledger)}>Download CSV</button>}
        </div>
      </div>
      {!companyId && <p className="help-text">Pick a company to see the values people approved for it, year by year, across all Argus runs.</p>}
      {error && <p className="error-text" role="alert">The ledger could not be loaded: {error}.</p>}
      {companyId && !ledger && !error && <p className="muted" role="status">Loading…</p>}
      {ledger && (
        <div className="argus-ledger-grid">
          <LedgerTable ledger={ledger} />
          <LedgerRuns ledger={ledger} />
        </div>
      )}
    </div>
  );
}
