import { useEffect, useState } from "react";
import { apiMessage } from "../../../lib/apiError";

export type Message = { text: string; undo?: () => Promise<unknown> };
const SHOWN_MS = 5000;

/** What was just done, for five seconds, with the button that takes it back. */
export function Undo({ message, onGone }: { message: Message | null; onGone: () => void }) {
  return message && <Shown key={message.text} message={message} onGone={onGone} />;
}

function Shown({ message, onGone }: { message: Message; onGone: () => void }) {
  const [failure, setFailure] = useState("");
  const [pressed, setPressed] = useState(false); // from the press on it stays until ARP answered, and with a failure until the next message
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (pressed) return;
    const timer = setTimeout(onGone, SHOWN_MS);
    return () => clearTimeout(timer);
  }, [message, onGone, pressed]);
  const undo = message.undo && (() => {
    setPressed(true);
    setBusy(true);
    setFailure("");
    message.undo!().then(onGone, (e: Error) => setFailure(apiMessage(e))).finally(() => setBusy(false));
  });
  return (
    <div className="dc-toast" role="status">
      <span>{message.text}</span>
      {undo && <button type="button" className="link-button" disabled={busy} aria-busy={busy} onClick={undo}>Undo</button>}
      {failure && <span className="error-text" role="alert">{failure}</span>}
    </div>
  );
}
