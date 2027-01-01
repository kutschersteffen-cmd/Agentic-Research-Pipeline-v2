import { OriginalLink } from "../../../../components/OriginalPage";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { checkReason, checkResult, checks, factName, ruleId, ruleName } from "../../../stewardiq/proxybeacon/reviews";
import { errorDetail, type MeetingFact } from "../../../stewardiq/proxybeacon/votes";
import { useCanEdit } from "../useCanEdit";
import { byHand, deciderOf, directionText, factsHref, meetingApi, providerText, suggestedReason, useMeetingsChanged, valueText, type Line, type MeetingPage } from "./meetings";
import { Icon } from "../../../../components/Icon";
import { GAP } from "../../../../lib/gap";

const MIN_BY_HAND = 20;
const MIN_REASON = 10;
const DIRECTIONS = ["for", "against", "abstain"];

/** Where a value was read: the page, the passage and a link to the filing. */
function Passage({ fact, page }: { fact: MeetingFact; page: MeetingPage }) {
  const filing = fact.document_id === page.document?.document_id ? page.document : null;
  return (
    <div className="pxu-passage">
      <p className="muted">{[factName(fact.fact_key), fact.director_name, filing?.form, fact.page != null && `p. ${fact.page}`].filter(Boolean).join(", ")}: {valueText(fact)}</p>
      {fact.quote && <blockquote>{fact.quote}</blockquote>}
      {filing?.source_url && <OriginalLink title={filing.title ?? "Filing"} src={filing.source_url} quote={fact.quote} page={fact.page}>Open the filing</OriginalLink>}
    </div>
  );
}

function Recommendation({ page, line }: { page: MeetingPage; line: Line }) {
  const decider = deciderOf(line, page.facts);
  const rec = line.item.recommendation;
  return (
    <>
      <dl className="aprj-facts">
        <dt>Recommendation</dt><dd><strong data-need={line.open || undefined}>{directionText(line.direction)}</strong>{byHand(line) && `${GAP}By hand`}</dd>
        {decider && <><dt>Rule</dt><dd>{decider.rule}</dd></>}
        {decider?.value && <><dt>Value</dt><dd>{decider.value}</dd></>}
        {decider?.limit && <><dt>Limit</dt><dd>{decider.limit}</dd></>}
        <dt>Provider</dt><dd>{providerText(line)}</dd>
        {byHand(line) && <><dt>Decided by</dt><dd>{rec!.override_by}</dd><dt>Reason</dt><dd>{rec!.override_reason}</dd></>}
        {line.reason && <><dt>Why ARP differs</dt><dd>{line.reason.text} <span className="muted">({line.reason.by})</span></dd></>}
      </dl>
      {!!decider?.facts.length && <section><h3 className="aprj-sub">Source</h3>{decider.facts.map((f) => <Passage key={f.fact_id} fact={f} page={page} />)}</section>}
    </>
  );
}

/** Every rule of the guidelines that looked at the item. */
function Rules({ line }: { line: Line }) {
  const rows = line.item.recommendation ? checks(line.item.recommendation) : [];
  if (!rows.length) return null;
  return (
    <section>
      <h3 className="aprj-sub">Rules for this item</h3>
      <ul className="pxu-rules">{rows.map((t) => <li key={ruleId(t)}><span>{ruleName(ruleId(t))}<small className="muted">{checkReason(t)}</small></span><span>{checkResult(t)}</span></li>)}</ul>
    </section>
  );
}

/** A person's own direction for the item; it counts at once. */
function ByHand({ page, line, onClose }: { page: MeetingPage; line: Line; onClose?: () => void }) {
  const changed = useMeetingsChanged();
  const [direction, setDirection] = useState("");
  const [reason, setReason] = useState("");
  const save = useMutation({ mutationFn: () => meetingApi.decide(page.meeting_id, line, direction, reason), onSuccess: () => { onClose?.(); return changed(); } });
  return (
    <form className="pxu-form" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <fieldset className="aprj-choice pxu-directions">
        <legend>Your recommendation</legend>
        {DIRECTIONS.map((d) => <label key={d}><input type="radio" name="direction" value={d} checked={direction === d} onChange={() => setDirection(d)} />{directionText(d)}</label>)}
      </fieldset>
      <label className="field-label">Reason<textarea rows={4} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <p className="muted">At least {MIN_BY_HAND} characters. The reason goes to Proxy Desk with the item.</p>
      {save.isError && <p className="error-text" role="alert">{errorDetail(save.error)}</p>}
      <div className="row-actions">
        <button type="submit" className="primary-button" disabled={!direction || reason.trim().length < MIN_BY_HAND || save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button>
        {onClose && <button type="button" className="secondary" onClick={onClose}>Cancel</button>}
      </div>
    </form>
  );
}

/** Why ARP differs from the provider, drafted from the rule. */
function WhyDifferent({ page, line, onChange }: { page: MeetingPage; line: Line; onChange: () => void }) {
  const changed = useMeetingsChanged();
  const [text, setText] = useState(() => suggestedReason(line, page.facts));
  const save = useMutation({ mutationFn: () => meetingApi.saveReason(page.meeting_id, line.item.item_id, text), onSuccess: () => changed() });
  return (
    <form className="pxu-form" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <label className="field-label">Why ARP differs<textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} /></label>
      <p className="muted">Suggested from the rule. Edit it if needed.</p>
      {save.isError && <p className="error-text" role="alert">{errorDetail(save.error)}</p>}
      <div className="row-actions">
        <button type="submit" className="primary-button" disabled={text.trim().length < MIN_REASON || save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save reason</button>
        <button type="button" className="secondary" onClick={onChange}>Change recommendation</button>
      </div>
    </form>
  );
}

function Decision({ page, line }: { page: MeetingPage; line: Line }) {
  const [changing, setChanging] = useState(false);
  if (changing) return <ByHand page={page} line={line} onClose={() => setChanging(false)} />;
  if (line.open) {
    return (
      <>
        {line.missing.length > 0 && <p><a href={factsHref(page.meeting_id)}>Enter the missing facts</a>, or decide the item yourself if the filing does not say.</p>}
        <ByHand page={page} line={line} />
      </>
    );
  }
  // A reason belongs to the directions it was written for, so a new pair starts from a new draft.
  if (line.reason_missing) return <WhyDifferent key={`${line.direction}/${providerText(line)}`} page={page} line={line} onChange={() => setChanging(true)} />;
  return <button type="button" className="secondary" onClick={() => setChanging(true)}>Change recommendation</button>;
}

/** The picked item in the panel: the recommendation with its rule and source, then what a person can decide on it. */
export function ItemPanel({ page, line }: { page: MeetingPage; line: Line }) {
  const canEdit = useCanEdit();
  return (
    <div className="pxu-panel">
      <Recommendation page={page} line={line} />
      {canEdit && !page.release && <Decision page={page} line={line} />}
      <Rules line={line} />
    </div>
  );
}
