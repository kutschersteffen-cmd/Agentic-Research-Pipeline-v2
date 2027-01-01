import { useState, type ReactNode } from "react";
import { EvidencePane } from "../../../components/EvidencePane";
import { Icon } from "../../../components/Icon";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { librarySrc } from "../../../lib/originals";
import { addIdentifier, reason, schemeName, SCHEMES, undoChange, type Scheme } from "../master/queries";
import { acceptGap, reopenGap, setSector, SECTORS, type CompanyHit, type Hit, type LinkHit, type Rule, type ValueHit } from "./api";
import { NOT_HELD, isCompanyRule, isValueRule, knownFrom, valueLink, valueText } from "./text";

/** A row is settled: `text` says what happened, `undo` takes it back. Returns when the lists are read again. */
export type Done = (hit: Hit, text: string, undo?: () => Promise<unknown>) => Promise<unknown>;
type Props = { rule: Rule; hit: Hit; accepted: boolean; mayPrepare: boolean; onDone: Done; onClose: () => void };

const fact = (label: string, value: ReactNode) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>;

/** One row of a list in the right panel: its facts, what the rule means and what can be done about it. */
export function HitPanel({ rule, hit, accepted, mayPrepare, onDone, onClose }: Props) {
  const company = isCompanyRule(rule);
  const name = "name" in hit ? hit.name : hit.key;
  return (
    <SidePanel title={name} tab={company ? "Company" : "Row"} onClose={onClose}>
      <div className="dh-panel">
        {company ? <CompanyFacts rule={rule} hit={hit as CompanyHit} /> : isValueRule(rule) ? <ValueFacts hit={hit as ValueHit} /> : <OtherFacts hit={hit} />}
        <section><h3>What it means</h3><p>{rule.why}</p></section>
        {company ? <CompanyActions rule={rule} hit={hit as CompanyHit} accepted={accepted} mayPrepare={mayPrepare} onDone={onDone} /> : isValueRule(rule) ? <ValueSource hit={hit as ValueHit} /> : <p className="muted">A wrong row is corrected where it came from.</p>}
      </div>
    </SidePanel>
  );
}

function CompanyFacts({ rule, hit }: { rule: Rule; hit: CompanyHit }) {
  return (
    <dl className="lib-facts dh-facts">
      {fact("Country", hit.country ?? "Not known")}
      {fact("Number", rule.id === "company_has_official_id" ? "None" : hit.number ?? "None")}
      {rule.id === "company_has_sector" && fact("Sector", "None")}
      {fact("Held in", hit.held_in.join(", ") || NOT_HELD)}
      {hit.known_from && fact("Known from", knownFrom(hit))}
      {hit.reason && fact("Accepted", `${hit.reason} (${hit.by})`)}
    </dl>
  );
}

function ValueFacts({ hit }: { hit: ValueHit }) {
  return <dl className="lib-facts dh-facts">{fact("Company", hit.name)}{fact("Field", hit.field)}{fact("Period", hit.period_end ?? "–")}{fact("Value", valueText(hit))}{fact("Status", hit.status)}</dl>;
}

function OtherFacts({ hit }: { hit: Hit }) {
  const link = hit as LinkHit;
  return <dl className="lib-facts dh-facts">{fact("Row", hit.key)}{link.relation && fact("From", link.from)}{link.relation && fact("To", link.to)}</dl>;
}

/** The quote of a value with its document and page when there is one, and the one link to where it is corrected. */
function ValueSource({ hit }: { hit: ValueHit }) {
  const link = valueLink(hit);
  return (
    <>
      {hit.quote && <section><h3>From the document</h3><p className="muted">{[hit.document, hit.page ? `page ${hit.page}` : null].filter(Boolean).join(", ")}</p><EvidencePane sources={[{ title: hit.document ?? "Document", src: librarySrc(hit.doc_id), page: hit.page, quote: hit.quote }]} value={hit.value} /></section>}
      {!hit.quote && hit.document && <p className="muted">{hit.document}{hit.page ? `, page ${hit.page}` : ""}</p>}
      <span className="wg-actions"><a className="button-link btn-primary" href={link.href}><Icon name="Open elsewhere" />{link.label}</a></span>
    </>
  );
}

