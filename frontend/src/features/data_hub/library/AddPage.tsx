import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useDebounced } from "../../../lib/useDebounced";
import { companyListPage } from "../companies/api";
import { addDocument, checkDocument, documentReading, type Check, type Reading, type Source } from "./api";
import { documentHref, KINDS } from "./format";
import "./library.css";

const ACCEPT = ".pdf,.docx,.xlsx,.html,.htm";
const POLL_MS = 1500;
const FIRST_YEAR = 1990;
type Company = { id: string; name: string };
type Entry = { key: number; name: string; source: Source; check?: Check; failed?: string; company: Company | null; kind: string; year: string; adding?: boolean; reading?: Reading };

const ready = (e: Entry) => !!e.check && !e.check.problem && !e.reading && !!e.company && !!e.kind && yearOk(e.year);
const yearOk = (year: string) => year === "" || (/^\d{4}$/.test(year) && Number(year) >= FIRST_YEAR && Number(year) <= 2100);
const plain = (err: unknown) => String((err as Error).message).replace(/^\d{3}: /, "");
let nextKey = 0;

/** `#/library/add` (spec data-hub, decision 36): choose files or give a web address, confirm company, kind and year, and see them read. */
export function AddPage() {
  const client = useQueryClient();
  const [from, setFrom] = useState<"file" | "web">("file");
  const [url, setUrl] = useState("");
  const [over, setOver] = useState(false);
  const [entries, setEntries] = useState<Entry[]>([]);
  const patch = (key: number, next: Partial<Entry>) => setEntries((all) => all.map((e) => (e.key === key ? { ...e, ...next } : e)));

  async function take(sources: Source[]) {
    const added = sources.map((source): Entry => ({ key: nextKey++, source, name: typeof source === "string" ? source : source.name, company: null, kind: "", year: "" }));
    setEntries((all) => [...all, ...added]);
    for (const entry of added) { // one after the other: a check reads the file on the server
      try {
        const check = await checkDocument(entry.source);
        patch(entry.key, { check, name: check.name, kind: check.kind ?? "", year: check.year ? String(check.year) : "", company: check.company_id ? { id: check.company_id, name: check.company ?? check.company_id } : null });
      } catch (err) {
        patch(entry.key, { failed: plain(err) });
      }
    }
  }

  async function add() {
    for (const entry of entries.filter(ready)) {
      patch(entry.key, { adding: true });
      try {
        patch(entry.key, { adding: false, reading: await addDocument(entry.source, entry.company!.id, entry.kind, entry.year) });
      } catch (err) {
        patch(entry.key, { adding: false, failed: plain(err) });
      }
    }
    await client.invalidateQueries({ queryKey: ["library"] });
  }

  const toAdd = entries.filter(ready).length;
  const busy = entries.some((e) => e.adding);
  return (
    <div className="page wb-page lib-page">
      <header><div className="page-bar"><h1>Add document</h1></div></header>
      <p className="page-what"><a href="#/library">Back to Data Library</a></p>
      <fieldset className="seg co-scope lib-from">
        <legend className="visually-hidden">Where the document comes from</legend>
        <label><input type="radio" name="library-from" checked={from === "file"} onChange={() => setFrom("file")} />File</label>
        <label><input type="radio" name="library-from" checked={from === "web"} onChange={() => setFrom("web")} />Web address</label>
      </fieldset>
      {from === "file" ? (
        <label className="lib-drop" data-over={over || undefined} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); void take([...e.dataTransfer.files]); }}>
          <span>Drop one or more files here, or <u>choose files</u></span>
          <span className="muted">PDF, Word, Excel and HTML</span>
          <input type="file" className="visually-hidden" aria-label="Choose files" multiple accept={ACCEPT} onChange={(e) => { const files = [...(e.target.files ?? [])]; e.target.value = ""; void take(files); }} />
        </label>
      ) : (
        <form className="wb-toolbar" onSubmit={(e) => { e.preventDefault(); if (url.trim()) { void take([url.trim()]); setUrl(""); } }}>
          <input className="wb-search" type="url" required aria-label="Web address" placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} />
          <button type="submit" className="secondary">Read address</button>
        </form>
      )}
      {entries.length > 0 && (
        <>
          <ul className="lib-entries scroll-box" aria-label="Documents to add">
            {entries.map((e) => <EntryRow key={e.key} entry={e} locked={busy} onChange={(next) => patch(e.key, next)} onRemove={() => setEntries((all) => all.filter((x) => x.key !== e.key))} />)}
          </ul>
          {(toAdd > 0 || busy) && <button type="button" disabled={busy} aria-busy={busy} onClick={() => void add()}>{busy ? "Adding…" : `Add ${toAdd === 1 ? "document" : `${toAdd} documents`}`}</button>}
        </>
      )}
    </div>
  );
}

