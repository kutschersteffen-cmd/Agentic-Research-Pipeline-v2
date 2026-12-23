import { useId, type Dispatch, type SetStateAction } from "react";
import { useMutation } from "@tanstack/react-query";
import { detailOf } from "../../../lib/board";
import type { S } from "../../../types";
import { Field } from "./DeskForm";
import type { Company } from "./LogContactPage";
import { MeetingCheck } from "./MeetingCheck";
import { ChooseFirst, ReadOrFill } from "./Stored";
import { fileText, readMeeting, splitQuestions, useModelReady } from "./todayApi";

export type Proposal = { questions: string[]; read: S["MeetingRead"] };
export const NO_TEXTS = { questions: "", statement: "", answers: "" };
const NOTHING: S["MeetingRead"] = { summary: null, themes: [], question_themes: [], answers: [] };

/** A text to paste or to take from a file. A file that cannot be read leaves the text as it is. */
function Source({ label, note, value, onChange }: { label: string; note?: string; value: string; onChange: (text: string) => void }) {
  const id = useId();
  const read = useMutation({ mutationFn: fileText, onSuccess: onChange });
  return (
    <Field label={label} note={note}>
      <div className="dk-source">
        <textarea rows={4} aria-label={label} placeholder="Paste the text" value={value} onChange={(e) => onChange(e.target.value)} />
        <label className="wg-button" htmlFor={id} aria-busy={read.isPending}>Choose file</label>
        <input id={id} className="dk-file" type="file" aria-label={`${label}, file`} accept=".docx,.pdf,.txt" onChange={(e) => { const [file] = e.target.files ?? []; if (file) read.mutate(file); e.target.value = ""; }} />
        {read.isPending && <span className="muted" role="status">Reading {read.variables.name}…</span>}
        {read.isError && <span className="error-text" role="alert">{read.variables?.name}: {detailOf(read.error)}</span>}
      </div>
    </Field>
  );
}

type Props = { company: Company | null; date: string; texts: typeof NO_TEXTS; setTexts: Dispatch<SetStateAction<typeof NO_TEXTS>>; onStored: () => void };

/** A shareholder meeting: what we asked and said, then the check page with summary, themes and answers. */
export function MeetingForm({ company, date, texts, setTexts, onStored }: Props) {
  const set = (name: keyof typeof texts) => (text: string) => setTexts((t) => ({ ...t, [name]: text }));
  const ready = useModelReady();
  const propose = useMutation({
    mutationFn: async (withModel: boolean): Promise<Proposal> => {
      const questions = texts.questions.trim() ? await splitQuestions(texts.questions) : [];
      return { questions, read: withModel ? await readMeeting({ company_uuid: company!.id, questions, statement: texts.statement, answers: texts.answers || null }) : NOTHING };
    },
  });
  if (propose.data && company) return <MeetingCheck company={company} date={date} statement={texts.statement} answers={texts.answers} proposal={propose.data} onBack={propose.reset} onStored={onStored} />;
  return (
    <>
      <Source label="Our questions" value={texts.questions} onChange={set("questions")} />
      <Source label="Our remarks and statement" value={texts.statement} onChange={set("statement")} />
      <Source label="Answers" note="They can follow later." value={texts.answers} onChange={set("answers")} />
      {propose.isError && <p className="error-text" role="alert">{detailOf(propose.error)}</p>}
      {company ? <ReadOrFill read="Read and summarize" ready={ready} missing={!texts.questions.trim() && !texts.statement.trim()} pending={propose.isPending} onRead={() => propose.mutate(true)} onFill={() => propose.mutate(false)} />
        : <ChooseFirst read="Read and summarize" />}
    </>
  );
}
