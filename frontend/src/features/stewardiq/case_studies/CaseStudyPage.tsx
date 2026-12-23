import "../../../styles/caseStudies.css";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMe } from "../../../lib/reviewer";
import { errorDetail } from "../proxybeacon/votes";
import {
  Changed, FORMATS, LIMITS, caseStudyApi, caseStudyKeys, isEditor, problemLine, releaseBlock,
  type CaseStudyState, type Content, type Figure, type FigureChoice, type Format, type Part, type Problem,
} from "./caseStudies";

const fmt = (n: number | null, unit: string | null) => (n === null ? "–" : `${n.toLocaleString("en-GB", { maximumFractionDigits: 2 })}${unit ? ` ${unit}` : ""}`);

/** The engagement itself: its open or closed issue, in the context panel of the Engagements page. */
const engagementLink = (companyId: string, issueId: string) => `#/engagements?company=${encodeURIComponent(companyId)}&issue=${encodeURIComponent(issueId)}`;

function Gap({ label, canEdit, href }: { label: string; canEdit: boolean; href: string }) {
  return (
    <p className="cs-gap" role="note">
      {label} is missing from the record. {canEdit ? "Write it here, or " : ""}<a href={href}>{canEdit ? "fill it in on the engagement" : "Fill it in on the engagement"}</a>.
    </p>
  );
}

/** One text part: the text (or the amber gap), and for an editor the form to change it and the way back to the record. The form stays
 * open until the server has saved; when someone saved first, it shows their text beside the editor's own. */
function TextPart({ part, label, text, overridden, canEdit, onSave, saving, gapHref }: {
  part: Part; label: string; text: string; overridden: boolean; canEdit: boolean; saving: boolean; gapHref: string;
  onSave: (value: string | null, done: () => void) => void;
}) {
  const [draft, setDraft] = useState<{ value: string; base: string } | null>(null);
  const shown = part === "theme" ? text.replace(/_/g, " ") : text;
  return (
    <div className="cs-part" data-part={part}>
      <h3>{label}</h3>
      {!draft && (text.trim() ? <p className="cs-text">{shown}</p> : <Gap label={label} canEdit={canEdit} href={gapHref} />)}
      {draft && (
        <form onSubmit={(e) => { e.preventDefault(); onSave(draft.value, () => setDraft(null)); }}>
          <textarea aria-label={label} value={draft.value} rows={part === "theme" ? 1 : 5} maxLength={LIMITS[part]} onChange={(e) => setDraft({ ...draft, value: e.target.value })} />
          <span className="muted cs-count">{draft.value.length} / {LIMITS[part]}</span>
          {text !== draft.base && <p className="cs-gap" role="note">Someone saved this part first. Their text: {text || "(empty)"}</p>}
          <span className="cs-actions">
            <button type="submit" disabled={saving} aria-busy={saving}>Save</button>
            <button type="button" className="secondary" onClick={() => setDraft(null)}>Cancel</button>
          </span>
        </form>
      )}
      {canEdit && !draft && (
        <span className="cs-actions">
          <button type="button" className="secondary" aria-label={`Edit ${label}`} onClick={() => setDraft({ value: text, base: text })}>Edit</button>
          {overridden && <button type="button" className="secondary" disabled={saving} aria-busy={saving} onClick={() => onSave(null, () => undefined)}>Back to the record</button>}
        </span>
      )}
    </div>
  );
}

