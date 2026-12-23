import type { ReactNode } from "react";
import { Link } from "react-router-dom";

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

/** Saving before a company is chosen: the button is there, and says what it waits for. */
export function SaveLater() {
  return (
    <div className="dk-actions">
      <button type="button" className="btn-primary" disabled aria-describedby="dk-waits">Save</button>
      <span id="dk-waits" className="muted">Choose a company first.</span>
    </div>
  );
}

/** Reads the notes or the files, or lets a person fill the fields in. */
export function ReadOrFill({ read, ready, missing, pending, onRead, onFill }: { read: string; ready: boolean | undefined; missing: boolean; pending: boolean; onRead: () => void; onFill: () => void }) {
  return (
    <>
      {ready === false && <p className="muted">No model is set up. Fill in by hand.</p>}
      <div className="dk-actions">
        <button type="button" className={ready ? "btn-primary" : "wg-button"} disabled={!ready || missing || pending} aria-busy={pending} onClick={onRead}>{read}</button>
        <button type="button" className={ready ? "wg-button" : "btn-primary"} disabled={pending} onClick={onFill}>Fill in by hand</button>
        <a className="wg-button" href="#/stewardiq">Cancel</a>
      </div>
    </>
  );
}
