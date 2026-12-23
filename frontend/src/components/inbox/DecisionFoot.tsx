import { useState } from "react";
import type { Decision, InboxPart, PartButton } from "../../lib/inbox";

type Change = NonNullable<InboxPart["change"]>;
/** What the person filled in, without the task, the part and the etag. */
export type Answer = Pick<Decision, "verb" | "reason" | "value" | "share" | "quote">;

const SHARES = ["Almost all", "Large", "Small"];
/** Up to this many options stand side by side; more go into a select. */
const SIDE_BY_SIDE = 4;

function reasonLabel({ verb, label }: PartButton): string {
  if (verb === "change") return "Reason";
  if (verb === "send_back") return "Why do you send this back?";
  if (verb === "approve") return "Why is this fine?";
  return label === "Decline" ? "Why do you decline this?" : "Why do you reject this?";
}

function Choice({ label, options, value, onPick }: { label: string; options: string[]; value: string; onPick: (v: string) => void }) {
  if (options.length > SIDE_BY_SIDE) {
    return (
      <label className="ibx-field"><span>{label}</span>
        <select value={value} onChange={(e) => onPick(e.target.value)}>
          {!options.includes(value) && <option value={value}>{value}</option>}
          {options.map((o) => <option key={o}>{o}</option>)}
        </select>
      </label>
    );
  }
  return (
    <fieldset className="ibx-field"><legend>{label}</legend>
      <div className="ibx-choice">
        {options.map((o) => <label key={o}><input type="radio" name={label} checked={o === value} onChange={() => onPick(o)} />{o}</label>)}
      </div>
    </fieldset>
  );
}

function AnswerForm({ button, change, askQuote, busy, onSend, onCancel }: {
  button: PartButton; change: Change | null; askQuote: boolean; busy: boolean; onSend: (a: Answer) => void; onCancel: () => void;
}) {
  const [value, setValue] = useState(button.value ?? change?.value ?? "");
  const [share, setShare] = useState("");
  const [quote, setQuote] = useState("");
  const [reason, setReason] = useState("");
  const withShare = !!change?.share && value === "Belongs"; // a company that does not belong has no share
  const withQuote = !!change && (change.quote || askQuote);
  const send = () => onSend({ verb: button.verb, reason: reason.trim(), value: change ? value : null, share: withShare && share ? share : null, quote: withQuote ? quote.trim() : null });
  return (
    <form className="ibx-form" onSubmit={(e) => { e.preventDefault(); send(); }}>
      {change?.kind === "choice" && <Choice label={change.label} options={change.options ?? []} value={value} onPick={setValue} />}
      {change?.kind === "text" && <label className="ibx-field"><span>{change.label}</span><input type="text" value={value} onChange={(e) => setValue(e.target.value)} /></label>}
      {withShare && <Choice label="Share of business" options={SHARES} value={share} onPick={setShare} />}
      {withQuote && <label className="ibx-field"><span>Sentence from the report</span><textarea rows={3} value={quote} onChange={(e) => setQuote(e.target.value)} /></label>}
      <label className="ibx-field"><span>{reasonLabel(button)}</span><textarea rows={3} autoFocus={!change} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <div className="ibx-buttons">
        <button type="submit" disabled={busy || !reason.trim()} aria-busy={busy}>{change ? "Save" : button.label}</button>
        <button type="button" className="ibx-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

const key = (b: PartButton, first: boolean): string | undefined => (first ? "a" : b.verb === "change" ? "o" : b.verb === "approve" || b.verb === "retry" ? undefined : "r");

/** The foot of a part: its buttons, each sent at once or, where it needs a reason, through a form that keeps what was typed when the
 * server refuses. `data-key` is the letter that presses a button. */
export function DecisionFoot({ part, busy, error, onSend }: { part: InboxPart; busy: boolean; error: string | null; onSend: (a: Answer) => void }) {
  const [open, setOpen] = useState<PartButton | null>(null);
  const buttons = part.buttons ?? [];
  const failed = error && <p className="rv-error" role="alert">{error}</p>;
  if (open) {
    return <>{failed}<AnswerForm button={open} change={open.verb === "change" ? part.change ?? null : null} askQuote={!!error?.includes("Paste the sentence")} busy={busy} onSend={onSend} onCancel={() => setOpen(null)} /></>;
  }
  const undecided = buttons.length > 0 && buttons.every((b) => b.verb === "change");
  return (
    <>
      {failed}
      {undecided && <p className="ibx-note">ARP could not decide. What is right?</p>}
      <div className="ibx-buttons">
        {buttons.map((b, i) => (
          <button key={b.label} type="button" data-key={key(b, i === 0)} className={i > 0 || undecided ? "ibx-ghost" : undefined} disabled={busy} aria-busy={busy}
            onClick={() => (b.reason ? setOpen(b) : onSend({ verb: b.verb, reason: "" }))}>{b.label}</button>
        ))}
      </div>
    </>
  );
}
