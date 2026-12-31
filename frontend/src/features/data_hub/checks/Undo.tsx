import { useEffect, useState } from "react";

export type Message = { text: string; undo?: () => Promise<unknown> };
const SHOWN_MS = 5000;

/** What was just done, for five seconds, with the button that takes it back. */
export function Undo({ message, onGone }: { message: Message | null; onGone: () => void }) {
  return message && <Shown key={message.text} message={message} onGone={onGone} />;
}

function Shown({ message, onGone }: { message: Message; onGone: () => void }) {
  const [failure, setFailure] = useState("");
  useEffect(() => {
    const timer = setTimeout(onGone, SHOWN_MS);
    return () => clearTimeout(timer);
  }, [message, onGone]);
  const undo = message.undo;
  return (
    <div className="dc-toast" role="status">
      <span>{message.text}</span>
      {undo && <button type="button" className="link-button" onClick={() => undo().then(onGone, (e: Error) => setFailure(e.message.replace(/^\d{3}: /, "")))}>Undo</button>}
      {failure && <span className="error-text">{failure}</span>}
    </div>
  );
}
