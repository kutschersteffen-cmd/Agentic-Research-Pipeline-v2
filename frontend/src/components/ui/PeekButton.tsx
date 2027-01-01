import type { KeyboardEvent } from "react";

/** Shows the values of before for as long as it is held; a press from a screen reader or a switch turns them on and off. */
export function PeekButton({ children, peeking, onPeek }: { children: string; peeking: boolean; onPeek: (peeking: boolean) => void }) {
  const isPress = (e: KeyboardEvent) => e.key === " " || e.key === "Enter";
  const end = () => { if (peeking) onPeek(false); };
  return (
    <button type="button" className="secondary ui-peek" aria-pressed={peeking}
      onPointerDown={() => onPeek(true)} onPointerUp={end} onPointerLeave={end} onPointerCancel={end} onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => { if (isPress(e)) { e.preventDefault(); if (!e.repeat) onPeek(true); } }} onKeyUp={(e) => { if (isPress(e)) { e.preventDefault(); end(); } }} onBlur={end}
      onClick={(e) => { if (e.detail === 0) onPeek(!peeking); }}>{children}</button>
  );
}
