import type { ArgusProfile, ArgusProfileOverrides, ArgusProfileSettings, StepSettings } from "../types.ts";

// Argus settings templates (Settings on the Extraction Profile step; `profiles` in the API): what a flow's profile and its overrides come to.

export const NO_OVERRIDES: ArgusProfileOverrides = {
  mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null,
  parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null, reading: null, pages_per_field: null,
  read_together: null, fields_per_call: null, ask_again: null, second_model: null, critical_review: null, quote_match: null, tagged_first: null, vision_model: null,
};

/** The choices of the keys that pick one of a few: value and label. A key left `null` is "App setting". */
export const MODES = [["cheap", "Cheap"], ["normal", "Normal"], ["max", "Max"]] as const;
export const OCR = [["auto", "Only when a page has no text"], ["always", "Always"], ["off", "Never"]] as const;
export const PARSERS = [["docling", "Docling"], ["hybrid", "Hybrid (fast pages + Docling tables)"], ["text", "Text only (fastest, no tables)"], ["docling_pictures", "Docling + tables in pictures (PaddleOCR-VL)"]] as const;
export const SEARCHES = [["words", "Words"], ["words_and_meaning", "Words and meaning"]] as const;
export const READINGS = [["passages", "Best passages"], ["pages", "Whole pages"], ["checked", "Checked numbers and sentences"]] as const;
/** Which fields share a call when the model reads what code checked. */
export const READ_TOGETHER = [["groups", "By schema group"], ["all", "As many as fit"], ["single", "One field per call"]] as const;
export const ON_OFF = [["on", "On"], ["off", "Off"]] as const;
export const OPEN_ONLY = ["open", "Only values still open"] as const;
export const RERANKERS = [["off", "Off"], ["cross-encoder", "Cross-encoder"], ["minilm-en", "MiniLM (English)"], ["colbert", "ColBERT"], ["learned", "Learned (number fields)"]] as const;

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
