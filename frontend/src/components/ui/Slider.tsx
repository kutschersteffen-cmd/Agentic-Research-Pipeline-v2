import "./ui.css";
import type { CSSProperties } from "react";

/** A number picked on a track, which is filled up to it. */
export function Slider({ name, min, max, step, value, disabled, onChange }: { name: string; min: number; max: number; step: number; value: number; disabled?: boolean; onChange: (value: number) => void }) {
  return (
    <input type="range" className="ui-slider" aria-label={name} min={min} max={max} step={step} value={value} disabled={disabled}
      style={{ "--at": (value - min) / (max - min || 1) } as CSSProperties} onChange={(e) => onChange(Number(e.target.value))} />
  );
}
