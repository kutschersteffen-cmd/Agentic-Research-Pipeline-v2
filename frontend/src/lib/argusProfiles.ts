import type { ArgusProfile, ArgusProfileOverrides, ArgusProfileSettings } from "../types.ts";

// Argus settings profiles (#/argus/settings and step 3): what a flow's profile and its overrides come to.

export const NO_OVERRIDES: ArgusProfileOverrides = {
  mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, run_review: null,
};

/** Where each setting sits on the Extraction settings page; step 3 lists the same rows flat. */
export const SECTIONS: { title: string; keys: (keyof ArgusProfileSettings)[] }[] = [
  { title: "READING", keys: ["ocr"] },
  { title: "FINDING AND EXTRACTING", keys: ["mode", "model", "passages_per_field", "batch_size"] },
  { title: "CHECKING", keys: ["send_below_score", "run_review"] },
  { title: "LIMITS", keys: ["cost_limit_usd"] },
];

/** The profile a flow uses: its own choice if that profile still exists, else the default. */
export function pickedProfile(profiles: ArgusProfile[], name: string | null | undefined): ArgusProfile | undefined {
  return profiles.find((p) => p.name === name) ?? profiles.find((p) => p.default) ?? profiles[0];
}

/** The profile's settings with this run's overrides on top; an override left unset changes nothing. */
export function effectiveSettings(profile: ArgusProfileSettings, overrides: ArgusProfileOverrides | undefined): ArgusProfileSettings {
  const set = Object.fromEntries(Object.entries(overrides ?? {}).filter(([, v]) => v !== null && v !== undefined));
  return { ...profile, ...set };
}

/** The overrides that remain once `patch` is applied to what the run uses now: a value equal to the profile's is no override. */
export function nextOverrides(profile: ArgusProfileSettings, overrides: ArgusProfileOverrides | undefined, patch: Partial<ArgusProfileSettings>): ArgusProfileOverrides {
  const merged = { ...effectiveSettings(profile, overrides), ...patch };
  const keys = Object.keys(profile) as (keyof ArgusProfileSettings)[];
  return { ...NO_OVERRIDES, ...Object.fromEntries(keys.filter((k) => merged[k] !== profile[k]).map((k) => [k, merged[k]])) };
}

export const sameOverrides = (a: ArgusProfileOverrides | undefined, b: ArgusProfileOverrides | undefined) =>
  JSON.stringify(Object.entries(a ?? {}).filter(([, v]) => v != null).sort()) === JSON.stringify(Object.entries(b ?? {}).filter(([, v]) => v != null).sort());

/** "Default · used by 4 runs": runs whose recorded profile starts with the name ("Quick (changed)" counts for Quick). */
export function usageLine(profile: ArgusProfile, runs: { params?: Record<string, unknown> }[]): string {
  const n = runs.filter((r) => typeof r.params?.settings_profile === "string" && r.params.settings_profile.startsWith(profile.name)).length;
  return `${profile.default ? "Default · " : ""}used by ${n} ${n === 1 ? "run" : "runs"}`;
}

/** A name for a copy: "Quick copy", then "Quick copy 2" when that is taken. */
export function copyName(name: string, taken: string[]): string {
  const base = `${name} copy`.slice(0, 60);
  if (!taken.includes(base)) return base;
  for (let i = 2; ; i++) {
    const next = `${name.slice(0, 60 - ` copy ${i}`.length)} copy ${i}`;
    if (!taken.includes(next)) return next;
  }
}
