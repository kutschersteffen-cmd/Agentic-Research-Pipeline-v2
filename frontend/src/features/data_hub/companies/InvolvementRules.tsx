import { useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";
import { WorkButton } from "../../../components/WorkButton";
import { Modal } from "../../../components/ui/Modal";
import { Select } from "../../../components/ui/Select";
import { apiMessage } from "../../../lib/apiError";
import { dateText } from "../../../lib/runs";
import { DISCARD, useConfirm } from "../../../lib/useConfirm";
import { previewRules, useRules, useSaveRules, VERDICTS, type ActivityVerdict, type Rules, type RulesDraft } from "./involvement";
import { VerdictText } from "./VerdictText";
import "./company360.css";
import "./companyPanel.css";
import "./involvement.css";
import { lastError } from "../../../lib/storing";

const NUMBERS = [
  ["max_unexplained_pct", "Unexplained at most, % of revenue", 100, 0.1],
  ["involved_above_pct", "Involved above, % of revenue", 100, 0.1],
  ["denial_max_age_years", "A denial may be older by, years", 50, 1],
  ["nli_threshold", "Text match counts as named from, 0 to 1", 1, 0.05],
] as const;
const CHECKS = [
  ["accept_denial", "A denial by the company is enough"],
  ["use_profile", "The company profile must fit too"],
  ["require_search", "The document search must be complete"],
] as const;
const LEVELS = (["low", "medium", "high"] as const).map((value) => ({ value, label: value }));

type NumberName = (typeof NUMBERS)[number][0];
type ActivityText = { definition: string; search_words: string; related_nace: string };
/** The form as it is typed: numbers and lists are texts until they are sent. */
type Draft = Pick<Rules, "accept_denial" | "use_profile" | "require_search" | "min_confidence"> & Record<NumberName, string> & { open_wording: string; activities: Record<string, ActivityText> };

const lines = (text: string) => text.split("\n").map((l) => l.trim()).filter(Boolean);

const draftOf = (r: Rules): Draft => ({
  accept_denial: r.accept_denial, use_profile: r.use_profile, require_search: r.require_search, min_confidence: r.min_confidence,
  max_unexplained_pct: String(r.max_unexplained_pct), involved_above_pct: String(r.involved_above_pct),
  denial_max_age_years: String(r.denial_max_age_years), nli_threshold: String(r.nli_threshold ?? ""), open_wording: r.open_wording.join("\n"),
  activities: Object.fromEntries(r.activities.map((a) => [a.id, { definition: a.definition, search_words: a.search_words.join("\n"), related_nace: a.related_nace.join(", ") }])),
});

const rulesOf = (d: Draft, r: Rules): RulesDraft => ({
  accept_denial: d.accept_denial, use_profile: d.use_profile, require_search: d.require_search, min_confidence: d.min_confidence,
  max_unexplained_pct: Number(d.max_unexplained_pct), involved_above_pct: Number(d.involved_above_pct),
  denial_max_age_years: Number(d.denial_max_age_years), nli_threshold: d.nli_threshold === "" ? null : Number(d.nli_threshold), open_wording: lines(d.open_wording),
  activities: r.activities.map((a) => ({
    ...a, definition: d.activities[a.id].definition.trim(), search_words: lines(d.activities[a.id].search_words),
    related_nace: d.activities[a.id].related_nace.split(",").map((n) => n.trim()).filter(Boolean),
  })),
});

type Form = { rules: Rules; draft: Draft };
const formOf = (rules: Rules): Form => ({ rules, draft: draftOf(rules) });

/** The rules every verdict comes from, in a window (spec non-involvement-verdict, slice 3). */
export function InvolvementRules({ mayEdit, onClose }: { mayEdit: boolean; onClose: () => void }) {
  const read = useRules();
  const [typed, setTyped] = useState<Form | null>(read.data ? formOf(read.data) : null); // keeps what was typed until the newest rules are asked for
  if (!typed && read.data) setTyped(formOf(read.data));
  const form = useRef<HTMLFormElement>(null);
  const { ask, dialog } = useConfirm();
  const preview = useMutation({ mutationFn: previewRules });
  const save = useSaveRules();
  const changed = !!typed && JSON.stringify(typed.draft) !== JSON.stringify(draftOf(typed.rules));
  const refused = save.isError && save.error.message.startsWith("409");

  const close = () => (changed ? ask(DISCARD, onClose) : onClose());
  /** Runs `send` when every field is filled in as it should be; the error stands in the window. */
  const whenValid = (send: (f: Form) => Promise<unknown>) => async () => { if (typed && form.current!.reportValidity()) await send(typed).catch(() => undefined); };
  async function loadNewest() {
    const { data } = await read.refetch();
    if (!data) return;
    setTyped(formOf(data));
    save.reset();
    preview.reset();
  }

  const error = lastError(save, preview);
  const foot = typed && (
    <>
      {error && <p className="error-text" role="alert">{apiMessage(error)}</p>}
      {refused && <WorkButton className="secondary" onClick={loadNewest}><Icon name="Refresh" />Load the newest rules</WorkButton>}
      <button type="button" className="secondary" onClick={close}>{mayEdit ? "Cancel" : "Close"}</button>
      {mayEdit && <WorkButton className="secondary" onClick={whenValid(({ rules, draft }) => preview.mutateAsync(rulesOf(draft, rules)))}><Icon name="Watch" />Preview</WorkButton>}
      {mayEdit && <WorkButton className="co-primary" disabled={!changed} onClick={whenValid(async ({ rules, draft }) => { await save.mutateAsync({ ...rulesOf(draft, rules), base_version: rules.version }); onClose(); })}><Icon name="Save" />Save</WorkButton>}
    </>
  );
  return (
    <>
      {/* one window from loading to form: it gives the focus back to the button that opened it */}
      <Modal title="Rules" onClose={onClose} onAskClose={close} foot={foot}>
        {typed ? (
          <form ref={form} className="co-form inv-rules" onSubmit={(e) => e.preventDefault()}>
            <RulesFields {...typed} mayEdit={mayEdit} onChange={(draft) => { setTyped({ ...typed, draft }); preview.reset(); /* its counts belong to the rules before this change */ }} />
            {preview.data && <PreviewTable before={preview.data.before} after={preview.data.after} />}
          </form>
        ) : read.isError ? <LoadError what="The rules" error={read.error} /> : <p className="muted loading" role="status">Loading…</p>}
      </Modal>
      {dialog}
    </>
  );
}

function RulesFields({ rules, draft, mayEdit, onChange }: Form & { mayEdit: boolean; onChange: (draft: Draft) => void }) {
  const [activity, setActivity] = useState(rules.activities[0].id);
  const change = (part: Partial<Draft>) => onChange({ ...draft, ...part });
  const text = draft.activities[activity];
  const changeText = (part: Partial<ActivityText>) => change({ activities: { ...draft.activities, [activity]: { ...text, ...part } } });
  return (
    <>
      <p className="muted">Version {rules.version}{rules.saved_by ? `, saved by ${rules.saved_by}${rules.saved_at ? `, ${dateText(rules.saved_at)}` : ""}` : ", the standard rules"}. They apply to every company.</p>
      <fieldset className="inv-fields" disabled={!mayEdit}>
        <legend className="visually-hidden">Limits</legend>
        {NUMBERS.map(([name, label, max, step]) => (
          <label key={name} className="field-label">{label}<input type="number" required={name !== "nli_threshold"} placeholder={name === "nli_threshold" ? "Off" : undefined} min={0} max={max} step={step === 1 ? 1 : "any"} value={draft[name]} onChange={(e) => change({ [name]: e.target.value })} /></label>
        ))}
        <label className="field-label">Lowest accepted confidence<Select value={draft.min_confidence} options={LEVELS} disabled={!mayEdit} onChange={(min_confidence) => change({ min_confidence })} /></label>
      </fieldset>
      <fieldset className="co-stack" disabled={!mayEdit}>
        <legend>Checks</legend>
        {CHECKS.map(([name, label]) => <label key={name}><input type="checkbox" checked={draft[name]} onChange={(e) => change({ [name]: e.target.checked })} />{label}</label>)}
      </fieldset>
      <label className="field-label">Open wording, one phrase per line<textarea rows={4} disabled={!mayEdit} value={draft.open_wording} onChange={(e) => change({ open_wording: e.target.value })} /></label>
      <label className="field-label">Activity<Select value={activity} options={rules.activities.map((a) => ({ value: a.id, label: a.name }))} onChange={setActivity} /></label>
      <div className="inv-activity">
        <label className="field-label">Definition<textarea required rows={5} disabled={!mayEdit} value={text.definition} onChange={(e) => changeText({ definition: e.target.value })} /></label>
        <label className="field-label">Search words, one per line<textarea required rows={5} disabled={!mayEdit} value={text.search_words} onChange={(e) => changeText({ search_words: e.target.value })} /></label>
        <label className="field-label">NACE codes that fit, with commas<input disabled={!mayEdit} value={text.related_nace} onChange={(e) => changeText({ related_nace: e.target.value })} /></label>
      </div>
      <p className="muted">A new definition or new search words need a new collection. All other rules act at once.</p>
    </>
  );
}

function PreviewTable({ before, after }: { before: Record<string, number>; after: Record<string, number> }) {
  return (
    <table ref={(table) => table?.scrollIntoView?.({ block: "nearest" })} className="co-table inv-preview" aria-label="Preview">
      <caption>Verdicts of all companies with evidence</caption>
      <thead><tr><th scope="col">Verdict</th><th scope="col">Before</th><th scope="col">After</th></tr></thead>
      <tbody>{(Object.keys(VERDICTS) as ActivityVerdict["verdict"][]).map((v) => <tr key={v}><td><VerdictText verdict={v} /></td><td className="mono">{before[v] ?? 0}</td><td className="mono">{after[v] ?? 0}</td></tr>)}</tbody>
    </table>
  );
}
