import { useContext, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import type { S } from "../../../types";
import { logContact } from "../../data_hub/companies/api";
import { useStewardshipPage } from "../../data_hub/companies/companyQueries";
import { byNewestContact, contactPath, dated, KIND_WORDS, wasDue, type Engagement } from "../../data_hub/companies/stewardshipPage";
import { NewestVersion } from "../case_studies/NewestVersion";
import { useEngagementList } from "./api";
import { Choice } from "./Choice";
import { countsText, KINDS_OF, logPath, stepAfter, withDay, type Group, type Kind } from "./contacts";
import { AsksItself, Field } from "./DeskForm";
import { useStart } from "./engagementApi";
import { THEME_IDS, yearOf, type ThemeId } from "./engagementList";
import { engagementPath } from "./engagements";
import type { Company } from "./LogContactPage";
import { useThemeNames } from "./standardsApi";
import { ChooseFirst, ReadOrFill, Stored } from "./Stored";
import { readNotes, useModelReady, useStore } from "./todayApi";
import { useFields } from "./useFields";
import { Icon } from "../../../components/Icon";
import { DayField, LOG_FORM } from "../../../components/DayField";
import { NoAnswer, useNoAnswer } from "../../../components/NoAnswer";

type Proposed = S["ProposedField"][];
type Shared = { company: Company; date: string; kind: Kind; notes: string; engagementId?: string; onStored: () => void };
type Start = { proposed: Proposed; byHand: string }; // what the model read, or the notes a person fills in by hand
const FIRST_STEP = "Goal set";

function Fields({ company, date, kind, notes, engagementId, open, proposed, byHand, onStored }: Shared & Start & { open: Engagement[] }) {
  const of = (name: Proposed[number]["name"]) => proposed.find((f) => f.name === name);
  const { form, bind, fill } = useFields({
    engagement: open.find((e) => e.engagement_id === engagementId)?.engagement_id ?? open[0]?.engagement_id ?? "", goal: "", until: "",
    with: of("with_whom")?.value ?? "", summary: of("summary")?.value ?? byHand, promise: of("promise")?.value ?? "", promiseDue: of("promise_due")?.value ?? "",
    nextStep: of("next_step")?.value ?? "", nextStepDue: of("next_step_due")?.value ?? "",
  });
  const from = (name: Proposed[number]["name"]) => { const f = of(name); return f && `From the notes: “${f.passage}”`; };
  const listed = useEngagementList(yearOf(null)).data?.companies.find((c) => c.company_uuid === company.id);
  const names = useThemeNames();
  const me = useMe();
  const [picked, setTheme] = useState<ThemeId | null>(null);
  const theme = picked ?? (listed?.themes[0] as ThemeId | undefined) ?? "transition";
  const offered = listed ? (listed.themes as ThemeId[]) : THEME_IDS;
  const [ticked, setTicked] = useState(false);
  const written = kind === "letter" || kind === "email";
  const answered = written && ticked;
  const engagement = open.find((e) => e.engagement_id === form.engagement);
  const planned = engagement?.next_step;
  const [tick, setTick] = useState<{ engagement: string; done: boolean } | null>(null); // counts for the engagement it was set on
  const done = tick?.engagement === form.engagement ? tick.done : wasDue(planned, date);
  const step = stepAfter(engagement?.step ?? FIRST_STEP, kind, answered, !!form.promise.trim());
  const start = useStart();
  const asking = useContext(AsksItself);
  const [startedId, setStartedId] = useState<string | null>(null); // so that a second try does not start another one
  const save = useStore(async () => {
    let id = form.engagement || startedId;
    if (!id) {
      id = await start.mutateAsync({ company_uuid: company.id, purpose: "change", theme_id: theme, goal: form.goal, until: form.until, lead: listed?.lead || me?.name || "" });
      setStartedId(id);
    }
    const { contact_id } = await logContact(company.id, {
      engagement_id: id, kind, date, title: KIND_WORDS[kind], summary: form.summary, with_whom: form.with || null, notes: notes || null, points: [], answered,
      promise: dated(form.promise, form.promiseDue), next_step: dated(form.nextStep, form.nextStepDue), next_step_done: !!planned && done,
    });
    return { id, contact_id };
  });
  const { late, press } = useNoAnswer(save.isPending);
  if (save.data) {
    return (
      <Stored
        rows={[
          ["Contact", <a href={contactPath(company.id, save.data.contact_id)}>{KIND_WORDS[kind]} with {company.name}, {dayMonth(date)}</a>],
          ["Step", engagement && engagement.step !== step ? `${engagement.step}, now ${step}` : step],
          ...(form.promise.trim() ? [["Promise", withDay(form.promise, form.promiseDue)] as [string, string]] : []),
          ...(form.nextStep.trim() ? [["Next step", withDay(form.nextStep, form.nextStepDue)] as [string, string]] : []),
          ...(planned && done && !form.nextStep.trim() ? [["Done", withDay(planned.text, planned.due ?? "")] as [string, string]] : []),
          ["Engagement list", countsText(kind, answered || !!form.promise.trim(), date)],
          ["Case study", <NewestVersion engagementId={save.data.id} />],
        ]}
        links={[["Open engagement", engagementPath(save.data.id)], ["Log another contact", logPath({ company: company.id })], ["Back to Today", "#/stewardiq"]]} />
    );
  }
  return (
    <form id={LOG_FORM} className="dk-add" onSubmit={(e) => { e.preventDefault(); press(); save.mutate(undefined, { onSuccess: onStored }); }}>
      {open.length > 0 ? (
        <Field label="Engagement"><select {...bind("engagement")}>{open.map((e) => <option key={e.engagement_id} value={e.engagement_id}>{[e.objectives[0]?.description, e.theme].filter(Boolean).join(" · ")}</option>)}</select></Field>
      ) : (
        <>
          <Field label="Start an engagement on" note={listed ? undefined : `The company is not on the engagement list ${yearOf(null)}.`}>
            <select value={theme} onChange={(e) => setTheme(e.target.value as ThemeId)}>{offered.map((id) => <option key={id} value={id}>{names[id]}</option>)}</select>
          </Field>
          <Field label="What should change"><textarea rows={2} required {...bind("goal")} /></Field>
          <Field label="Until"><DayField required value={form.until} onChange={(until) => fill({ until })} /></Field>
        </>
      )}
      <Field label="With" note={from("with_whom")}><input placeholder="Optional" {...bind("with")} /></Field>
      <Field label="What was said" note={from("summary")}><textarea rows={3} required placeholder="One or two sentences" {...bind("summary")} /></Field>
      {written && <div className="dk-row"><span>Answer</span><label className="dk-tick"><input type="checkbox" checked={ticked} onChange={(e) => setTicked(e.target.checked)} />The company answered</label></div>}
      <Field label="Promise" note={from("promise")}><input required={!!form.promiseDue} placeholder="Leave empty if there is none" {...bind("promise")} /></Field>
      <Field label="Promise due" note={from("promise_due")}><DayField value={form.promiseDue} onChange={(promiseDue) => fill({ promiseDue })} /></Field>
      {planned && !form.nextStep.trim() && (
        <div className="dk-row"><span>Planned step</span><label className="dk-tick"><input type="checkbox" checked={done} onChange={(e) => setTick({ engagement: form.engagement, done: e.target.checked })} />{withDay(planned.text, planned.due ?? "")} is done</label></div>
      )}
      <Field label="Next step" note={from("next_step")}><input required={!!form.nextStepDue} placeholder="Optional" {...bind("nextStep")} /></Field>
      <Field label="Next step due" note={from("next_step_due")}><DayField value={form.nextStepDue} onChange={(nextStepDue) => fill({ nextStepDue })} /></Field>
      <div className="dk-row"><span>Step after this</span><p>{step}</p></div>
      {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
      {late && <NoAnswer list={engagementId ? engagementPath(engagementId) : "#/engagements"} />}
      <div className="dk-actions">
        <button type="submit" className="btn-primary" disabled={save.isPending && !late} aria-busy={save.isPending && !late}><Icon name="Save" />{late ? "Save again" : "Save"}</button>
        <a className="wg-button" href="#/stewardiq" onClick={asking?.release}>Cancel</a>
      </div>
    </form>
  );
}

function KnownCompany({ proposed, byHand, ...shared }: Shared & Start) {
  const { page } = useStewardshipPage(shared.company.id);
  const [open, setOpen] = useState<Engagement[]>(); // as they were when the form opened
  if (page.error) return <p className="error-text" role="alert">{detailOf(page.error)}</p>;
  if (!open && page.data) setOpen(byNewestContact(page.data).filter((e) => e.open));
  return open ? <Fields {...shared} open={open} proposed={proposed} byHand={byHand} /> : <p className="muted loading" role="status">Loading…</p>;
}

type Props = { company: Company | null; date: string; notes: string; setNotes: (notes: string) => void; group: Exclude<Group, "shareholder">; engagementId?: string; startKind: string | null; stored: boolean; onStored: () => void };

/** A call, a meeting, a letter or an e-mail: the notes, then the fields a model proposed from them or a person fills in. */
export function ContactNotes({ company, date, notes, setNotes, group, engagementId, startKind, stored, onStored }: Props) {
  const kinds = Object.keys(KINDS_OF[group]) as Kind[];
  const [kind, setKind] = useState<Kind>(kinds.find((k) => k === startKind) ?? kinds[0]);
  const [start, setStart] = useState<Start | null>(null);
  const ready = useModelReady();
  const read = useMutation({ mutationFn: () => readNotes({ company_uuid: company!.id, notes, date }), onSuccess: (proposed) => setStart({ proposed, byHand: "" }) });
  return (
    <>
      {!stored && <Choice label={group === "talk" ? "Meeting or call" : "E-mail or letter"} options={KINDS_OF[group]} value={kind} onChange={setKind} />}
      {!stored && <Field label="Notes"><textarea className="dk-notes" placeholder="Paste your notes or the text" value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>}
      {read.isError && <p className="error-text" role="alert">{detailOf(read.error)}</p>}
      {start && company ? <KnownCompany company={company} date={date} kind={kind} notes={notes} engagementId={engagementId} {...start} onStored={onStored} />
        : company ? <ReadOrFill read="Read notes" ready={ready} missing={!notes.trim()} pending={read.isPending} onRead={() => read.mutate()} onFill={() => { read.reset(); setStart({ proposed: [], byHand: notes.trim() }); }} />
        : <ChooseFirst read="Read notes" />}
    </>
  );
}
