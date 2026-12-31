import { useState } from "react";
import type { ThemeRef } from "../../theme-builder/address";
import { Field } from "../../theme-builder/parts";
import { useThemeAction } from "../../theme-builder/themeApi";
import { useThemeProfile } from "../profile-window/profileApi";
import { startValues } from "./valuesApi";

/** Asks for a cost limit before the values are read; none is allowed. It starts with `first`, the limit of the profile. */
export function LimitForm({ label, first, busy, onStart, onCancel }: { label: string; first?: number; busy: boolean; onStart: (limit: number | null) => void; onCancel: () => void }) {
  const [entered, setText] = useState<string | null>(null);
  const text = entered ?? String(first ?? "");
  const typed = text.trim() === "" ? null : Number(text);
  const ok = typed === null || (Number.isFinite(typed) && typed > 0);
  return (
    <form className="tb-note" aria-label={label} onSubmit={(e) => { e.preventDefault(); if (ok) onStart(typed); }}>
      <Field label="Cost limit in USD"><input type="number" min={0} step="any" inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <p className="muted">{typed === null ? "No limit." : `The run stops when the companies it has finished cost ${typed} USD.`}</p>
      <div className="tb-actions">
        <button type="submit" disabled={!ok || busy} aria-busy={busy}>{label}</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

/** "Read the values" from the tabs Review and Values and the Classification: asks for the cost limit first, starting with the limit of the profile, as the tab Run does. */
export function useReadValues(theme: ThemeRef) {
  const limit = useThemeProfile(theme).data?.settings.cost_limit_usd;
  const [asking, setAsking] = useState(false);
  const read = useThemeAction((costLimit: number | null) => startValues(theme, costLimit), () => setAsking(false));
  return {
    button: <button type="button" disabled={read.isPending || asking} aria-busy={read.isPending} onClick={() => setAsking(true)}>Read the values</button>,
    form: asking && <LimitForm label="Read the values" first={limit} busy={read.isPending} onStart={read.mutate} onCancel={() => setAsking(false)} />,
    error: read.error,
  };
}
