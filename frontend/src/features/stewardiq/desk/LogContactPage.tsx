import { useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { detailOf } from "../../../lib/board";
import { today } from "../../data_hub/companies/stewardshipPage";
import { FindCompany } from "./AddCompany";
import { Choice } from "./Choice";
import { groupOf, GROUPS, type Group } from "./contacts";
import { DayField, LOG_FORM } from "../../../components/DayField";
import { AsksItself, ChooseAnother, Field, LoseWork } from "./DeskForm";
import { Frame } from "./DeskPage";
import { MeetingForm, NO_TEXTS } from "./MeetingForm";
import { ContactNotes } from "./ContactNotes";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { useTypedWork } from "../../../lib/useTypedWork";

export type Company = { id: string; name: string };

type Props = { start: Company | null; day: string | null; engagementId?: string; kind: string | null; stored: boolean; onStored: () => void };

function Log({ start, day, engagementId, kind, stored, onStored }: Props) {
  const [company, setCompany] = useState(start);
  const [group, setGroup] = useState<Group>(groupOf(kind));
  const [date, setDate] = useState(day ?? today());
  const [notes, setNotes] = useState(""); // both texts outlive another company or kind, what is read from them does not
  const [texts, setTexts] = useState(NO_TEXTS);
  const shared = { company, date, onStored };
  const root = useRef<HTMLDivElement>(null);
  const { typed, typedIn } = useTypedWork(root);
  const { ask, question, release, hold } = useLeaveQuestion(typed && !stored, () => {}, undefined, { query: true });
  const lose = (then: () => void) => (typedIn("form") ? ask(then) : then()); // the notes outlive another company or kind, the fields read from them do not
  return (
    <AsksItself.Provider value={{ release, hold }}>
    <LoseWork.Provider value={lose}>
    <div ref={root} className="dk-add">
      {!stored && ( // what was stored takes their place
        <>
          <div className="dk-row"><span>Company</span>{company
            ? <p className="dk-picked"><b>{company.name}</b><ChooseAnother onChoose={() => setCompany(null)} /></p>
            : <FindCompany onPick={setCompany} />}</div>
          <Choice label="Kind" options={GROUPS} value={group} onChange={(g) => lose(() => setGroup(g))} />
          <Field label="Date"><DayField form={LOG_FORM} required max={today()} value={date} onChange={setDate} /></Field>
        </>
      )}
      {group === "shareholder" ? <MeetingForm key={company?.id} {...shared} texts={texts} setTexts={setTexts} /> : <ContactNotes key={`${company?.id} ${group}`} {...shared} notes={notes} setNotes={setNotes} group={group} engagementId={engagementId} startKind={kind} stored={stored} />}
    </div>
    {question}
    </LoseWork.Provider>
    </AsksItself.Provider>
  );
}

/** `#/stewardiq/log[?company=<uuid>&engagement=<id>&kind=<kind>&date=<day>]` (spec engagement-desk, slice 5). */
export function LogContactPage() {
  const { search, key } = useLocation();
  const query = new URLSearchParams(search);
  const id = query.get("company");
  const given = useQuery({ queryKey: ["company", id], queryFn: () => api.getCompany(id!), staleTime: Infinity, enabled: !!id });
  const [storedAt, setStoredAt] = useState<string>(); // the visit in which a contact was stored
  const [round, setRound] = useState(0);
  if (storedAt && storedAt !== key) { // `Log contact` again, perhaps at the same address: a new form
    setStoredAt(undefined);
    setRound(round + 1);
  }
  return (
    <Frame title="Log contact">
      {given.isError ? <p className="error-text" role="alert">{detailOf(given.error)}</p>
        : id && !given.data ? <p className="muted loading" role="status">Loading…</p>
        : <Log key={`${search} ${round}`} stored={!!storedAt} onStored={() => setStoredAt(key)} start={given.data ? { id: given.data.id, name: given.data.name } : null} day={query.get("date")} engagementId={query.get("engagement") ?? undefined} kind={query.get("kind")} />}
    </Frame>
  );
}
