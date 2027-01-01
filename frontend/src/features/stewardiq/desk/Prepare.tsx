import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { workbench } from "../../../lib/transitionWorkbench";
import { useIssuerMeetings } from "../../data_hub/companies/companyQueries";
import { downloadBrief } from "./engagementApi";
import { millions } from "./engagementList";
import { isUpcoming } from "../../data_hub/companies/companyStewardship";
import { engagementPath, metaText, stageText, type OnePage } from "./engagements";
import { valueText } from "./standards";
import { Icon } from "../../../components/Icon";
import { GAP } from "../../../lib/gap";

type Format = "docx" | "pdf";
const pct = (v: number | null | undefined): string => (v == null ? "—" : `${v.toLocaleString("en-GB", { maximumFractionDigits: 1 })} %`);

/** One card on the right: a few facts about the company, each a name and its value. */
function Facts({ title, icon, rows, children }: { title: string; icon: "Portfolio" | "Transition" | "Shareholder meeting"; rows: [string, string][]; children?: React.ReactNode }) {
  return (
    <section className="dk-fact-card" data-box="card" aria-label={title}>
      <h3><Icon name={icon} />{title}</h3>
      <dl>{rows.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
      {children}
    </section>
  );
}

/** `Prepare`: one page before the next talk, made from the record alone; at the right the holding, the plan and the shareholder meeting. */
export function Prepare({ page }: { page: OnePage }) {
  const [format, setFormat] = useState<Format>("docx");
  const file = useMutation({ mutationFn: () => downloadBrief(page.engagement_id, format) });
  const company = page.company_uuid ?? undefined;
  const meetings = useIssuerMeetings(company);
  const meeting = meetings.data?.filter(isUpcoming).map((m) => m.meeting_date!).sort()[0]; // a meeting still to come; none is said as none
  const analysis = useQuery({ queryKey: ["transition", "analysis"], queryFn: workbench.analysis, enabled: company !== undefined });
  const plan = analysis.data?.companies.find((c) => c.issuer_ref === page.company_id) ?? analysis.data?.companies.find((c) => c.company.toLowerCase() === page.company.toLowerCase());
  const contacts = page.events.filter((e) => e.contact_id).slice(0, 3);
  const open = page.promises.filter((p) => p.status === "open");
  const kept = page.promises.filter((p) => p.status === "verified");
  return (
    <>
      <div className="dk-bar pf-filters">
        <a href={engagementPath(page.engagement_id)}>Back to the engagement</a>
        <a href="#/stewardiq/log"><Icon name="Note" />Log this meeting</a>
        <span className="pf-end wg-actions">
          <select aria-label="Format" value={format} onChange={(e) => setFormat(e.target.value as Format)}><option value="docx">Word</option><option value="pdf">PDF</option></select>
          <button type="button" className="wg-button" disabled={file.isPending} aria-busy={file.isPending} onClick={() => file.mutate()}><Icon name="Download" />Export</button>
        </span>
      </div>
      {file.isError && <p className="error-text" role="alert">{detailOf(file.error)}</p>}
      <div className="dk-prepare">
        <article className="dk-brief">
          <p className="muted">{page.company}{GAP}{metaText(page)}{GAP}<span>Internal</span></p>
          <h2>What we want</h2>
          <p>{page.goal ?? page.question ?? "No goal yet"}</p>
          <h2>Where we stand</h2>
          {contacts.length === 0 ? <p className="muted">No contact yet.</p> : <ul>{contacts.map((c) => <li key={c.contact_id}>{c.title}{c.at && <span className="muted">, {dayMonth(c.at)}</span>}{c.text && <><br />{c.text}</>}</li>)}</ul>}
          {page.next_step && <p>Next step: {page.next_step.text}{page.next_step.due && `, ${dayMonth(page.next_step.due)}`}</p>}
          {page.not_met.length > 0 && (
            <>
              <h2>What the company does not meet yet</h2>
              <ul>{page.not_met.map((n) => <li key={n.text}>{n.text}<span className="muted">. Found: {valueText(n.value, n.unit)}{n.source && `, ${n.source}`}</span></li>)}</ul>
            </>
          )}
          <h2>Open promises</h2>
          {open.length === 0 ? <p className="muted">None.</p> : <ul>{open.map((p) => <li key={p.commitment_id}>{p.text}{p.due && <span className="muted">, due {dayMonth(p.due)}</span>}</li>)}</ul>}
          {kept.length > 0 && (
            <>
              <h2>Kept promises</h2>
              <ul>{kept.map((p) => <li key={p.commitment_id}>{p.text}<span className="muted">. Kept</span></li>)}</ul>
            </>
          )}
          <h2>Questions</h2>
          {page.open_questions.length === 0 ? <p className="muted">None are open from earlier contacts.</p> : <ul>{page.open_questions.map((q, i) => <li key={i}>{q.question}{q.asked_on && <span className="muted">, asked on {dayMonth(q.asked_on)}</span>}</li>)}</ul>}
        </article>
        <aside aria-label="About the company">
          <Facts title="Our holding" icon="Portfolio" rows={page.held_eur === null ? [["Value", "You may not see holdings"]] : [["Value", page.portfolios ? `€${millions(page.held_eur)}m` : "Not held"], ["Portfolios", String(page.portfolios ?? 0)]]} />
          {plan && (
            <Facts title="Plan against action" icon="Transition" rows={[["What the plan does (walk)", pct(plan.walk_talk.walk_pct)], ["What the plan says (talk)", pct(plan.walk_talk.talk_pct)], ["Capex against pathway", plan.capex.gap_pp == null ? "—" : `${plan.capex.gap_pp > 0 ? "+" : "−"}${Math.abs(plan.capex.gap_pp).toLocaleString("en-GB", { maximumFractionDigits: 1 })} pp`]]}>
              <a href={`#/transition/company/${encodeURIComponent(plan.issuer_ref)}`}>Open plan assessment</a>
            </Facts>
          )}
          <Facts title="Shareholder meeting" icon="Shareholder meeting" rows={[["Next meeting", meeting ? dayMonth(meeting) : "None on file"], ["Escalation", stageText(page.escalation_stage).replace(GAP, ", ")]]} />
        </aside>
      </div>
    </>
  );
}
