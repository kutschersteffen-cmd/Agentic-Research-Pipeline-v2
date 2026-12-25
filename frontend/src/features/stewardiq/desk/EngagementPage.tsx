import { useContext, useState } from "react";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { PANEL_DOCKED, PanelHideContext, useShowPanel } from "../../../lib/contextPanel";
import { dayMonth } from "../../../lib/issuer360";
import { useListSearch } from "../../../lib/useListSearch";
import { useNarrow } from "../../../lib/useNarrow";
import type { S } from "../../../types";
import { LogContact } from "../../data_hub/companies/LogContact";
import { Steps } from "../../data_hub/companies/EngagementSteps";
import { contactPath, dueText, isLate } from "../../data_hub/companies/stewardshipPage";
import { CheckForm } from "./CheckForm";
import { CloseForm } from "./CloseForm";
import { actions, useEngagementChange } from "./engagementApi";
import { EngagementPanel } from "./EngagementPanel";
import { engagementPath, eventText, lastContact, metaText, OUR_PARTS, RESULTS, type Happened, type OnePage } from "./engagements";
import { EscalateForm } from "./EscalateForm";
import { GoalForm } from "./GoalForm";
import { GoalVotes } from "./GoalVotes";
import type { Line } from "./voteWords";
import { Joint } from "./Joint";
import { JointForm } from "./JointForm";
import { ReopenForm } from "./ReopenForm";
import { VoteForm } from "./VoteForm";
import { Icon } from "../../../components/Icon";

type Promise_ = S["Promise"];
type Form = "goal" | "escalate" | "joint" | "close" | "reopen" | { check: Promise_ } | { vote: Line };

const PROMISE_STATES: Record<Promise_["status"], string> = { open: "Not checked yet", verified: "Kept", missed: "Not kept" };
const HAPPENED_SHOWN = 300;

/** No answer to our last letter or e-mail: the one place that asks a person to act. */
function NoReply({ page, onEscalate }: { page: OnePage; onEscalate: () => void }) {
  const wait = useEngagementChange(page.engagement_id);
  const last = lastContact(page.events);
  return (
    <div className="dk-next">
      <p><b className="dk-amber">No reply for {page.no_reply_days} days</b>{last?.at && <small>{last.title}, {dayMonth(last.at)}</small>}</p>
      <span className="wg-actions">
        <a className="wg-button" href={engagementPath(page.engagement_id, "letter")}>Send a reminder</a>
        <button type="button" className="wg-button" disabled={wait.isPending} onClick={() => wait.mutate(() => actions.wait(page.engagement_id, 30))}>Wait 30 days</button>
        <button type="button" className="wg-button" onClick={onEscalate}><Icon name="Escalation" />Escalate</button>
      </span>
      {wait.isError && <p className="error-text" role="alert">{detailOf(wait.error)}</p>}
    </div>
  );
}

