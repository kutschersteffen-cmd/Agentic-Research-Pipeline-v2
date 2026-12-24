import { useDeferredValue, useState, type FormEvent } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Icon } from "../../../../components/Icon";
import { useMe } from "../../../../lib/reviewer";
import { deskApi, deskKeys } from "../deskApi";
import { nItems, reviewKeys, reviewsApi } from "../reviews";
import { dateText, errorDetail } from "../votes";
import { readPasted, type Found } from "./pasteText";

type Mode = "ticker" | "meeting" | "paste";
const MODES: [Mode, string][] = [["ticker", "By ticker"], ["meeting", "Choose a meeting"], ["paste", "Paste text"]];

/** Where a load of filings starts: a ticker, a meeting ARP knows, or text pasted to see what its patterns find. Reading is for analysts. */
export function LoadFilings() {
  const me = useMe();
  const [mode, setMode] = useState<Mode>("ticker");
  const canLoad = me != null && me.role !== "viewer";
  return (
    <section className="dk-load" aria-label="Load SEC filings">
      <div className="dk-head">
        <h2><Icon name="Search" />Load SEC filings (DEF 14A + 10-K + 10-Q)</h2>
        <div className="dk-seg" role="group" aria-label="How to load">
          {MODES.map(([id, label]) => <button key={id} type="button" aria-pressed={mode === id} onClick={() => setMode(id)}>{label}</button>)}
        </div>
      </div>
      {mode === "ticker" && <ByTicker canLoad={canLoad} />}
      {mode === "meeting" && <ChooseMeeting canLoad={canLoad} />}
      {mode === "paste" && <PasteText />}
    </section>
  );
}

/** Starts a load; a finished meeting opens at once, one that runs shows as a line of the table. */
function useStart() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: deskApi.loadFilings,
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: deskKeys.filings });
      if (r.status === "done") navigate(`/proxybeacon/research?meeting=${encodeURIComponent(r.meeting_id)}`);
    },
  });
}

function ByTicker({ canLoad }: { canLoad: boolean }) {
  const [ticker, setTicker] = useState("");
  const start = useStart();
  const submit = (e: FormEvent) => { e.preventDefault(); if (ticker.trim()) start.mutate({ ticker: ticker.trim().toUpperCase() }); };
  return (
    <form className="dk-form" onSubmit={submit}>
      <input type="text" aria-label="US ticker" placeholder="Enter a US ticker (for example NVDA, META, CVX)…" value={ticker} onChange={(e) => setTicker(e.target.value)} />
      <button type="submit" disabled={!canLoad || start.isPending} aria-busy={start.isPending}><Icon name={start.isPending ? "Running" : "Upload"} />{start.isPending ? "Loading…" : "Load filings"}</button>
      {!canLoad && <p className="pd-quiet dk-wide">Loading filings needs the analyst role.</p>}
      {start.isError && <p className="error-text dk-wide" role="alert">{errorDetail(start.error)}</p>}
      {start.data && start.data.status !== "done" && <p className="pd-quiet dk-wide" role="status">The load runs. Its steps show in the table below.</p>}
    </form>
  );
}

function ChooseMeeting({ canLoad }: { canLoad: boolean }) {
  const [company, setCompany] = useState("");
  const asked = useDeferredValue(company.trim());
  const list = useQuery({ queryKey: reviewKeys.loadable(asked), queryFn: () => reviewsApi.loadable(asked), placeholderData: keepPreviousData });
  const start = useStart();
  return (
    <div className="dk-choose">
      <p className="pd-quiet">ARP fetches the proxy statement the company filed before the meeting, its 10-K and its newest 10-Q, and reads the facts. This takes a few minutes.</p>
      <input type="search" aria-label="Company" placeholder="Part of the company name" value={company} onChange={(e) => setCompany(e.target.value)} />
      {start.isError && <p className="error-text" role="alert">{errorDetail(start.error)}</p>}
      <div className="pd-scroll scroll-box dk-pick" tabIndex={0} role="region" aria-label="Meetings without research">
        <table className="pd-table">
          <tbody>
            {list.data?.map((m) => (
              <tr key={m.meeting_id}>
                <td><strong>{m.company_name}</strong><span className="pd-quiet pd-line">{m.meeting_date ? dateText(m.meeting_date) : "No date"}, {nItems(m.items)}</span></td>
                <td className="pd-n">
                  <button type="button" className="secondary" disabled={!canLoad || start.isPending} aria-label={`Load ${m.company_name}, ${m.meeting_date ? dateText(m.meeting_date) : "no date"}`} onClick={() => start.mutate({ meeting_id: m.meeting_id })}>Load</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {list.isPending && <p className="pd-quiet loading">Loading meetings…</p>}
        {list.data?.length === 0 && <p className="pd-quiet">No meeting to load. ARP reads the proxy statements (DEF 14A) of companies that file with the SEC.</p>}
      </div>
    </div>
  );
}

function PasteText() {
  const [text, setText] = useState("");
  const [found, setFound] = useState<Found[] | null>(null);
  return (
    <form className="dk-paste" onSubmit={(e) => { e.preventDefault(); setFound(readPasted(text)); }}>
      <textarea rows={4} aria-label="Text of the filing" value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste an excerpt from a DEF 14A or 10-K (for example “75% independent, CEO pay $56.0 million, pay ratio 420:1, non-audit fees 18%”)…" />
      <div><button type="submit" disabled={text.trim().length < 20}><Icon name="Research" />Read the text</button> <span className="pd-quiet">The text is read in this browser with fixed patterns. Nothing is stored.</span></div>
      {found && (
        <dl className="dk-found" aria-label="What was found">
          {found.map(([label, value]) => <div key={label} data-box="card" data-missing={value ? undefined : true}><dt>{label}</dt><dd>{value ?? "Not found"}</dd></div>)}
        </dl>
      )}
    </form>
  );
}
