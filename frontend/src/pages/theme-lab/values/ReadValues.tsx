import { useState } from "react";
import type { ThemeRef } from "../../theme-builder/address";
import { Failure, Field, Loading } from "../../theme-builder/parts";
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
      <Field label="Cost limit in USD"><input autoFocus type="number" min={0} step="any" inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <p className="muted">{typed === null ? "No limit." : `The run stops when the companies it has finished cost ${typed} USD.`}</p>
      <div className="tb-actions">
        <button type="submit" disabled={!ok || busy} aria-busy={busy}>{label}</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

/** The form of "Read the values". It waits for the profile, so that nobody starts without a limit because the profile was not there yet. */
export function StartForm({ profile, ...form }: { profile: ReturnType<typeof useThemeProfile>; busy: boolean; onStart: (limit: number | null) => void; onCancel: () => void }) {
  if (profile.isPending) return <Loading />;
  return (
    <>
      <Failure of={profile.error} />
      <LimitForm label="Read the values" first={profile.data?.settings.cost_limit_usd} {...form} />
    </>
  );
}

/** "Read the values" on the tabs Review, Values and Classification: the button, and in its place the form that asks for the limit first, as on the tab Run. */
export function useReadValues(theme: ThemeRef) {
  const profile = useThemeProfile(theme);
  const [asking, setAsking] = useState<boolean | null>(null); // false: the form was closed, so the focus goes back to the button
  const read = useThemeAction((costLimit: number | null) => startValues(theme, costLimit), () => setAsking(false));
  return {
    button: !asking && <button type="button" autoFocus={asking === false} onClick={() => setAsking(true)}>Read the values</button>,
    form: asking && <StartForm profile={profile} busy={read.isPending} onStart={read.mutate} onCancel={() => setAsking(false)} />,
    error: read.error,
  };
}
