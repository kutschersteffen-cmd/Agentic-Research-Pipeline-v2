import { useContext, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { AsksItself } from "./DeskForm";

/** What a stored contact changed, and where to go from here. */
export function Stored({ rows, links }: { rows: [what: string, now: ReactNode][]; links: [label: string, href: string][] }) {
  return (
    <>
      <h2>Saved</h2>
      <dl className="dk-saved">{rows.map(([what, now]) => <div key={what}><dt>{what}</dt><dd>{now}</dd></div>)}</dl>
      <div className="dk-actions">{links.map(([label, href]) => <Link key={label} className="wg-button" to={href.slice(1)}>{label}</Link>)}</div>
    </>
  );
}

/** The next buttons before a company is chosen: they are there, and say what they wait for. */
export function ChooseFirst({ read }: { read: string }) {
  return (
    <div className="dk-actions">
      <button type="button" className="btn-primary" disabled aria-describedby="dk-waits">{read}</button>
      <button type="button" className="wg-button" disabled aria-describedby="dk-waits">Fill in by hand</button>
      <span id="dk-waits" className="muted">Choose a company first.</span>
    </div>
  );
}

/** Reads the notes or the files, or lets a person fill the fields in. */
export function ReadOrFill({ read, ready, missing, pending, onRead, onFill }: { read: string; ready: boolean | undefined; missing: boolean; pending: boolean; onRead: () => void; onFill: () => void }) {
  const asking = useContext(AsksItself);
  return (
    <>
      {ready === false && <p className="muted">No model is set up. Fill in by hand.</p>}
      <div className="dk-actions">
        <button type="button" className={ready ? "btn-primary" : "wg-button"} disabled={!ready || missing || pending} aria-busy={pending} onClick={onRead}>{read}</button>
        <button type="button" className={ready ? "wg-button" : "btn-primary"} disabled={pending} onClick={onFill}>Fill in by hand</button>
        <a className="wg-button" href="#/stewardiq" onClick={asking?.release}>Cancel</a>
      </div>
    </>
  );
}
