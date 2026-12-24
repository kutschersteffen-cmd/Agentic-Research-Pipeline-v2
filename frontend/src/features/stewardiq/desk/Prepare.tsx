import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { downloadBrief } from "./engagementApi";
import { engagementPath, lastContact, metaText, type OnePage } from "./engagements";
import { valueText } from "./standards";
import { Icon } from "../../../components/Icon";

type Format = "docx" | "pdf";

/** `Prepare`: one page before the next talk, made from the record alone. */
export function Prepare({ page }: { page: OnePage }) {
  const [format, setFormat] = useState<Format>("docx");
  const file = useMutation({ mutationFn: () => downloadBrief(page.engagement_id, format) });
  const last = lastContact(page.events);
  const open = page.promises.filter((p) => p.status === "open");
  return (
    <>
      <div className="dk-bar pf-filters">
        <a href={engagementPath(page.engagement_id)}>Back to the engagement</a>
        <span className="pf-end wg-actions">
          <select aria-label="Format" value={format} onChange={(e) => setFormat(e.target.value as Format)}><option value="docx">Word</option><option value="pdf">PDF</option></select>
          <button type="button" className="wg-button" disabled={file.isPending} aria-busy={file.isPending} onClick={() => file.mutate()}><Icon name="Download" />Export</button>
        </span>
      </div>
      {file.isError && <p className="error-text" role="alert">{detailOf(file.error)}</p>}
      <article className="dk-brief">
        <p className="muted">Internal</p>
        <h2>What we want</h2>
        <p>{page.goal ?? page.question ?? "No goal yet"}</p>
        <p className="muted">{metaText(page)}</p>
        <h2>Where we stand</h2>
        {last ? <p>{last.title}{last.at && <span className="muted">, {dayMonth(last.at)}</span>}{last.text && <><br />{last.text}</>}</p> : <p className="muted">No contact yet.</p>}
        {page.next_step && <p>Next step: {page.next_step.text}{page.next_step.due && `, ${dayMonth(page.next_step.due)}`}</p>}
        {page.not_met.length > 0 && (
          <>
            <h2>What the company does not meet yet</h2>
            <ul>{page.not_met.map((n) => <li key={n.text}>{n.text}<span className="muted">. Found: {valueText(n.value, n.unit)}{n.source && `, ${n.source}`}</span></li>)}</ul>
          </>
        )}
        <h2>Open promises</h2>
        {open.length === 0 ? <p className="muted">None.</p> : <ul>{open.map((p) => <li key={p.commitment_id}>{p.text}{p.due && <span className="muted">, due {dayMonth(p.due)}</span>}</li>)}</ul>}
        <h2>Questions</h2>
        {page.open_questions.length === 0 ? <p className="muted">None are open from earlier contacts.</p> : <ul>{page.open_questions.map((q, i) => <li key={i}>{q.question}{q.asked_on && <span className="muted">, asked on {dayMonth(q.asked_on)}</span>}</li>)}</ul>}
      </article>
    </>
  );
}
