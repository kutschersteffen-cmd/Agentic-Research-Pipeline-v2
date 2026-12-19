import type { ArgusProfile, ArgusProfileOverrides, ArgusProfileSettings, ArgusProfileTest, StepSettings } from "../types.ts";

// Argus settings profiles (#/argus/settings and step 3): what a flow's profile and its overrides come to.

export const NO_OVERRIDES: ArgusProfileOverrides = {
  mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, run_review: null,
  parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null,
};

/** Where each setting sits on the Extraction settings page; step 3 lists the same rows flat. */
export const SECTIONS: { title: string; keys: (keyof ArgusProfileSettings)[] }[] = [
  { title: "READING", keys: ["parser", "ocr"] },
  { title: "FINDING AND EXTRACTING", keys: ["mode", "model", "search", "reranker", "rerank_candidates", "passages_per_field", "batch_size"] },
  { title: "CHECKING", keys: ["verifier_model", "adjudicator_model", "send_below_score", "run_review"] },
  { title: "LIMITS", keys: ["cost_limit_usd"] },
];

/** The choices of the three keys that pick one of a few: value and label. A key left `null` is "App setting". */
export const PARSERS = [["docling", "Docling"], ["hybrid", "Hybrid (fast pages + Docling tables)"], ["text", "Text only (fastest, no tables)"]] as const;
export const SEARCHES = [["words", "Words"], ["words_and_meaning", "Words and meaning"]] as const;
export const RERANKERS = [["off", "Off"], ["cross-encoder", "Cross-encoder"], ["minilm-en", "MiniLM (English)"], ["colbert", "ColBERT"]] as const;

export const MODES = [["cheap", "Cheap"], ["normal", "Normal"], ["max", "Max"]] as const;
export const OCR = [["auto", "Only when a page has no text"], ["always", "Always"], ["off", "Never"]] as const;

type Key = keyof ArgusProfileSettings;
/** The label of every setting, read by the settings rows and by the panel of the Profile step, so the two cannot differ. */
export const SETTING_LABELS: Record<Key, string> = {
  parser: "PDF reader", ocr: "Read scanned pages (OCR)", mode: "Quality", model: "Extractor model", search: "Search", reranker: "Reranker",
  rerank_candidates: "Passages the reranker sees", passages_per_field: "Evidence passages", batch_size: "Fields per call",
  verifier_model: "Verifier model", adjudicator_model: "Adjudicator model", send_below_score: "Send to review below score",
  run_review: "Review the run when it ends", cost_limit_usd: "Stop a run at (USD)",
};

/** A setting's value as the settings row shows it: the option's label, "Yes"/"No", or "App setting" where it is left to the app. */
export function settingText(key: Key, value: ArgusProfileSettings): string {
  const v = value[key];
  const list = { parser: PARSERS, search: SEARCHES, reranker: RERANKERS, mode: MODES, ocr: OCR }[key as "parser"] as readonly (readonly [string, string])[] | undefined;
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (v == null || v === "") return key.endsWith("_model") || key === "model" ? "As the quality sets it" : "App setting";
  return list?.find(([o]) => o === v)?.[1] ?? String(v);
}

/** A quality change takes the quality's own evidence count, fields per call and review threshold, as choosing it always did. */
export function modePatch(mode: ArgusProfileSettings["mode"], modes: Record<string, StepSettings> | null): Partial<ArgusProfileSettings> {
  const m = modes?.[mode];
  return {
    mode,
    ...(m?.evidence_max_chunks != null && { passages_per_field: m.evidence_max_chunks }),
    ...(m?.extraction_group_size != null && { batch_size: m.extraction_group_size }),
    ...(m?.confidence_review_threshold != null && { send_below_score: m.confidence_review_threshold }),
  };
}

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

/** "Default · used by 4 runs": runs whose recorded profile is the name or "<name> (changed)". */
export function usageLine(profile: ArgusProfile, runs: { params?: Record<string, unknown> }[]): string {
  const n = runs.filter((r) => r.params?.settings_profile === profile.name || r.params?.settings_profile === `${profile.name} (changed)`).length;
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

const percent = (r: number | null) => (r === null ? "n/a" : `${(r * 100).toFixed(1)}%`);

/** One line of a profile's test: what it measured, or where it stands. The profile's own line starts `Last test:` once it has
 * a result; the default profile's line starts with that profile's name (`owner`). */
export function testLine(test: ArgusProfileTest | null, owner?: string): string {
  const body = testBody(test);
  if (owner) return `${owner}: ${body}`;
  return test?.status === "done" && test.report ? `Last test: ${body}` : body;
}

function testBody(test: ArgusProfileTest | null): string {
  if (!test) return "Not tested yet.";
  if (test.status === "running") return "Testing…";
  if (test.status === "failed" || !test.report) return `Test failed: ${test.error ?? "no report"}`;
  const r = test.report;
  const speed = r.seconds_per_page === null ? "cached" : r.seconds_per_page.toFixed(2);
  const when = test.finished_at ? ` (${new Date(test.finished_at).toLocaleString()})` : "";
  return `${speed} s/page, ${r.lost_spans} spans lost, recall@${r.k} ${percent(r.recall_at_k)}${when}`;
}