function FigureBox({ figure, problems, canEdit, saving, onSave }: {
  figure: Figure | null; problems: Problem[]; canEdit: boolean; saving: boolean; onSave: (choice: FigureChoice | null, done: () => void) => void;
}) {
  const [form, setForm] = useState<{ field: string; basis: string; from: string; to: string } | null>(null);
  const start = () => setForm({ field: figure?.field_id ?? "", basis: figure?.basis ?? "", from: String(figure?.from.year ?? ""), to: String(figure?.to.year ?? "") });
  const mine = problems.filter((p) => p.part === "figure");
  return (
    <div className="cs-part cs-figure" data-part="figure">
      <h3>Before and after</h3>
      {figure && (
        <dl className="cs-figures">
          {[figure.from, figure.to].map((s, i) => (
            <div key={i}><dt>{i === 0 ? "Before" : "After"} {s.year}</dt><dd>{fmt(s.value, s.unit)}<span className="muted">{s.source}</span></dd></div>
          ))}
          <div><dt>Change</dt><dd>{figure.change}</dd></div>
        </dl>
      )}
      {!figure && mine.length === 0 && <p className="muted">No figure chosen.</p>}
      {mine.map((p) => <p key={p.value} className="cs-gap" role="note">{problemLine(p)}</p>)}
      {canEdit && !form && (
        <span className="cs-actions">
          <button type="button" className="secondary" onClick={start}>{figure || mine.length ? "Change figure" : "Choose figure"}</button>
          {(figure || mine.length > 0) && <button type="button" className="secondary" disabled={saving} aria-busy={saving} onClick={() => onSave(null, () => undefined)}>Remove figure</button>}
        </span>
      )}
      {form && (
        <form className="eng-form" onSubmit={(e) => { e.preventDefault(); onSave({ field_id: form.field.trim(), basis: form.basis.trim(), year_from: Number(form.from), year_to: Number(form.to) }, () => setForm(null)); }}>
          <label>Ledger field<input value={form.field} onChange={(e) => setForm({ ...form, field: e.target.value })} /></label>
          <label>Basis (if the field has several)<input value={form.basis} onChange={(e) => setForm({ ...form, basis: e.target.value })} /></label>
          <label>Year before<input inputMode="numeric" value={form.from} onChange={(e) => setForm({ ...form, from: e.target.value })} /></label>
          <label>Year after<input inputMode="numeric" value={form.to} onChange={(e) => setForm({ ...form, to: e.target.value })} /></label>
          <p className="muted cs-hint">The field id as the ledger has it, for example scope1. A wrong id gives the same "no value" problem as a field without data.</p>
          <button type="submit" disabled={saving || !form.field.trim() || !/^\d{4}$/.test(form.from) || !/^\d{4}$/.test(form.to)} aria-busy={saving}>Save figure</button>
          <button type="button" className="secondary" onClick={() => setForm(null)}>Cancel</button>
        </form>
      )}
    </div>
  );
}

function Release({ state, anonymous }: { state: CaseStudyState; anonymous: boolean }) {
  const me = useMe();
  const qc = useQueryClient();
  const key = caseStudyKeys.one(state.company_id, state.issue_id);
  const slot = anonymous ? state.anonymous : state.named;
  const [checked, setChecked] = useState(false);
  const done = (next: CaseStudyState) => {
    qc.setQueryData(key, next);
    void qc.invalidateQueries({ queryKey: caseStudyKeys.list });
  };
  // A release refused because the text changed meanwhile: read the case study again, so the next click has the new hash.
  const release = useMutation({
    mutationFn: () => caseStudyApi.release(state.company_id, state.issue_id, { content_sha256: slot.content_sha256, anonymous, identity_checked: checked }),
    onSuccess: done,
    onError: () => void qc.invalidateQueries({ queryKey: key }),
  });
  const withdraw = useMutation({ mutationFn: () => caseStudyApi.withdraw(state.company_id, state.issue_id, anonymous), onSuccess: done });
  const download = useMutation({ mutationFn: (f: Format) => caseStudyApi.file(state.company_id, state.issue_id, f, anonymous) });
  const released = slot.released;
  const current = released?.content_sha256 === slot.content_sha256; // nothing to release again
  const block = releaseBlock(me, state.authors, slot.problems);
  const error = release.error ?? withdraw.error ?? download.error;
  return (
    <section aria-labelledby="cs-release" className="cs-side">
      <h3 id="cs-release">Release</h3>
      {released ? <p>Released {released.at.slice(0, 10)} by {released.by}.</p> : <p className="muted">Not released.</p>}
      {released?.record_changed && <p className="cs-gap" role="note">The record has changed since the release.</p>}
      {released && !current && <p className="cs-gap" role="note">The text was changed after the release. The files hold the released version.</p>}
      {current ? <p className="muted">The released version is the current text.</p> : block ? <p className="muted">{block}</p> : (
        <>
          {anonymous && <label className="cs-check"><input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />I checked that nothing in the text points to the company</label>}
          <button type="button" disabled={release.isPending || (anonymous && !checked)} aria-busy={release.isPending} onClick={() => release.mutate()}>Release</button>
        </>
      )}
      {released && me?.role === "approver" && <button type="button" className="secondary" disabled={withdraw.isPending} aria-busy={withdraw.isPending} onClick={() => withdraw.mutate()}>Withdraw the release</button>}
      {error && <p className="error-text" role="alert">{errorDetail(error)}</p>}
      <span className="cs-actions">
        {FORMATS.map(([f, label]) => (
          <button key={f} type="button" className="secondary" disabled={!released || download.isPending} aria-busy={download.isPending} title={released ? undefined : "Release it first"} onClick={() => download.mutate(f)}>{label}</button>
        ))}
      </span>
    </section>
  );
}

