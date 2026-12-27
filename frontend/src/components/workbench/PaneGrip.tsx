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
};

/** The line on the left edge of the right panel that you drag, or move with the keyboard, to set its width (spec workbench-shell 3.4).
 * Only this panel has one: the panes on the left have a fixed width. ArrowLeft makes it 16 px wider, ArrowRight narrower; Home sets the
 * minimum, End the maximum. */
export function PaneGrip({ label, value, min, max, onChange, onReset }: Props) {
  const start = useRef<{ x: number; w: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const down = (e: PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    start.current = { x: e.clientX, w: value };
    setDragging(true);
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (start.current) onChange(start.current.w - (e.clientX - start.current.x));
  };
  const stop = () => { start.current = null; setDragging(false); };
  const key = (e: KeyboardEvent<HTMLDivElement>) => {
    const next = e.key === "ArrowLeft" ? value + STEP : e.key === "ArrowRight" ? value - STEP : e.key === "Home" ? min : e.key === "End" ? max : null;
    if (next === null) return;
    e.preventDefault();
    onChange(next);
  };
  return (
    <div
      className="wb-pane-grip"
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
