import { useContext, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { PANEL_DOCKED, PanelHideContext, useShowPanel } from "../../../lib/contextPanel";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import { useNarrow } from "../../../lib/useNarrow";
import { Waiting } from "../desk/DeskPage";
import { engagementPath } from "../desk/engagements";
import { errorDetail } from "../proxybeacon/votes";
import { CaseStudyPanel } from "./CaseStudyPanel";
import { FigureBox } from "./FigureBox";
import { Changed, LIMITS, caseStudyApi, caseStudyKeys, day, isEditor, isOfLastContact, periodText, type CaseStudyState, type Content, type Entry, type Part } from "./caseStudies";
import { Icon } from "../../../components/Icon";

type Save = (value: string | null, done: () => void) => void;
/** What a person may do with a part: `value` is the text with the company's name, which is the one to edit. */
type Editing = { value: string; overridden: boolean; writtenBefore?: string; saving: boolean; onSave: Save };

function Gap({ label, canEdit, href }: { label: string; canEdit: boolean; href: string }) {
  return (
    <p className="cs-gap" role="note">
      {label} is missing from the record. {canEdit ? "Write it here, or " : ""}<a href={href}>{canEdit ? "fill it in on the engagement" : "Fill it in on the engagement"}</a>.
    </p>
  );
}

/** The record changed under a text a person wrote: nothing is overwritten without asking. */
function Outdated({ editing }: { editing: Editing }) {
  return (
    <div className="cs-gap" role="note">
      <p>Your text was written before {dayMonth(editing.writtenBefore)}</p>
      <span className="wg-actions">
        <button type="button" className="wg-button" disabled={editing.saving} onClick={() => editing.onSave(editing.value, () => undefined)}>Keep mine</button>
        <button type="button" className="wg-button" disabled={editing.saving} onClick={() => editing.onSave(null, () => undefined)}>Use the record</button>
      </span>
    </div>
  );
}

/** The form stays open until the server has saved; when someone saved first, it shows their text beside the editor's own. */
function PartForm({ part, label, editing, onClose }: { part: Part; label: string; editing: Editing; onClose: () => void }) {
  const [base] = useState(editing.value);
  const [value, setValue] = useState(editing.value);
  return (
    <form onSubmit={(e) => { e.preventDefault(); editing.onSave(value, onClose); }}>
      <textarea aria-label={label} value={value} rows={part === "theme" ? 1 : 5} maxLength={LIMITS[part]} onChange={(e) => setValue(e.target.value)} />
      <span className="muted cs-count">{value.length} / {LIMITS[part]}</span>
      {editing.value !== base && <p className="cs-gap" role="note">Someone saved this part first. Their text: {editing.value || "(empty)"}</p>}
      <span className="cs-actions">
        <button type="submit" disabled={editing.saving} aria-busy={editing.saving}><Icon name="Save" />Save</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </span>
    </form>
  );
}

/** One text part: the text, or that it is missing, and with `editing` the way to change it. `gapHref` is where to fill it in. */
function TextPart({ part, label, isTitled = false, text, editing, gapHref }: { part: Part; label: string; isTitled?: boolean; text: string; editing?: Editing; gapHref?: string }) {
  const [isOpen, setOpen] = useState(false);
  return (
    <div className="cs-part" data-part={part}>
      {isTitled && <h3>{label}</h3>}
      {editing && isOpen ? <PartForm part={part} label={label} editing={editing} onClose={() => setOpen(false)} /> : (
        <>
          {text.trim() ? <p className="cs-text">{part === "theme" ? text.replace(/_/g, " ") : text}</p> : gapHref ? <Gap label={label} canEdit={editing !== undefined} href={gapHref} /> : <p className="muted">Not in the record.</p>}
          {editing?.writtenBefore && <Outdated editing={editing} />}
          {editing && (
            <span className="cs-actions">
              <button type="button" className="wg-button" aria-label={`Edit ${label}`} onClick={() => setOpen(true)}><Icon name="Edit" />Edit</button>
              {editing.overridden && !editing.writtenBefore && <button type="button" className="wg-button" disabled={editing.saving} onClick={() => editing.onSave(null, () => undefined)}><Icon name="Back" />Back to the record</button>}
            </span>
          )}
        </>
      )}
    </div>
  );
}

function Timeline({ entries, more, isNewest }: { entries: Entry[]; more: string | null; isNewest: boolean }) {
  const isMarked = (e: Entry) => isNewest && isOfLastContact(entries, e);
  return (
    <>
      <ol className="cs-timeline">
        {entries.map((e, i) => <li key={i} data-new={isMarked(e) || undefined}><span className="muted">{day(e.date)}</span><div>{e.text}{e.detail && <p>{e.detail}</p>}</div></li>)}
      </ol>
      {more && <p className="muted">{more}</p>}
      {entries.some(isMarked) && <p className="muted">Marked: the last contact.</p>}
    </>
  );
}

/** The four parts of a case study. Without `state` it is an older version, which only reads. */
function Parts({ content: c, state, companyId, issueId, onChanged }: { content: Content; state?: CaseStudyState; companyId: string; issueId: string; onChanged: (notice: string | null) => void }) {
  const qc = useQueryClient();
  const canEdit = isEditor(useMe()) && state !== undefined;
  const save = useMutation({
    mutationFn: (body: Omit<Parameters<typeof caseStudyApi.edit>[2], "version">) => caseStudyApi.edit(companyId, issueId, { version: state!.version, ...body }),
    onSuccess: (next) => {
      onChanged(null);
      qc.setQueryData(caseStudyKeys.one(companyId, issueId), next);
      void qc.invalidateQueries({ queryKey: caseStudyKeys.list });
      void qc.invalidateQueries({ queryKey: caseStudyKeys.versions(issueId) });
    },
    onError: (err) => { if (err instanceof Changed) { qc.setQueryData(caseStudyKeys.one(companyId, issueId), err.state); onChanged(err.message); } },
  });
  const part = (name: Part, label: string, isTitled = false) => (
    <TextPart part={name} label={label} isTitled={isTitled} text={name === "theme" ? c.header.theme : c[name]} gapHref={state && engagementPath(issueId)}
      editing={canEdit ? {
        value: name === "theme" ? state.named.content.header.theme : state.named.content[name], overridden: state.overridden.includes(name), writtenBefore: state.outdated[name], saving: save.isPending,
        onSave: (value, done) => save.mutate({ texts: { [name]: value } }, { onSuccess: done }),
      } : undefined} />
  );
  return (
    <>
      <div>
        <h2 className="dk-goal">{c.header.company}</h2>
        <p className="muted">{periodText(c.header)}</p>
        {part("theme", "Theme")}
      </div>
      {save.isError && !(save.error instanceof Changed) && <p className="error-text" role="alert">{errorDetail(save.error)}</p>}
      {canEdit && state.naming === "anonymous" && <p className="muted">Write with the company's name. It is replaced here and in the files.</p>}
      <section><h2>Why we engaged</h2>{part("reason", "Reason", true)}{part("goal", "Goal", true)}</section>
      <section><h2>What we did</h2><Timeline entries={c.timeline} more={c.timeline_more} isNewest={state !== undefined} /></section>
      <section>
        <h2>What changed</h2>
        {part("result", "Result")}
        <FigureBox figure={c.figure} problems={state ? state[state.naming].problems : []} canEdit={canEdit && state.linked} saving={save.isPending} onSave={(figure, done) => save.mutate({ figure }, { onSuccess: done })} />
        {state && !state.linked && <p className="muted">The company is not linked to the register, so no figure can be chosen.</p>}
      </section>
      <section><h2>What comes next</h2>{part("next_step", "Next step")}</section>
    </>
  );
}

/** One case study: the newest version, which people edit, or an older one as it stood. */
export function CaseStudyPage({ companyId, issueId }: { companyId: string; issueId: string }) {
  const study = useQuery({ queryKey: caseStudyKeys.one(companyId, issueId), queryFn: () => caseStudyApi.get(companyId, issueId) });
  // After the case study: reading that one stores the version of what changed since.
  const versions = useQuery({ queryKey: caseStudyKeys.versions(issueId), queryFn: () => caseStudyApi.versions(issueId), enabled: study.data !== undefined });
  const [picked, setPicked] = useState<number | null>(null);
  const old = useQuery({ queryKey: caseStudyKeys.version(issueId, picked ?? 0), queryFn: () => caseStudyApi.version(issueId, picked!), enabled: picked !== null });
  const [notice, setNotice] = useState<string | null>(null);
  const showPanel = useShowPanel();
  const hidePanel = useContext(PanelHideContext);
  const docked = useNarrow(PANEL_DOCKED);
  const state = study.data;
  const newest = versions.data?.at(-1)?.version ?? null;
  const show = (version: number) => { setPicked(version === newest ? null : version); if (!docked) hidePanel(); };

  return (
    <>
      <p className="dk-back"><a href="#/stewardiq/reports/case-studies">All case studies</a></p>
      <Waiting query={study} />
      {state && (
        <article className="dk-engagement cs-page">
          {!docked && <span><button type="button" className="wg-button" onClick={showPanel}><Icon name="History" />Versions and release</button></span>}
          {notice && <p className="cs-gap" role="alert">{notice}</p>}
          {picked === null ? <Parts key={state.naming} content={state[state.naming].content} state={state} companyId={companyId} issueId={issueId} onChanged={setNotice} /> : (
            <>
              <Waiting query={old} />
              {old.data && (
                <>
                  <p className="cs-old">This is how the text stood on {dayMonth(old.data.at)}. <button type="button" className="link-button" onClick={() => setPicked(null)}>See the newest version</button></p>
                  <Parts content={old.data[state.naming]} companyId={companyId} issueId={issueId} onChanged={setNotice} />
                </>
              )}
            </>
          )}
        </article>
      )}
      {state && (
        <SidePanel title="Versions and release" tab="Case study" besideOnly onClose={() => undefined}>
          <CaseStudyPanel state={state} versions={versions.data ?? []} shown={picked ?? newest ?? 0} onShow={show} />
        </SidePanel>
      )}
    </>
  );
}
