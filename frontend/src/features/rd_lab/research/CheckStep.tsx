import { useId, useState, type FormEvent } from "react";
import { Modal } from "../../../components/ui/Modal";
import { Failure, Field, Pill, useRights } from "../../../pages/theme-builder/parts";
import { dateText } from "../../../lib/runs";
import { overrule, useFolderAction } from "./api";
import { contentOf, stepOf, type FolderView } from "./contents";
import { byHand, folderHref, num, OBJECTION } from "./words";

export function CheckStep({ folder }: { folder: FolderView }) {
  const check = contentOf(folder, "check")!;
  const { problems = [], overruled = [], saved_by } = stepOf(folder, "check").record!;
  const { mayApprove } = useRights();
  const [asked, setAsked] = useState<string | null>(null);
  const results = contentOf(folder, "calculation")?.results ?? [];
  const listed = (title: string, texts: string[]) => texts.length > 0 && <section className="tb-section"><h3>{title}</h3><ul className="rs-list">{texts.map((t, i) => <li key={i}>{t}</li>)}</ul></section>;
  return (
    <>
      {byHand(saved_by)
        ? <p className="tb-intro">{saved_by} entered this check by hand and named "{check.checked_with}" as the reader. ARP does not know whether the reader had seen the result.</p>
        : <p className="tb-intro">A second reader ({check.checked_with}) got the question, the findings and the assumptions, but not the result, and calculated the values with its own program.</p>}
      <div className="tb-table-wrap">
        <table className="tb-table" aria-label="Both calculations">
          <thead><tr><th>Company</th><th className="tb-w-number">Value, ARP</th><th className="tb-w-number">Value, check</th><th className="tb-w-number">Change, ARP</th><th className="tb-w-number">Change, check</th><th className="tb-w-type">Same result</th></tr></thead>
          <tbody>
            {results.map(({ company, answer }) => {
              const second = check.companies.find((c) => c.company === company);
              const differs = !second || problems.some((p) => p.startsWith(`${company}:`));
              return (
                <tr key={company}>
                  <td>{company}<small className="rs-under">{answer.unit}</small></td>
                  <td className="tb-number">{num(answer.before.enterprise_value)}</td><td className="tb-number">{second ? num(second.enterprise_value) : "–"}</td>
                  <td className="tb-number">{num(answer.value_change ?? 0, { signed: true })}</td><td className="tb-number">{second ? num(second.value_change, { signed: true }) : "–"}</td>
                  <td><Pill tone={differs ? "bad" : "good"}>{differs ? "No" : "Yes"}</Pill></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {problems.length > 0 && (
        <section className="tb-section">
          <h3>What has to be cleared up</h3>
          <ul className="rs-lines rs-problems">
            {problems.map((p) => (
              <li key={p}>
                <div>{p}</div>
                {p.startsWith(OBJECTION) && mayApprove(null) && <button type="button" className="secondary" onClick={() => setAsked(p)}>Overrule</button>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {overruled.length > 0 && (
        <section className="tb-section"><h3>Overruled by a person</h3><ul className="rs-list">{overruled.map((o, i) => <li key={i}>{o.objection}<small className="rs-under">{o.by}, {dateText(o.at)}: {o.reason}</small></li>)}</ul></section>
      )}
      {listed("Remarks", check.remarks)}
      {check.counter_evidence.length > 0 && (
        <section className="tb-section"><h3>Evidence against it</h3><ul className="rs-list">{check.counter_evidence.map((c, i) => <li key={i}>{c.claim} <a href={c.url} target="_blank" rel="noreferrer">Open the study</a></li>)}</ul></section>
      )}
      {asked && <OverruleWindow folder={folder} objection={asked} last={problems.length === 1} onClose={() => setAsked(null)} />}
    </>
  );
}

function OverruleWindow({ folder, objection, last, onClose }: { folder: FolderView; objection: string; last: boolean; onClose: () => void }) {
  const form = useId();
  const [reason, setReason] = useState("");
  const send = useFolderAction(folder.folder_id, (why: string) => overrule(folder, objection, why), (now) => {
    onClose();
    if (now.next_state !== "problem") window.location.hash = folderHref(folder.folder_id); // the page then shows the agent at work
  });
  const submit = (e: FormEvent) => { e.preventDefault(); send.mutate(reason.trim()); };
  return (
    <Modal title="Overrule this objection" onClose={onClose} foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        <button type="submit" form={form} disabled={!reason.trim() || send.isPending} aria-busy={send.isPending}>{last ? "Overrule and continue" : "Overrule"}</button>
      </>
    )}>
      <form id={form} className="tb-pane" onSubmit={submit}>
        <p>{objection.slice(OBJECTION.length)}</p>
        <Field label="Why it does not hold"><textarea value={reason} required rows={3} maxLength={1000} onChange={(e) => setReason(e.target.value)} /></Field>
        <p className="muted">The objection and your reason stay in the folder, and the report names them.</p>
        <Failure of={send.error} />
      </form>
    </Modal>
  );
}
