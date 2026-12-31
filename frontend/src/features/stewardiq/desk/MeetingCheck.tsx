import { useState } from "react";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { toggledList } from "../../../lib/toggledList";
import { contactPath, dated, wasDue } from "../../data_hub/companies/stewardshipPage";
import { NewestVersion } from "../case_studies/NewestVersion";
import { useEngagementList } from "./api";
import { countsText, logPath, withDay } from "./contacts";
import { Field } from "./DeskForm";
import { useEngagements } from "./engagementApi";
import { THEME_IDS, yearOf, type ThemeId } from "./engagementList";
import type { Company } from "./LogContactPage";
import type { Proposal } from "./MeetingForm";
import { useThemeNames } from "./standardsApi";
import { Stored } from "./Stored";
import { saveMeeting, useStore } from "./todayApi";
import { useFields } from "./useFields";
import { DayField, LOG_FORM } from "../../../components/DayField";
import { Icon } from "../../../components/Icon";
import { NoAnswer, useNoAnswer } from "../../../components/NoAnswer";

type Question = { question: string; theme: ThemeId | ""; answer: string };

function Questions({ rows, onChange }: { rows: Question[]; onChange: (rows: Question[]) => void }) {
  const names = useThemeNames();
  const set = (at: number, change: Partial<Question>) => onChange(rows.map((row, i) => (i === at ? { ...row, ...change } : row)));
  return (
    <fieldset className="dk-questions">
      <legend>Questions and answers</legend>
      {rows.length > 0 && <p className="muted" role="status">{rows.filter((r) => r.answer.trim()).length} of {rows.length} answered</p>}
      {rows.map((row, i) => (
        <div key={i}>
          <textarea rows={2} required aria-label={`Question ${i + 1}`} value={row.question} onChange={(e) => set(i, { question: e.target.value })} />
          <select required aria-label={`Theme of question ${i + 1}`} value={row.theme} onChange={(e) => set(i, { theme: e.target.value as ThemeId })}>
            <option value="" disabled>Theme</option>
            {THEME_IDS.map((id) => <option key={id} value={id}>{names[id]}</option>)}
          </select>
          <textarea rows={2} aria-label={`Answer ${i + 1}`} placeholder="Not answered" value={row.answer} onChange={(e) => set(i, { answer: e.target.value })} />
          <button type="button" className="link-button" aria-label={`Remove question ${i + 1}`} onClick={() => onChange(rows.filter((_, at) => at !== i))}>Remove</button>
        </div>
      ))}
      <button type="button" className="wg-button" onClick={() => onChange([...rows, { question: "", theme: "", answer: "" }])}><Icon name="Add" />Add question</button>
    </fieldset>
  );
}

type Props = { company: Company; date: string; statement: string; answers: string; proposal: Proposal; onBack: () => void; onStored: () => void };