/** `#/engagements/case-studies/<company_id>/<issue_id>`: the case study as the file lays it out, each part editable in place. */
export function CaseStudyPage({ companyId, issueId }: { companyId: string; issueId: string }) {
  const me = useMe();
  const qc = useQueryClient();
  const key = caseStudyKeys.one(companyId, issueId);
  const query = useQuery({ queryKey: key, queryFn: () => caseStudyApi.get(companyId, issueId) });
  const [anonymous, setAnonymous] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (body: Parameters<typeof caseStudyApi.edit>[2]) => caseStudyApi.edit(companyId, issueId, body),
    onSuccess: (next) => { setNotice(null); qc.setQueryData(key, next); void qc.invalidateQueries({ queryKey: caseStudyKeys.list }); },
    onError: (err) => { if (err instanceof Changed) { qc.setQueryData(key, err.state); setNotice(err.message); } },
  });
  const state = query.data;
  if (!state) return <section className="cs">{query.isError ? <p className="error-text" role="alert">{errorDetail(query.error)}</p> : <p className="muted loading" role="status">Loading…</p>}</section>;

  const slot = anonymous ? state.anonymous : state.named;
  const c: Content = slot.content;
  const canEdit = isEditor(me) && !anonymous;
  const gapHref = engagementLink(companyId, issueId);
  const saveText = (part: Part) => (value: string | null, done: () => void) => save.mutate({ version: state.version, texts: { [part]: value } }, { onSuccess: done });
  const part = (p: Exclude<Part, "theme">, label: string) => (
    <TextPart part={p} label={label} text={c[p]} overridden={state.overridden.includes(p)} canEdit={canEdit} saving={save.isPending} gapHref={gapHref} onSave={saveText(p)} />
  );
  return (
    <section className="cs" aria-labelledby="cs-title">
      <p><a href="#/engagements/case-studies">All case studies</a></p>
      <header className="cs-head">
        <h2 id="cs-title">{c.header.company}</h2>
        <p className="muted">{c.header.status}, {c.header.period}</p>
        <TextPart key={String(anonymous)} part="theme" label="Theme" text={c.header.theme} overridden={state.overridden.includes("theme")} canEdit={canEdit} saving={save.isPending} gapHref={gapHref} onSave={saveText("theme")} />
      </header>
      <div className="st-seg cs-mode" role="group" aria-label="Version">
        <button type="button" aria-pressed={!anonymous} onClick={() => setAnonymous(false)}>Named</button>
        <button type="button" aria-pressed={anonymous} onClick={() => setAnonymous(true)}>Anonymous</button>
      </div>
      {anonymous && isEditor(me) && <p className="muted">The anonymous version follows the named texts. Change them in the named version.</p>}
      {notice && <p className="cs-gap" role="alert">{notice}</p>}
      {save.isError && !(save.error instanceof Changed) && <p className="error-text" role="alert">{errorDetail(save.error)}</p>}
      <div className="cs-layout">
        <div className="cs-page" key={String(anonymous)}>
          <div className="cs-col">
            {part("reason", "Reason")}
            {part("goal", "Goal")}
            {part("next_step", "Next step")}
          </div>
          <div className="cs-col">
            <div className="cs-part" data-part="timeline">
              <h3>Timeline</h3>
              <ul className="cs-timeline">{c.timeline.map((e, i) => <li key={i}><span className="muted">{e.date}</span> {e.text}</li>)}</ul>
              {c.timeline_more && <p className="muted">{c.timeline_more}</p>}
            </div>
            {part("result", "Result")}
          </div>
          <FigureBox figure={c.figure} problems={slot.problems} canEdit={canEdit && state.linked} saving={save.isPending}
            onSave={(choice, done) => save.mutate({ version: state.version, figure: choice }, { onSuccess: done })} />
        </div>
        <aside className="cs-aside" aria-label="Checks and release">
          <section aria-labelledby="cs-problems" className="cs-side">
            <h3 id="cs-problems">Problems</h3>
            {slot.problems.length === 0 ? <p className="muted">None.</p> : <ul>{slot.problems.map((p, i) => <li key={i} className="eng-amber">{problemLine(p)}</li>)}</ul>}
            {!state.linked && <p className="muted">The company is not linked to the register, so no figure can be chosen.</p>}
          </section>
          <Release key={String(anonymous)} state={state} anonymous={anonymous} />
        </aside>
      </div>
    </section>
  );
}
