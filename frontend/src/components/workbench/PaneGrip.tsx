import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

const STEP = 16; // px per arrow key

type Props = {
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (next: number) => void;
  /** Double click: back to the pane's default width. */
  onReset?: () => void;
  /** The edge of the pane the grip sits on: "right" for a pane on the left (the rail, a list pane), "left" for the pane on the right. */
  side?: "left" | "right";
};

/** The 1 px hairline you drag, or move with the keyboard, to set a pane's width (spec workbench-shell 3.4). Arrow keys move the edge
 * 16 px: the pane gets wider towards the page's centre, so ArrowLeft widens a right pane and ArrowRight a left pane. Home sets the
 * minimum, End the maximum. */
export function PaneGrip({ label, value, min, max, onChange, onReset, side = "right" }: Props) {
  const start = useRef<{ x: number; w: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const widen = side === "left" ? -1 : 1; // the sign of a pointer move to the right
  const widerKey = side === "left" ? "ArrowLeft" : "ArrowRight";
  const narrowerKey = side === "left" ? "ArrowRight" : "ArrowLeft";
  const down = (e: PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    start.current = { x: e.clientX, w: value };
    setDragging(true);
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (start.current) onChange(start.current.w + widen * (e.clientX - start.current.x));
  };
  const stop = () => { start.current = null; setDragging(false); };
  const key = (e: KeyboardEvent<HTMLDivElement>) => {
    const next = e.key === widerKey ? value + STEP : e.key === narrowerKey ? value - STEP : e.key === "Home" ? min : e.key === "End" ? max : null;
    if (next === null) return;
    e.preventDefault();
    onChange(next);
  };
  return (
    <div
      className={`wb-pane-grip wb-pane-grip-${side}`}
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      tabIndex={0}
      aria-valuenow={Math.round(value)}
      aria-valuemin={min}
      aria-valuemax={max}
      data-drag={dragging || undefined}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={stop}
      onPointerCancel={stop}
      onKeyDown={key}
      onDoubleClick={onReset}
    />
  );
}
