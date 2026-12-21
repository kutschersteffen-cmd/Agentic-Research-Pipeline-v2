import type { DerivationMethod } from "../types";

/** How a taxonomy version was derived, as the Taxonomy Library lists it. */
export const METHOD_LABELS: Record<DerivationMethod, string> = {
  llm_draft: "LLM draft (freeform)",
  industry_anchored: "Industry-anchored (ISIC / input-output)",
  authority_source: "Authority source (IEA, EU taxonomy, standards bodies, ...)",
  etf_index_holdings: "ETF / index holdings (bottom-up)",
  news_transcript_mining: "News & earnings-call transcript mining",
  empirical: "Empirical (Extraction Engine readings)",
  emerging_signal_discovery: "Emerging Themes Scanner (Tool 0)",
  stock_inference: "Inferred from stocks",
  merged: "Merged from existing taxonomies",
  manual: "Manual / hand-authored",
};

/** The methods New theme offers for a new draft (authority sources have their own start, `#/taxonomy/authority`). */
export const CREATABLE_METHODS: DerivationMethod[] = ["llm_draft", "industry_anchored", "news_transcript_mining"];