function CompanyActions({ rule, hit, accepted, mayPrepare, onDone }: { rule: Rule; hit: CompanyHit; accepted: boolean; mayPrepare: boolean; onDone: Done }) {
  const [asking, setAsking] = useState(false);
  const toMaster = <p><a href={`#/securityMaster?company=${encodeURIComponent(hit.key)}`}>Open in Security Master</a></p>;
  if (!mayPrepare) return toMaster;
  if (accepted) return <><TakeBack rule={rule} hit={hit} onDone={onDone} />{toMaster}</>;
  if (asking) return <AcceptForm rule={rule} hit={hit} onDone={onDone} onCancel={() => setAsking(false)} />;
  return (
    <>
      {rule.id === "company_has_sector" ? <SectorForm hit={hit} onDone={onDone} onAsk={() => setAsking(true)} /> : <NumberForm hit={hit} onDone={onDone} onAsk={() => setAsking(true)} />}
      {toMaster}
    </>
  );
}

/** A form that saves one thing; a refusal of the server stays in the form. */
function useSave(save: () => Promise<unknown>) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const run = async () => {
    setPending(true);
    setError(null);
    try { await save(); } catch (e) { setError(e as Error); }
    setPending(false);
  };
  return { pending, run, failure: error && <p className="error-text" role="alert">{reason(error)}</p> };
}

function NumberForm({ hit, onDone, onAsk }: { hit: CompanyHit; onDone: Done; onAsk: () => void }) {
  const [scheme, setScheme] = useState<Scheme>("LEI");
  const [value, setValue] = useState("");
  const { pending, run, failure } = useSave(async () => {
    const change = await addIdentifier(hit.key, { scheme, value: value.trim() });
    await onDone(hit, `${hit.name}: ${schemeName(scheme)} ${value.trim()} saved.`, () => undoChange(change.change_id));
  });
  return (
    <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); void run(); }}>
      <label className="wg-field">Kind<select value={scheme} onChange={(e) => setScheme(e.target.value as Scheme)}>{SCHEMES.map((s) => <option key={s} value={s}>{schemeName(s)}</option>)}</select></label>
      <label className="wg-field">Number<input type="text" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)} /></label>
      {failure}
      <span className="wg-actions">
        <button type="submit" className="btn-primary" disabled={!value.trim() || pending} aria-busy={pending}><Icon name="Save" />Save</button>
        <button type="button" className="wg-button" onClick={onAsk}>Accept with a reason</button>
      </span>
    </form>
  );
}

function SectorForm({ hit, onDone, onAsk }: { hit: CompanyHit; onDone: Done; onAsk: () => void }) {
  const [sector, setSector_] = useState("");
  const { pending, run, failure } = useSave(async () => {
    const change = await setSector(hit.key, sector);
    await onDone(hit, `${hit.name}: sector ${sector} saved.`, () => undoChange(change.change_id));
  });
  return (
    <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); void run(); }}>
      <label className="wg-field">Sector
        <select value={sector} onChange={(e) => setSector_(e.target.value)}><option value="">Choose a sector</option>{SECTORS.map((s) => <option key={s}>{s}</option>)}</select>
      </label>
      {failure}
      <span className="wg-actions">
        <button type="submit" className="btn-primary" disabled={!sector || pending} aria-busy={pending}><Icon name="Save" />Save</button>
        <button type="button" className="wg-button" onClick={onAsk}>Accept with a reason</button>
      </span>
    </form>
  );
}

function AcceptForm({ rule, hit, onDone, onCancel }: { rule: Rule; hit: CompanyHit; onDone: Done; onCancel: () => void }) {
  const [text, setText] = useState("");
  const { pending, run, failure } = useSave(async () => {
    await acceptGap(rule.id, hit.key, text.trim());
    await onDone(hit, `${hit.name} is accepted.`, () => reopenGap(rule.id, hit.key));
  });
  return (
    <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); void run(); }}>
      <label className="wg-field">Reason<textarea rows={3} required autoFocus placeholder="For example: private company, no public number" value={text} onChange={(e) => setText(e.target.value)} /></label>
      <p className="muted">The company then leaves the list. Your reason stays under Accepted.</p>
      {failure}
      <span className="wg-actions">
        <button type="submit" className="btn-primary" disabled={!text.trim() || pending} aria-busy={pending}><Icon name="Approve" />Accept</button>
        <button type="button" className="wg-button" onClick={onCancel}>Cancel</button>
      </span>
    </form>
  );
}

function TakeBack({ rule, hit, onDone }: { rule: Rule; hit: CompanyHit; onDone: Done }) {
  const { pending, run, failure } = useSave(async () => {
    await reopenGap(rule.id, hit.key);
    await onDone(hit, `${hit.name} is back on the list.`);
  });
  return <>{failure}<span className="wg-actions"><button type="button" className="wg-button" disabled={pending} aria-busy={pending} onClick={() => void run()}>Take back</button></span></>;
}