/** What a person confirms before a shareholder meeting is stored: one contact per theme. */
export function MeetingCheck({ company, date, statement, answers, proposal: { questions, read }, onBack, onStored }: Props) {
  const names = useThemeNames();
  const year = yearOf(null);
  const list = useEngagementList(year).data;
  const [rows, setRows] = useState<Question[]>(questions.map((question, index) => ({
    question, theme: read.question_themes?.find((t) => t.index === index)?.theme_id ?? "", answer: read.answers?.find((a) => a.index === index)?.answer ?? "",
  })));
  const [others, setOthers] = useState<ThemeId[]>((read.themes ?? []).map((t) => t.theme_id));
  const [adding, setAdding] = useState<ThemeId[]>([]);
  const { form, bind, fill } = useFields({ summary: read.summary?.text ?? "", nextStep: "", nextStepDue: "", reason: "" });
  const asked = new Set(rows.map((r) => r.theme));
  const themes = THEME_IDS.filter((id) => asked.has(id) || others.includes(id));
  const listed = list?.companies.find((c) => c.company_uuid === company.id)?.themes ?? [];
  // `Individual` needs its own text on the list, so it is added there.
  const missing = list?.version && date.startsWith(`${year}-`) ? themes.filter((id) => id !== "individual" && !listed.includes(id)) : [];
  const toAdd = missing.filter((id) => adding.includes(id));
  const answered = rows.filter((r) => r.answer.trim()).length;
  // the steps planned before; a new next step takes the place of the one of the first theme
  const open = useEngagements("open").data?.filter((e) => e.company_uuid === company.id) ?? [];
  const planned = themes.flatMap((id, at) => {
    const step = open.find((e) => e.theme_id === id)?.next_step;
    return step && !(at === 0 && form.nextStep.trim()) ? [{ id, step }] : [];
  });
  const [ticks, setTicks] = useState<Partial<Record<ThemeId, boolean>>>({});
  const isDone = ({ id, step }: (typeof planned)[number]) => ticks[id] ?? wasDue(step, date);
  const save = useStore(saveMeeting);
  const { late, press } = useNoAnswer(save.isPending);
  if (save.data) {
    const added = save.variables?.add_to_list?.themes ?? []; // the list has them by now, so `missing` does not
    const ended = save.variables?.steps_done ?? [];
    return (
      <Stored
        rows={[
          ...save.data.map((c): [string, React.ReactNode] => [names[c.theme_id], <a href={contactPath(company.id, c.contact_id)}>Shareholder meeting of {company.name}, {dayMonth(date)}</a>]),
          ...(rows.length ? [["Questions", `${answered} of ${rows.length} answered`] as [string, string]] : []),
          ...(added.length ? [["Added to the list", added.map((id) => names[id]).join(", ")] as [string, string]] : []),
          ...(form.nextStep.trim() ? [["Next step", withDay(form.nextStep, form.nextStepDue)] as [string, string]] : []),
          ...(ended.length ? [["Planned step done", ended.map((id) => names[id]).join(", ")] as [string, string]] : []),
          ["Engagement list", countsText("shareholder_meeting", answered > 0, date)],
          ...save.data.map((c): [string, React.ReactNode] => [`Case study, ${names[c.theme_id]}`, <NewestVersion engagementId={c.engagement_id} />]),
        ]}
        links={[["Open the meeting", contactPath(company.id, save.data[0].contact_id)], ["Log another contact", logPath()], ["Back to Today", "#/stewardiq"]]} />
    );
  }
  const submit = () => save.mutate({
    company_uuid: company.id, date, title: "Shareholder meeting", summary: form.summary, statement: statement || null, themes,
    questions: rows.map((r) => ({ question: r.question, theme_id: r.theme as ThemeId, answer: r.answer || null })),
    add_to_list: toAdd.length ? { themes: toAdd, reason: form.reason } : null, next_step: dated(form.nextStep, form.nextStepDue),
    steps_done: planned.filter(isDone).map((p) => p.id),
  }, { onSuccess: onStored });
  const passage = (id: ThemeId) => read.themes?.find((t) => t.theme_id === id)?.passage;
  return (
    <form id={LOG_FORM} className="dk-add" onSubmit={(e) => { e.preventDefault(); press(); submit(); }}>
      <Field label="Summary" note={read.summary ? `From the text: “${read.summary.passage}”` : undefined}><textarea rows={4} required placeholder="Two or three sentences" {...bind("summary")} /></Field>
      <Questions rows={rows} onChange={setRows} />
      {answers.trim() && <details className="dk-given"><summary>The answers as given</summary><p>{answers}</p></details>}
      <fieldset className="dk-themes">
        <legend>Themes addressed</legend>
        {THEME_IDS.map((id) => (
          <div key={id}><label><input type="checkbox" checked={themes.includes(id)} disabled={asked.has(id)} onChange={() => setOthers(toggledList(others, id))} />{names[id]}</label>{themes.includes(id) && passage(id) && <small>“{passage(id)}”</small>}</div>
        ))}
      </fieldset>
      {missing.length > 0 && (
        <div className="dk-row"><span>Engagement list {year}</span><div className="dk-choice">
          {missing.map((id) => <label key={id}><input type="checkbox" checked={adding.includes(id)} onChange={() => setAdding(toggledList(adding, id))} />Add {names[id]} for {company.name}</label>)}
        </div></div>
      )}
      {toAdd.length > 0 && <Field label="Reason"><textarea rows={2} required {...bind("reason")} /></Field>}
      {planned.length > 0 && (
        <div className="dk-row"><span>{planned.length === 1 ? "Planned step" : "Planned steps"}</span><div className="dk-choice">
          {planned.map((p) => <label key={p.id}><input type="checkbox" checked={isDone(p)} onChange={(e) => setTicks({ ...ticks, [p.id]: e.target.checked })} />{names[p.id]}: {withDay(p.step.text, p.step.due ?? "")} is done</label>)}
        </div></div>
      )}
      <Field label="Next step"><input required={!!form.nextStepDue} placeholder="Optional" {...bind("nextStep")} /></Field>
      <Field label="Next step due"><DayField value={form.nextStepDue} onChange={(nextStepDue) => fill({ nextStepDue })} /></Field>
      {themes.length === 0 && <p className="muted">Choose at least one theme.</p>}
      {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
      {late && <NoAnswer list="#/engagements" />}
      <div className="dk-actions">
        <button type="submit" className="btn-primary" disabled={themes.length === 0 || (save.isPending && !late)} aria-busy={save.isPending && !late}><Icon name="Save" />{late ? "Save again" : "Save"}</button>
        <button type="button" className="wg-button" onClick={onBack}><Icon name="Back" />Back to the texts</button>
      </div>
    </form>
  );
}
