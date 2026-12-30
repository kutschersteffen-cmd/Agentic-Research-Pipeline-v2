import { type ReactNode, type Ref } from "react";
import { markPressed } from "../../lib/pressedButton";
import { MODE_LABEL, MODES, READ_ONLY_PLACEHOLDER, sendsComposer, type Mode } from "../../lib/agent";
import { Icon } from "../../components/Icon";
import { useMention } from "./useMention";

type Copy = { label: string; submit: string; help: string; placeholder: string };

/** The chat box: the same size at the same place on every screen of Agent ARP. Its text scrolls inside; its options open over the page. */
export function Composer({ copy, compact, mode, onMode, options, text, onText, maxLength, input, readOnly, closed, sending, canSend, onSend, onStop }: {
  copy: Copy;
  /** One line high until something is typed (the RFP page, where the list wants the room). */
  compact?: boolean;
  /** The chosen result, null when the box talks to one document and has nothing to choose. */
  mode: Mode | null;
  onMode: (m: Mode) => void;
  options?: ReactNode;
  text: string;
  onText: (t: string) => void;
  maxLength?: number;
  input: Ref<HTMLTextAreaElement>;
  /** The person's role reads chats but does not ask. */
  readOnly: boolean;
  /** Nothing can be typed now (a document is still loading). */
  closed: boolean;
  sending: boolean;
  canSend: boolean;
  onSend: () => void;
  /** While ARP answers: the button that stops it. */
  onStop?: () => void;
}) {
  const mention = useMention(text, onText);
  return (
    <div className={compact ? "ag-box ag-compact" : "ag-box"}>
      <form aria-label="Chat box" data-box="chat" onSubmit={(e) => { e.preventDefault(); onSend(); }}>
        {mention.list}
        <textarea
          {...(mention.list ? mention.field : {})}
          {...mention.focus}
          onSelect={(e) => mention.onCursor(e.currentTarget)}
          id="agent-brief"
          ref={input}
          aria-label={copy.label}
          aria-describedby="agent-brief-help"
          value={text}
          maxLength={maxLength}
          disabled={readOnly || closed}
          placeholder={readOnly ? READ_ONLY_PLACEHOLDER : copy.placeholder}
          onChange={(e) => { mention.onCursor(e.target); onText(e.target.value); }}
          onKeyDown={(e) => {
            if (mention.onKeyDown(e)) return;
            if (!sendsComposer({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing })) return;
            e.preventDefault();
            const submit = e.currentTarget.form!.querySelector<HTMLElement>('[type="submit"]');
            if (submit) markPressed(submit);
            onSend();
          }}
        />
        <div className="ag-box-foot">
          {mode && (
            <span className="seg" role="group" aria-label="Result">
              {MODES.map((m) => <button key={m} type="button" disabled={readOnly} aria-pressed={m === mode} onClick={() => onMode(m)}>{MODE_LABEL[m]}</button>)}
            </span>
          )}
          {options}
          <p id="agent-brief-help" title="Enter sends, Shift+Enter adds a line">{readOnly ? "" : copy.help}</p>
          {onStop ? <button type="button" className="secondary ag-submit" onClick={onStop}><Icon name="Stop" />Stop</button>
            : <button type="submit" className="ag-submit" disabled={!canSend || !text.trim()} aria-busy={sending}><Icon name="Send" />{copy.submit}</button>}
        </div>
      </form>
    </div>
  );
}
