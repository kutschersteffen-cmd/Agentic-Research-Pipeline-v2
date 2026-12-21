import { useEffect, useRef, useState, type ReactNode } from "react";

interface Props {
  /** What the chat is about, shown over the Ask bar ("Research Desk"; an Argus step later). */
  context: string;
  /** The phase label beside the Ask bar: READY, WORKING or DONE. */
  phase: string;
  placeholder: string;
  /** False keeps the ask button off whatever is typed (e.g. nothing picked yet). */
  ready: boolean;
  /** Called with the trimmed question; the box empties when it resolves true. */
  onAction: (question: string) => Promise<boolean>;
  /** Shown above the ask box (the question, a say line). */
  say?: ReactNode;
  /** Shown under the ask box (scope chips, mode toggle). */
  children?: ReactNode;
  /** Puts this text in the ask box and focuses it, without sending; pass a new object to do it again. */
  prefill?: { text: string };
}

/** Compact geometric Orb drawing beside the Ask input; stays still when idle and animates as soon as a question is sent. */
function MiniOrb({ moving }: { moving: boolean }) {
  return (
    <span
      className={`orb-mini${moving ? " moving" : ""}`}
      data-moving={moving ? "true" : "false"}
      aria-hidden="true"
    >
      <svg width="26" height="26" viewBox="0 0 28 28" fill="none">
        <circle className="orb-ring-outer" cx="14" cy="14" r="11" stroke="currentColor" strokeWidth="1.2" strokeDasharray="5 3" />
        <ellipse className="orb-ring-inner" cx="14" cy="14" rx="10" ry="4.5" transform="rotate(-28 14 14)" stroke="currentColor" strokeWidth="1.15" />
        <circle className="orb-core" cx="14" cy="14" r="3" fill="currentColor" />
      </svg>
    </span>
  );
}

/** Simplified Ask ARP bar: compact inline Orb beside the ask field that starts moving the moment a question is sent. */
export function OrbChat({ context, phase, placeholder, ready, onAction, say, children, prefill }: Props) {
  const [text, setText] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (!prefill) return;
    setText(prefill.text);
    input.current?.focus();
  }, [prefill]);
  const [busy, setBusy] = useState(false);
  const q = text.trim();
  const moving = busy || phase === "WORKING";

  return (
    <section className="orb-chat" aria-label="Ask ARP" data-box="chat">
      <div className="orb-chat-head">
        <span className="orb-chat-title">Ask ARP · {context}</span>
        <span className={`orb-label orb-chat-phase${moving ? " working" : ""}`}>
          <i aria-hidden="true" />
          {busy ? "WORKING" : phase}
        </span>
      </div>
      <div className="orb-chat-body">
        {say}
        <form
          className="orb-chat-form"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!q || !ready || busy) return;
            setBusy(true);
            if (await onAction(q)) setText("");
            setBusy(false);
          }}
        >
          <MiniOrb moving={moving} />
          <input
            ref={input}
            type="text"
            aria-label={placeholder}
            placeholder={placeholder}
            value={text}
            onChange={(e) => setText(e.target.value)}
            autoComplete="off"
            enterKeyHint="send"
          />
          <button type="submit" className="primary-button" disabled={!q || !ready || busy}>
            Ask
          </button>
        </form>
        {children}
      </div>
    </section>
  );
}