function Promises({ promises, onCheck }: { promises: Promise_[]; onCheck?: (promise: Promise_) => void }) {
  return (
    <section>
      <h2>Promises</h2>
      <table className="co-table dk-table dk-plain">
        <thead><tr><th scope="col">What</th><th scope="col">Due</th><th scope="col">Evidence</th>{onCheck && <th aria-label="Action" />}</tr></thead>
        <tbody>
          {promises.map((p) => (
            <tr key={p.commitment_id}>
              <td className="dk-of">{p.text}</td>
              <td className={p.status === "open" && isLate(p.due) ? "dk-amber dk-day" : "dk-day"}>{p.due ? dayMonth(p.due) : "—"}</td>
              <td className="dk-of">{p.partly ? "Partly kept" : PROMISE_STATES[p.status]}{p.evidence && <small>{p.evidence}</small>}</td>
              {onCheck && <td className="r">{p.status === "open" && <button type="button" className="wg-button" onClick={() => onCheck(p)}>Check</button>}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function WhatHappened({ page }: { page: OnePage }) {
  const { shown, search } = useListSearch(page.events, (e) => [e.title, e.text, e.by].join(" "), "Search what happened");
  const title = (e: Happened) => (e.contact_id && page.company_uuid ? <a href={contactPath(page.company_uuid, e.contact_id)}>{e.title}</a> : <b>{e.title}</b>);
  return (
    <section>
      <h2>What happened</h2>
      {search}
      {page.events.length === 0 && <p className="muted">Nothing yet.</p>}
      <ol className={page.events.length > 10 ? "dk-log scroll-box" : "dk-log"}>
        {shown.slice(0, HAPPENED_SHOWN).map((e, i) => (
          <li key={i}><span className="muted">{e.at ? dayMonth(e.at) : "No date"}</span><div>{title(e)}{e.text && <p>{e.contact_id ? e.text : eventText(e.text)}</p>}{e.by && <small>{e.by}</small>}</div></li>
        ))}
      </ol>
    </section>
  );
}

function Closed({ page, onReopen }: { page: OnePage; onReopen?: () => void }) {
  const end = [page.our_part && (page.our_part === "not_known" ? "Our part is not known" : OUR_PARTS[page.our_part]), page.closed_on && `Closed on ${dayMonth(page.closed_on)}`].filter(Boolean);
  return (
    <div className="dk-next">
      <p><b>{RESULTS[page.result!]}</b><small>{end.join(". ")}</small></p>
      {onReopen && <span className="wg-actions"><button type="button" className="wg-button" onClick={onReopen}>Open again</button></span>}
    </div>
  );
}

type RecordProps = { page: OnePage; mayChange: boolean; onReopen?: () => void; onForm: (form: Form) => void; onLog: () => void; onCompany?: () => void };

/** The record of one engagement: goal, steps, what comes next, promises and what happened, without tabs. */
function Record({ page, mayChange, onReopen, onForm, onLog, onCompany }: RecordProps) {
  const isOpen = page.result === null;
  const talk = page.purpose === "information";
  const silent = page.no_reply_days !== null;
  const next = page.next_step;
  const log = mayChange && page.company_uuid ? onLog : undefined;
  return (
    <div className="dk-engagement">
      <div className="dk-head">
        <div><h2 className="dk-goal">{page.goal ?? page.question ?? "No goal yet"}</h2><p className="muted">{metaText(page)}</p></div>
        <span className="wg-actions">
          {mayChange && <button type="button" className="wg-button" onClick={() => onForm("goal")}>{talk ? "Turn into an engagement" : page.objective ? "Edit goal" : "Set goal"}</button>}
          {mayChange && <button type="button" className="wg-button" onClick={() => onForm("close")}>Close</button>}
          {onCompany && <button type="button" className="wg-button" onClick={onCompany}>Company</button>}
        </span>
      </div>
      {page.steps.length > 0 && <Steps engagement={page} />}
      {!isOpen && <Closed page={page} onReopen={onReopen} />}
      {mayChange && silent && <NoReply page={page} onEscalate={() => onForm("escalate")} />}
      {isOpen && (
        <div className="dk-next">
          <p><b>{next?.text ?? "No next step yet"}</b>{next?.due && <small className={isLate(next.due) ? "dk-amber" : undefined}>{dueText(next.due)}</small>}</p>
          <span className="wg-actions">
            {mayChange && !silent && !talk && <button type="button" className="wg-button" onClick={() => onForm("escalate")}><Icon name="Escalation" />Escalate</button>}
            {mayChange && !talk && !page.joint && <button type="button" className="wg-button" onClick={() => onForm("joint")}>Join other investors</button>}
            {mayChange && !silent && <a className="wg-button" href={engagementPath(page.engagement_id, "letter")}>Write a letter</a>}
            <a className="wg-button" href={engagementPath(page.engagement_id, "prepare")}>Prepare meeting</a>
            {log && <button type="button" className="btn-primary" onClick={log}><Icon name="Note" />Log contact</button>}
          </span>
        </div>
      )}
      {page.promises.length > 0 && <Promises promises={page.promises} onCheck={mayChange ? (check) => onForm({ check }) : undefined} />}
      {!talk && <GoalVotes engagementId={page.engagement_id} onDecide={mayChange ? (vote) => onForm({ vote }) : undefined} />}
      {page.joint && <Joint page={page} joint={page.joint} mayChange={mayChange} onChange={() => onForm("joint")} />}
      <WhatHappened page={page} />
      {page.simulated && <p className="muted">Some entries are example data.</p>}
    </div>
  );
}

function FormOf({ form, page, onForm }: { form: Form; page: OnePage; onForm: (form: Form | null) => void }) {
  const onDone = () => onForm(null);
  if (form === "goal") return <GoalForm page={page} onDone={onDone} />;
  if (form === "escalate") return <EscalateForm page={page} onDone={onDone} />;
  if (form === "joint") return <JointForm page={page} onDone={onDone} />;
  if (form === "close") return <CloseForm page={page} onDone={onDone} />;
  if (form === "reopen") return <ReopenForm id={page.engagement_id} onDone={onDone} />;
  if ("vote" in form) return <VoteForm page={page} line={form.vote} onDone={onDone} />;
  return <CheckForm engagementId={page.engagement_id} promise={form.check} onDone={onDone} />;
}

/** `#/engagements/<id>`: one page per engagement. A form takes the place of the record; `Log contact` opens in the right panel. */
export function EngagementPage({ page, mayChange }: { page: OnePage; mayChange: boolean }) {
  const [form, setForm] = useState<Form | null>(null);
  const [log, setLog] = useState(false);
  const hidePanel = useContext(PanelHideContext);
  const showPanel = useShowPanel();
  const docked = useNarrow(PANEL_DOCKED);
  const isOpen = page.result === null;
  const closeLog = () => { setLog(false); if (!docked) hidePanel(); };
  return (
    <>
      {form ? <FormOf form={form} page={page} onForm={setForm} /> : <Record page={page} mayChange={mayChange && isOpen} onReopen={mayChange ? () => setForm("reopen") : undefined} onForm={setForm} onLog={() => setLog(true)} onCompany={docked ? undefined : showPanel} />}
      {log ? (
        <SidePanel key="log" title="Log contact" tab="Contact" onClose={closeLog}>
          <LogContact companyRef={page.company_uuid!} companyId={page.company_uuid!} engagementId={page.engagement_id} stay onClose={closeLog} />
        </SidePanel>
      ) : (
        <SidePanel key="company" title={page.company} tab="Company" besideOnly onClose={() => undefined}>
          <EngagementPanel page={page} mayChange={mayChange && isOpen} />
        </SidePanel>
      )}
    </>
  );
}