function EntryRow({ entry, locked, onChange, onRemove }: { entry: Entry; /** While files are added: what is sent is what stood here. */ locked: boolean; onChange: (next: Partial<Entry>) => void; onRemove: () => void }) {
  const problem = entry.failed ?? entry.check?.problem;
  const existing = entry.check?.existing;
  return (
    <li>
      <div className="lib-entry-name">
        <b>{entry.name}</b>
        {!entry.reading && <button type="button" className="link-button" aria-label={`Remove ${entry.name}`} disabled={locked} onClick={onRemove}>Remove</button>}
      </div>
      {entry.reading ? <Progress start={entry.reading} />
        : problem ? <p role="alert">{problem} {existing && <a href={documentHref(existing.doc_id)}>Open existing</a>}</p>
        : !entry.check ? <p className="muted loading" role="status">Reading the first pages…</p>
        : (
          <fieldset className="lib-confirm" disabled={locked}>
            <CompanyField value={entry.company} onChange={(company) => onChange({ company })} />
            <label>Kind
              <select value={entry.kind} onChange={(e) => onChange({ kind: e.target.value })}>
                <option value="">Choose</option>
                {KINDS.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
              </select>
            </label>
            <label>Year
              <input inputMode="numeric" maxLength={4} value={entry.year} aria-invalid={!yearOk(entry.year)} onChange={(e) => onChange({ year: e.target.value.trim() })} />
            </label>
            {(!entry.company || !entry.kind) && <p className="lib-status" data-tone="person">{!entry.company ? "Which company?" : "Which kind?"}</p>}
          </fieldset>
        )}
    </li>
  );
}

/** The company ARP recognised, or a search over all companies of the registry. */
function CompanyField({ value, onChange }: { value: Company | null; onChange: (company: Company | null) => void }) {
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 250);
  const found = useQuery({ queryKey: ["library-company", q], queryFn: () => companyListPage({ q, country: null, nace: null }, 0), enabled: !value && q.length > 1 });
  if (value) return <div className="lib-company"><span>Company</span><span><b>{value.name}</b> <button type="button" className="link-button" onClick={() => { setTyped(""); onChange(null); }}>Change</button></span></div>;
  return (
    <div className="lib-company">
      <label>Company
        <input type="search" placeholder="Name, ticker or ISIN" value={typed} onChange={(e) => setTyped(e.target.value)} />
      </label>
      {q.length > 1 && found.data && (
        <ul className="lib-company-hits">
          {found.data.rows.map((c) => <li key={c.id}><button type="button" className="link-button" onClick={() => onChange({ id: c.id, name: c.name })}>{c.name}</button></li>)}
          {found.data.rows.length === 0 && <li className="muted">No company matches.</li>}
        </ul>
      )}
      {found.isError && <span className="error-text" role="alert">The companies could not be read.</span>}
    </div>
  );
}

function Progress({ start }: { start: Reading }) {
  const client = useQueryClient();
  const state = useQuery({
    queryKey: ["library-reading", start.doc_id], initialData: start, initialDataUpdatedAt: 0,
    queryFn: async () => {
      const now = await documentReading(start.doc_id);
      if (now.status !== "reading") void client.invalidateQueries({ queryKey: ["library"] });
      return now;
    },
    refetchInterval: (query) => (query.state.data?.status === "reading" ? POLL_MS : false),
  });
  const now = state.data;
  if (now.status === "ready") return <p role="status">Ready. <a href={documentHref(now.doc_id)}>Open document</a></p>;
  if (now.status === "failed") return <p role="alert">{now.error}</p>;
  return (
    <div className="lib-progress" role="status">
      <span className="lib-status" data-tone="run">{now.pages ? `${now.pages_read} of ${now.pages} pages` : "Reading"}</span>
      {now.pages && <progress max={now.pages} value={now.pages_read} aria-label="Pages read" />}
      <span className="muted">You can leave this page. Reading goes on.</span>
    </div>
  );
}
