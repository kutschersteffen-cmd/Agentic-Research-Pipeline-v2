import type { components } from "./api/schema.gen";

export type S = components["schemas"];
// FastAPI marks fields with defaults optional in the schema, but responses always carry every
// declared field (no route uses response_model_exclude_*), so this is what is actually served.
export type Served<T> = T extends (infer U)[] ? Served<U>[] : T extends object ? { [K in keyof T]-?: Served<Exclude<T[K], undefined>> } : T;

export type DocType = Served<S["DocType"]>;

export type JobStatus = Served<S["JobStatus"]>;

export type RunFailure = Served<S["RunFailure"]>;
/** One SIMULATED value (`GET /api/companies/{ref}/simulated-esg`); never real ESG data. */
export type SimulatedObservation = Served<S["DataPointObservation"]>;
export type DocumentPassages = Served<S["DocumentPassages"]>;
export type PreviewHits = Served<S["PreviewHits"]>;
export type CompanyRiskFactors = Served<S["CompanyRiskFactors"]>;
export type WaitingCounts = Served<S["WaitingCounts"]>;
/** One row of the Agent screen's inbox (`GET /api/agent/inbox`). */
export type InboxRow = Served<S["InboxRow"]>;
/** One ask in an Agent screen ask thread (`GET /api/agent/asks`, `POST /api/agent/asks`). */
export type AgentAsk = Served<S["AgentAsk"]>;
export type AgentTurn = Served<S["AgentTurn"]>;
export type EarlierRead = Served<S["EarlierRead"]>;
/** One chat in the Ask drawer's list (`GET /api/agent/turn-threads`). */
export type TurnThread = Served<S["TurnThread"]>;
export type AgentSkill = S["SkillOut"];
export type TurnContext = S["TurnContext"];
/** One ask thread in the Agent screen's list (`GET /api/agent/ask-threads`). */
export type AskThread = Served<S["AskThread"]>;
/** One exploration (`GET /api/agent/explorations`, `POST /api/agent/explorations`). */
export type Exploration = Served<S["Exploration"]>;
export type DocumentPassage = DocumentPassages["passages"][number];
export type ArgusFlow = Served<S["ArgusFlowView"]>;
export type ArgusDraft = Served<S["ArgusFlow"]>; // as GET /api/argus/flows lists it, without rows
export type ArgusProfile = Served<S["Profile"]>;
export type ArgusProfileSettings = ArgusProfile["settings"];
export type ArgusProfileTemplate = Served<S["ProfileTemplate"]>;
export type Project = Served<S["Project"]>; // an Argus project (spec argus-projects)
export type Addon = Served<S["Addon"]>;
export type ProjectSummary = Served<S["ProjectSummary"]>;
/** Where companies of a project come from: a portfolio or index, a theme of Theme Lab, or single companies. */
type StoredSource = Project["setup"]["sources"][number];
/** The API leaves out what only a theme of Theme Lab has: the schema it brought and when it was sent. */
export type ProjectSource = Omit<StoredSource, "schema_ref" | "sent_at"> & Partial<Pick<StoredSource, "schema_ref" | "sent_at">>;
export type ProjectSetupPatch = S["SetupPatch"];
export type Bond = Served<S["Bond"]>;
export type HeldBond = Served<S["HeldBond"]>;
export type SetupPreview = Served<S["SetupPreview"]>;
export type ResolvedCompanies = Served<S["ResolvedCompanies"]>;
export type RunPlan = Served<S["RunPlan"]>;
export type RunStart = S["RunStart"];
export type RunCompanyResult = Served<S["RunCompanyResult"]>;
export type SchemaComparison = Served<S["SchemaComparison"]>;
export type ProjectMatrix = Served<S["ProjectMatrix"]>;
export type ProjectTheme = Served<S["ThemeView"]>;
export type DatasetInfo = Served<S["DatasetInfo"]>;
export type CalibrationStatus = Served<S["CalibrationStatus"]>;
export type DecisionCounts = Served<S["DecisionCounts"]>;
export type ProjectResults = Served<S["ProjectResults"]>;
export type Calibration = Served<S["Calibration"]>;
export type CalibrationStarted = Served<S["CalibrationStarted"]>;
export type Proposal = Served<S["Proposal"]>;
export type Measured = Served<S["Measured"]>;
export type OpenError = Served<S["OpenError"]>;
/** The findings book of a project: its kinds of error, the strategies and the learned rules. */
export type FindingsBook = Served<S["FindingsBook"]>;
/** What was tried on a project, and whether each candidate was better than luck explains. */
export type Gain = Served<S["Gain"]>;
export type Try = Served<S["Try"]>;
export type FinalCheck = Served<S["FinalCheck"]>;
export type ProjectPatch = S["ProjectPatch"];
export type DryRunRequest = S["DryRunRequest"];
// `require_ready` is left out of the answer while it was never set.
export type ReviewRules = Omit<Served<S["ReviewRules"]>, "require_ready"> & { require_ready?: boolean };
export type ProjectReadiness = Served<S["ProjectReadiness"]>;
export type ArgusProfileOverrides = ArgusFlow["settings"]["overrides"]; // every key, null where nothing is overridden
export type FlowRow = Served<S["FlowRow"]>;
export type FlowFile = Served<S["FlowFile"]>;
export type FlowAssist = Served<S["AssistOut"]>;
export type ItemPassages = Served<S["ItemPassagesOut"]>;
export type RepeatRow = Served<S["RepeatRow"]>;
export type RunReviewSuggestions = Served<S["RunReviewSuggestions"]>;
export type ReviewSuggestion = RunReviewSuggestions["suggestions"][number];
/** One entry of `GET /api/ratings/by-company/{issuer_ref}`: the latest ratified version of a rating that covers the company. */
export type CompanyRating = { rating_id: string; name: string; version: number; letter: string; score: number; provisional: boolean };
export type Dossier = Served<S["DossierView"]>;
export type ResearchRound = Served<S["ResearchRound"]>;
export type PriorRun = Served<S["PriorRun"]>;

export type RfpLibraryEntry = Served<S["RfpLibraryEntryOut"]>;
export type RfpDocument = Served<S["RfpDocumentOut"]>;
export type RfpProjectSummary = Served<S["RfpProjectSummary"]>;
export type RfpProject = Served<S["RfpProjectOut"]>;
export type RfpQuestion = Served<S["RfpQuestionOut"]>;
export type RefineTurn = Served<S["RefineTurn"]>;
export type RefineTurnOut = Served<S["RefineTurnOut"]>;
export type RefineThread = Served<S["RefineThread"]>;
/** A Present thread in the Agent screen's list (`GET /api/agent/presentations`). */
export type PresentationRow = Served<S["PresentationRow"]>;
/** A Present thread's Sources view (`GET /api/agent/presentations/{id}`). */
export type PresentationSources = Served<S["PresentationSources"]>;
/** The body of `POST /api/agent/presentations`. */
export type PresentationIn = S["PresentationIn"];
export type RefineHistoryItem = Served<S["RefineHistoryItem"]>;
/** Research Desk (spec research-desk-wave1): chats, their scope, companies and turns under `/api/desk`. */
export type DeskChatSummary = Served<S["DeskChatListItem"]>;
export type DeskChat = Served<S["DeskChatOut"]>;
export type DeskChatCreated = Served<S["DeskChatCreated"]>;
export type DeskScopeItem = Served<S["DeskScopeItem"]>;
export type DeskQuestionScope = Served<S["DeskQuestionScope"]>;
export type DeskUpload = Served<S["DeskUploadOut"]>;
export type DeskTurnStarted = Served<S["DeskTurnStarted"]>;
export type DeskStage = Served<S["DeskStage"]>;
export interface DeskSource { n: number; kind: string; company_id?: string | null; company_name: string | null; doc_type?: string; filename?: string; run_id?: string; form?: string; filed?: string | null; period_end?: string; source_url?: string | null; text: string; scores?: { fulltext?: number; vector?: number }; used: boolean }
export interface DeskCitation { source: number; quote: string; grounded: boolean; page: number | null; source_kind?: string | null }
export interface DeskSentence { n: number; text: string; status: "found" | "calculated" | "to_check"; citations: DeskCitation[]; calculation: string | null }
interface DeskCalculation { id: string; display: string | null; unit: string; formula: string | null; error: string | null }
/** A company's row of an answer; `sentences` names its sentences by `n` and is missing while the turn runs. */
export interface DeskRow {
  company_id: string | null; company_name: string; upload_id: number | null;
  status: "reading" | "answered" | "not_found" | "no_report" | "unreadable" | "failed";
  error: string | null; answer: string | null; to_check: boolean; source: number | null; page: number | null; sentences?: number[];
}
/** `companies` is missing on answers from before the Desk answered per company. */
export interface DeskAnswer { sentences: DeskSentence[]; calculations: DeskCalculation[]; check: { found: number; calculated: number; to_check: number }; companies?: DeskRow[] }
/** `GET /api/desk/turns/{id}`; the backend types `sources` and `answer` as plain dicts. */
export type DeskTurn = Omit<Served<S["DeskTurnOut"]>, "sources" | "answer"> & { sources: DeskSource[]; answer: DeskAnswer | null };
export type AskResponse = Served<S["AskResponse"]>;

// The run types the Review Queue endpoints exist for -- a subset of every
// run_type, since most run types have no review queue.
export type ReviewableRunKind = "theme" | "extraction" | "identity" | "transition_plan" | "transition_barrier_derivation" | "discovery";

export interface RunManifest {
  run_id: string;
  run_type: string;
  created_at: string;
  updated_at: string;
  status: JobStatus;
  params: Record<string, unknown>;
  company_count: number;
  completed_count: number;
  failed_count: number;
  review_count: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens?: number;
  cache_creation_tokens?: number;
  estimated_cost_usd: number;
  batch_saved_usd?: number;
  batch_wait?: { batch_id: string; request_count: number; submitted_at: string; status: string } | null;
  cancel_requested?: boolean;
  model?: string | null;
  error?: string | null;
}

export type StandardCodeMatch = Served<S["StandardCodeMatch"]>;

export type GicsMatch = Served<S["GicsMatch"]>;

export type Citation = Served<S["Citation"]>;

// GET /api/themes/runs/{run_id}/risk (theme-risk-mode): one assessment per company of a risk theme run.
export type RiskResults = Served<S["RiskResults"]>;

// --- Data-point extraction ---

export type FieldDataType = Served<S["FieldDataType"]>;

export type RuleScalar = boolean | string | number;
interface FieldRuleBase { rule_id: string; when?: RuleScalar | null }
/** The kinds with fixed inputs, which a model may suggest. */
export type SuggestedRule =
  | (FieldRuleBase & { kind: "requires"; field: string; equals?: RuleScalar | null })
  | (FieldRuleBase & { kind: "threshold"; conditions: { field: string; op: ">=" | "<=" | ">" | "<" | "="; value: number }[] })
  | (FieldRuleBase & { kind: "series"; field: string; years: number; trend?: "none" | "down" | "up" })
  | (FieldRuleBase & { kind: "label"; field: string; not_in: string[] })
  | (FieldRuleBase & {
      kind: "computed";
      formula:
        | "ratio_pct"
        | "sum"
        | "difference"
        | "quotient"
        | "roll_forward"
        | "annual_reduction_pct"
        | "actual_reduction_pct"
        | "path_gap_pct";
      inputs: string[];
      tolerance?: number;
      tolerance_pct?: number | null;
      factor?: number | null;
      skip_missing?: boolean;
    });
/** One node of a formula: a field, a value, a calculation, a comparison, a statement or a function (backend/arp/core/rule_formula). */
export interface FormulaTree {
  field?: string; value?: RuleScalar; calc?: string; args?: FormulaTree[];
  left?: FormulaTree; op?: string; right?: FormulaTree; all?: FormulaTree[]; any?: FormulaTree[]; not?: FormulaTree;
  call?: string; years?: number; pct?: number; abs?: number; question?: string; n?: number; words?: string[];
}
export type FormulaRule = {
  rule_id: string; when?: null; kind: "formula"; test: FormulaTree; only_if?: FormulaTree | null; sectors?: string[];
  if_missing?: "not_checked" | "review"; if_broken?: "review" | "note";
  examples?: { values: Record<string, RuleScalar | number[]>; expect: "kept" | "broken" | "not_checked" }[];
};
export type FieldRule = SuggestedRule | FormulaRule;

export type RuleSuggestions = Served<S["RuleSuggestions"]>;

/** One suggested rule on the Schema screen, with the helper fields it would add (UI only, not served). */
export interface RuleSuggestion { field_id: string; rule: SuggestedRule; helper_fields: FieldDefinition[] }

export interface FieldDefinition {
  field_id: string;
  name: string;
  description: string;
  data_type: FieldDataType;
  unit?: string | null;
  extraction_instructions: string;
  allowed_values?: string[] | null;
  required: boolean;
  source_doc_types: DocType[];
  seed_keywords: string[];
  /** The seed keywords that came from the theme graph (each is also in `seed_keywords`). */
  graph_keywords?: string[];
  /** A passage with one of these words is never read for the field; absent when there is none. */
  exclusion_keywords?: string[];
  search_queries?: string[];
  status?: "draft" | "released" | "retired";
  version?: number;
  effective_from?: string | null;
  rules?: FieldRule[];
  document_routing?: S["DocumentRouting"] | null;
  applicability_rules?: S["ApplicabilityRules"] | null;
  check_config?: S["CheckConfig"];
  /** The keys (`lib/fieldRules.ts`) of the field's rules that already apply while it is extracted. */
  during_extraction?: string[];
  /** Confidence from which a value that passes every check is accepted without review. */
  auto_accept_min?: number;
  derived_rule?: S["DerivedRule"] | null;
  /** XBRL concepts, tried in order before any model call. */
  xbrl_tags?: string[];
  high_risk?: boolean;
  computed_from?: S["ComputedFrom"] | null;
  source_field_id?: string | null;
  planned_field_id?: string | null;
  /** Where in a standard the field was drafted from (schema from a document); empty for every other field. */
  source_refs?: S["SourceRef"][];
  /** A field with one value per object: the type's id, and per key the answers that tell two values of one object apart. */
  object_type?: string | null;
  distinguish?: Record<string, string[]>;
  /** Whose value is asked for; a field with an `object_type` has none, its object decides. */
  whose?: "company" | "part" | "either" | null;
  /** Which part, in words, and the words that name it in a report. */
  part?: string | null;
  part_words?: string[];
  value_kind?: "actual" | "base_year" | "target" | "change" | "either" | null;
  measured_against?: string | null;
  does_not_count?: string | null;
  /** The unit differs from company to company; the value keeps the printed one. */
  unit_as_printed?: boolean;
  /** Fields with the same text belong together; ARP can read them in one go. */
  group?: string | null;
}

export type SchemaRef = S["SchemaRef"];

export interface DataPointSchema {
  schema_id: string;
  name: string;
  description: string;
  fields: FieldDefinition[];
  /** What the fields with an `object_type` describe. */
  object_types?: { type_id: string; name: string }[];
  created_at: string;
  version?: number;
  release_flag?: boolean;
  released_by?: string | null;
  released_at?: string | null;
}

/** A schema drafted from a document (`GET /api/extraction/schema-drafts/{id}`); `schema` is there from `done` on. */
export type SchemaDraft = Omit<Served<S["Draft"]>, "schema"> & { schema: DataPointSchema | null };
export type SchemaDraftRow = Served<S["DraftRow"]>;
export type SchemaDraftKind = "criteria" | "disclosures";

/** One row of `GET /api/extraction/schemas/overview`: a schema as the Definitions list and the Schema Workbench show it. */
export type SchemaOverviewRow = Served<S["SchemaOverviewRow"]>;

/** A company of the proposed trial sample (`GET .../trial-sample`). */
export interface TrialCompany {
  company_id: string;
  name: string;
  sector: string;
  doc_types: string[];
}

interface FieldCounts {
  sample: number;
  found: number;
  cited: number;
  rule_broken: number;
  uncertain: number;
}

/** How a schema's reference cases fared in a trial: `matched_baseline` is null without a baseline run. */
export interface ReferenceResult {
  cases: number;
  matched_version: number;
  matched_baseline: number | null;
  differences: { company_id: string; field_id: string; expected: unknown; version_value: unknown; baseline_value: unknown }[];
}

/** One extraction run of a schema (`GET /api/extraction/schemas/{id}/runs`). */
export interface SchemaRun {
  run_id: string;
  version: number;
  trial: boolean;
  status: string;
  created_at: string;
}

/** `GET .../check-report`: the latest trial of a schema version. `totals`, `fields` and `reference` come once its run is done. */
export interface CheckReport {
  trial_id: string;
  state: "running" | "failed" | "done";
  run_id: string;
  companies: string[];
  totals?: Omit<FieldCounts, "sample">;
  fields?: (FieldCounts & { field_id: string; name: string; warnings: string[] })[];
  reference?: ReferenceResult;
}

/** A deterministic auto-correction applied to a result row. */
export interface Correction {
  rule: "label_map" | "period_fill" | "unit_scale" | "planned_move";
  attribute: "value" | "period_end" | "unit" | "field_id";
  original: string | number | boolean | null;
  corrected: string | number | boolean | null;
  reason: string;
}

export interface ExtractedField {
  /** On a run page row only: how a reviewer decided on the value (approve, correct, reject); the value is then the reviewed one. */
  review_status?: string;
  field_id: string;
  field_name: string;
  value: string | number | boolean | null;
  raw_value_text?: string | null;
  citations: Citation[];
  confidence: number;
  grounded: boolean;
  verifier_notes?: string | null;
  extractor_confidence?: number | null;
  verifier_confidence?: number | null;
  alternatives?: { value: unknown; raw_value_text: string | null; source: string; citations: Citation[] }[];
  conflicting_sources: boolean;
  value_state?: "found" | "not_found" | "not_applicable" | "zero";
  /** Why a not-found row was not found; absent on runs from before A3. */
  not_found_reason?: "no_passage" | "all_excluded" | "some_excluded" | "passages_silent" | "held" | "extraction_failed" | null;
  unit?: string | null;
  canonical_value?: string | number | null;
  canonical_unit?: string | null;
  period_start?: string | null;
  period_end?: string | null;
  basis?: string | null;
  qualifiers?: string[] | null;
  scale_applied?: number | null;
  fx_rate?: number | null;
  fx_rate_ref?: string | null;
  review_reasons?: string[] | null;
  checks?: CheckResult[] | null;
  /** Absent on legacy rows. */
  route?: "auto_accept" | "review" | "hold" | null;
  route_reasons?: string[] | null;
  /** Absent on rows stored before auto-corrections. */
  corrections?: Correction[] | null;
  /** On a fact about an object only: its type's id and its name as printed. */
  object_type?: string | null;
  object_name?: string | null;
}

/** A run's fields that describe an object: the name of its type, and whether its facts are for a reporting year. */
export type ObjectFields = Record<string, { type: string; dated: boolean }>;

export interface CheckResult {
  check_id: string;
  layer: number;
  outcome: "pass" | "fail" | "not_applicable";
  severity: "info" | "warn" | "block";
  detail: string;
  threshold_ref?: string | null;
  /** Only for a formula rule with questions to the report. */
  answers?: S["RuleQuestionAnswer"][];
}

interface HeldDocument {
  doc_id: string;
  title: string;
  covered_entity: string;
  match_status: "confirmed" | "ambiguous" | "mismatch";
}

export interface ExtractionRecord {
  company_id: string;
  /** Absent on runs from before per-field keys. */
  issuer_key?: string | null;
  ticker?: string | null;
  name: string;
  schema_id: string;
  run_id: string;
  fields: ExtractedField[];
  /** field_id to name from the run's schema; absent when the run kept no schema. */
  field_names?: Record<string, string>;
  overall_confidence: number;
  needs_review: boolean;
  generated_at: string;
  held_documents?: HeldDocument[] | null;
}

/** One model call in a walkthrough: the answer exactly as the run recorded it. */
/** input_tokens/output_tokens/cost_usd: what the call used; absent in traces written before they were recorded. */
export interface WalkthroughCall { model: string; prompt_version: string; answer: unknown; input_tokens?: number; output_tokens?: number; cost_usd?: number }
interface WalkthroughPassage {
  rank: number;
  doc_id: string;
  doc_title: string | null;
  section: string | null;
  char_start: number;
  char_end: number;
  /** null when the document text is not available. */
  text: string | null;
  /** The PDF pages the passage spans; null when the document has no page breaks (absent in answers before pages). */
  page_start?: number | null;
  page_end?: number | null;
  /** The page-image address of the registered PDF, else null. */
  pdf?: { company_id: string; doc_type: string; filename: string; pages: number | null } | null;
  /** How retrieval scored it; only the scores that were computed. Absent in traces before they were recorded. */
  scores?: WalkthroughScores;
}

export interface WalkthroughScores { bm25?: number; vector_rank?: number; rrf?: number; rerank?: number }
export type RetrievalMethod = "bm25" | "hybrid" | "opensearch" | "opensearch_hybrid" | "unranked" | "none";
export interface WalkthroughGate { kept: number; of: number; failed: boolean; skipped: string | null }
export interface WalkthroughRetrieval { method?: RetrievalMethod; reranked?: boolean; candidates?: number; gate?: WalkthroughGate }

/** GET /api/walkthrough/runs/{run}/companies/{company}: how one stored row was found (no response model). */
export interface Walkthrough {
  run_id: string;
  run_type: string;
  company_id: string;
  company_name: string | null;
  item: string;
  item_name: string;
  recorded: boolean;
  trace_run_id: string;
  /** Data-point rows (every period) or the Financials/TNFD section's entries. */
  rows: Record<string, unknown>[];
  passages: WalkthroughPassage[];
  /** How the passages were ranked; null for traces written before it was recorded. */
  retrieval?: WalkthroughRetrieval | null;
  /** Seconds per graph node of a data-point field; {} when not recorded. */
  seconds?: Record<string, number>;
  /** The evidence gate's call and the passages it dropped (evidence-gate spec); absent when no gate ran. */
  gate?: WalkthroughCall | null;
  gate_dropped?: WalkthroughPassage[];
  /** The passages ranked right after the cut, ranks continuing after the passages. */
  near_misses?: WalkthroughPassage[];
  extractor: WalkthroughCall | null;
  /** blind: answer is the model's re-extracted draft and verdict the code's comparison. */
  verifier: (WalkthroughCall & { blind?: boolean; verdict?: unknown }) | null;
  adjudicator: WalkthroughCall | null;
  vision: WalkthroughCall | null;
  skipped: "tagged" | "no_evidence" | "derived" | "documents_held" | "not_applicable" | null;
  not_recorded_reason: "write_failed" | "expired" | "before_traces" | null;
}

// --- Company Financials: business segments + CapEx + R&D, extracted
// together in a single combined pass per company (they're almost always
// wanted together, so this avoids re-fetching/re-extracting per topic) ---

// --- Transition Plan Assessment (Colesanti Senni et al. 2024: "Using AI to
// assess corporate climate transition disclosures") ---

export type IndicatorCategory = Served<S["IndicatorCategory"]>;
export type Verdict = "YES" | "NO" | "NA";

// --- Review decisions (per-item audit trail; item_key granularity is
// caller-defined, e.g. "{company_id}:{activity_id}" or "{company_id}:{field_id}") ---

export interface ReviewDecision {
  item_key: string;
  decision: "approve" | "edit" | "correct" | "reject" | "escalate";
  reviewer?: string | null;
  role?: string | null;
  reason_code?: string | null;
  corrected_value?: { value?: unknown } | null;
  correction_citation?: Citation | null;
  snapshot_id?: string | null;
  step?: string | null;
  /** Set by the server on the review workbench: this decision is the signed-in person's. */
  mine?: boolean;
  edited_value?: { value?: unknown } | null;
  comment?: string | null;
  decided_at: string;
}

export type ReviewItemKind = "value" | "sector_code" | "identity" | "quarantined_document" | "restatement_candidate" | "security" | "barrier_cell" | "discovered_document" | "no_documents" | "conflict" | "other";
export type ItemState = "pending" | "first_done" | "second_done" | "disagreed" | "final";
/** The answer to a review decision; `decided_at` is what Undo names. */
export type ItemDecisionResult = Omit<Served<S["ItemDecisionOut"]>, "state"> & { state: ItemState };

export interface ReviewItem {
  item_key: string;
  kind: ReviewItemKind;
  run_id: string;
  run_type: ReviewableRunKind;
  payload: Record<string, unknown>;
  state: ItemState;
  escalated: boolean;
  high_risk: boolean;
  decision: ReviewDecision | null;
  /** Currency of a value that is an amount ("USD", "$" where the server does not know); null for any other item. */
  currency?: string | null;
}

export interface EvidenceSpan {
  doc_id: string;
  doc_type: string;
  title: string | null;
  company_id: string | null;
  source_filename: string | null;
  page: number | null;
  quote: string;
  char_start: number;
  char_end: number;
  page_start: number | null;
  page_text: string | null;
  /** Cited by the critical review against the value, not read as its source. */
  doubt?: boolean;
}

/** Where a span sits on a PDF page, as fractions of the page size (top-left origin). */
export type PageBox = Served<S["Box"]>;

export interface ItemSource {
  doc_id: string;
  doc_type: string;
  title: string | null;
  company_id: string | null;
  source_filename: string | null;
  page: number;
  pages: number;
  page_start: number;
  page_text: string;
}

export interface ItemContext {
  item: ReviewItem;
  field_definition: Record<string, unknown> | null;
  value: ExtractedField | null;
  evidence: EvidenceSpan[];
  documents: { doc_id: string; doc_type: string; title: string; pages?: number }[];
  failed_checks: { check_id: string; severity: string; plain: string; detail: string }[];
  route_reasons: string[];
  corrections?: Correction[];
  /** field_id to name for the item's schema, so a planned_move line can show names. */
  field_names?: Record<string, string>;
  conflict: { conflicting_sources: boolean; alternatives: { value: unknown; raw_value_text: string | null; source: string; citations: Citation[] }[] } | null;
  /** The verifier's or adjudicator's value, pre-filled when the reviewer opens Correct (E57). */
  suggested_correction?: { value: unknown; citations: Citation[] } | null;
  prior_period: { value: unknown; period_end: string } | null;
  published: { value: unknown; run_id: string; decided_by: string } | null;
  confidence: { final: number; extractor: number | null; verifier: number | null; grounded: boolean; match_methods: string[]; auto_accept_min: number | null } | null;
  state: ItemState;
  escalated: boolean;
  decisions: ReviewDecision[];
  blind: boolean;
  etag: string;
}

/** A final decision on the same field and issuer, from the same kind of document, in an earlier run. */
export interface SimilarDecision {
  run_id: string;
  item_key: string;
  period: string;
  value: unknown;
  decision: ReviewDecision;
}

export interface ItemDecisionBody {
  decision: "approve" | "correct" | "reject" | "escalate";
  reason_code: string;
  corrected_value: Record<string, unknown> | null;
  correction_citation: { doc_id: string; doc_type: string; quote: string } | null;
  comment: string | null;
  context_etag: string;
}

// --- Discovery ---

// --- Identity resolution ---

export type DiscoveryScheduleConfig = Served<S["DiscoveryScheduleConfig"]>;

export type TaxonomyResearcherScheduleConfig = Served<S["TaxonomyResearcherScheduleConfig"]>;

export type CalibrationScheduleConfig = Served<S["CalibrationScheduleConfig"]>;

export interface TaxonomyResearchFinding {
  taxonomy_id: string;
  taxonomy_name: string;
  proposed: boolean;
  new_version?: number | null;
  added_activity_names: string[];
  reason: string;
}

export interface DriftFlag {
  source_run_id: string;
  company_id: string;
  activity_id: string;
  company_name?: string | null;
  activity_name?: string | null;
  old_verdict: string;
  old_confidence: number;
  old_generated_at: string;
  newest_document_at: string;
  reason: string;
}

export type Taxonomy = Served<S["Taxonomy"]>;

export type ActivityDuplicateCandidate = Served<S["ActivityDuplicateCandidate"]>;

// --- Emerging Themes Scanner ("Tool 0") ---

export type MentionSourceType = Served<S["MentionSourceType"]>;

export interface MentionCitation {
  mention_id: string;
  source_type: MentionSourceType;
  url: string;
  quote: string;
  grounded: boolean;
}

export type ContextBrief = Served<S["ContextBrief"]>;
export type BriefEvidence = ContextBrief["evidence"][number];

type CandidateStatus = "candidate" | "under_review" | "promoted" | "rejected" | "disconfirmed";

interface CompanyActionEvidence {
  company_id: string;
  cik: string;
  capex_pct_change?: number | null;
  rnd_pct_change?: number | null;
  as_of: string;
}

export type CompanyRole =
  | "beneficiary"
  | "enabler"
  | "adopter"
  | "transition_candidate"
  | "bottleneck_owner"
  | "negatively_exposed"
  | "ambiguous";

export interface CompanyExposure {
  company_id: string;
  role: CompanyRole;
  role_rationale: string;
  risk: number;
  action_strength: number | null;
  strongest_action: "capex" | "hiring" | "orders" | "capacity" | "partnership" | "other" | null;
  strongest_claim: string | null;
  source_count: number;
  evidence_quality: number;
  as_of: string;
}

export interface EmergingThemeCandidate {
  theme_id: string;
  theme_name: string;
  description: string;
  first_detected_date: string;
  signal_velocity: number;
  breadth: number;
  persistence: number;
  novelty: number;
  corroborating_sources: MentionCitation[];
  candidate_sectors_companies: string[];
  rationale: string;
  economic_rationale: string;
  confidence_score: number;
  action_score: number;
  xbrl_corroboration: CompanyActionEvidence[];
  materiality: number;
  contradiction: number;
  contradiction_evidence: MentionCitation[];
  company_exposure: CompanyExposure[];
  context_brief?: ContextBrief | null;
  status: CandidateStatus;
  promoted_to_taxonomy_id?: string | null;
  promoted_to_taxonomy_version?: number | null;
  decision_reason?: string | null;
  cluster_id: string;
  run_id: string;
  created_at: string;
}

export type EmergingThemesScheduleConfig = Served<S["EmergingThemesScheduleConfig"]>;

// GET /api/emerging-themes/radar (spec theme-radar-screen)
export type RadarFlag = "accelerating" | "rising" | "new" | "steady" | "cooling";
export type RadarStatus = "none" | "candidate" | "under_review" | "promoted" | "rejected" | "disconfirmed";

export type RadarTheme = Served<S["RadarTheme"]>;

export type RadarCompany = Served<S["RadarCompany"]>;

export type RadarResponse = Served<S["RadarResponse"]>;

// --- Engagement (stewardship) ---

export type MilestoneStage =
  | "identified"
  | "contacted"
  | "dialogue_opened"
  | "response_received"
  | "commitment_made"
  | "commitment_verified";

type EscalationStage =
  | "private_engagement"
  | "written_escalation_to_board"
  | "escalation_to_chair"
  | "vote_against_management"
  | "file_or_cofile_resolution"
  | "public_statement";

type IssueStatus = "open" | "stalled" | "resolved" | "closed";
type IssueSeverity = "low" | "medium" | "high";
type TriggerSource = "controversy_screen" | "analyst_raised" | "sla_stall" | "monitoring_rule" | "manual";
type CorrespondenceType = "letter" | "call" | "meeting" | "email" | "other";
type CommitmentStatus = "open" | "verified" | "missed";

type Contact = Served<S["Contact"]>;

interface CorrespondenceEntry {
  entry_id: string;
  date: string;
  type: CorrespondenceType;
  summary: string;
  doc_ref?: string | null;
  logged_by?: string | null;
  activity_type?: string | null;
}

interface Commitment {
  commitment_id: string;
  text: string;
  made_at: string;
  target_date?: string | null;
  status: CommitmentStatus;
  validated_by?: string | null;
  validated_at?: string | null;
  evidence?: string | null;
  proof_statement?: string | null;
}

interface Objective {
  objective_id: string;
  description: string;
  objective_type: string;
  status: string;
  result?: string | null;
  receptiveness?: string | null;
  escalated?: boolean;
  follows_objective_id?: string | null;
  started_at?: string | null;
  target_date?: string | null;
  closed_at?: string | null;
  outcome?: string | null;
  influence_level?: string | null;
  influence_evidence?: string | null;
  evidence_url?: string | null;
  source?: string | null;
  proof_statement?: string | null;
}

interface MilestoneTransition {
  stage: MilestoneStage;
  changed_at: string;
  reason: string;
}

interface EscalationTransition {
  stage: EscalationStage;
  changed_at: string;
  decided_by: string;
  reason: string;
}

export interface EngagementIssue {
  issue_id: string;
  theme: string;
  opened_at: string;
  status: IssueStatus;
  severity: IssueSeverity;
  source: TriggerSource;
  source_detail: string;
  milestone_stage: MilestoneStage;
  milestone_history: MilestoneTransition[];
  escalation_stage: EscalationStage;
  escalation_history: EscalationTransition[];
  correspondence: CorrespondenceEntry[];
  commitments: Commitment[];
  tags: string[];
  objectives: Objective[];
  data_source?: string;
}

export interface EngagementRecord {
  company_id: string;
  name: string;
  sector?: string | null;
  contacts: Contact[];
  issues: EngagementIssue[];
  created_at: string;
  updated_at: string;
}

// --- Portfolio risk & exposure monitoring ---

type AggregationMetric = "market_value_sum" | "weighted_avg_datapoint" | "count";

export type PortfolioSummary = Served<S["Portfolio"]>;

export type AggregationRow = Served<S["AggregationRow"]>;

export type AggregationResult = Served<S["AggregationResult"]>;

interface AnalyticRequest {
  name?: string;
  portfolio_filter?: string[];
  security_filter?: Record<string, string>;
  group_by: string;
  metric: AggregationMetric;
  data_point_field_id?: string | null;
  as_of?: string | null;
  date_range?: [string, string] | null;
  save?: boolean;
}

export interface QAAnswer {
  question: string;
  resolvable: boolean;
  clarification_needed: string;
  spec?: (AnalyticRequest & { analytic_id: string; created_at: string }) | null;
  result?: AggregationResult | null;
  answer_text: string;
  /** Set instead of `result` when the request named a date range. */
  trend?: { as_of: string; result: AggregationResult }[] | null;
  snapshot_dates?: string[];
  scale?: "units" | "millions";
  unit?: string;
}

export type AlertStatus = Served<S["AlertStatus"]>;

export type AlertRule = Served<S["AlertRule"]>;

export type Alert = Served<S["Alert"]>;

export type OutputKind = "universe" | "run" | "publication" | "taxonomy";
export interface OutputItem {
  kind: OutputKind;
  id: string;
  name: string;
  version: number | null;
  as_of: string | null;
  /** saved · completed/failed/… (runs) · published · draft/ratified (taxonomies) */
  status: string;
  by: string | null;
  run_type?: string;
  count?: number;
  used_by: { kind: string; id: string; label: string; version?: number | null }[];
}
export type SmartSearchAnswer = Served<S["SearchAnswer"]>;
export interface FeedRow {
  feed: "security_master" | "holdings" | "index" | "esg" | "news";
  source_id: string;
  channel: "api" | "file" | null;
  as_of: string | null;
  last_load: { status: "ok" | "failed"; detail: string; at: string; month: string } | null;
  stale: boolean;
  detail: string;
}
export interface DataIssue {
  source: "feed" | "security_master" | "check";
  severity: "block" | "warn" | "info";
  title: string;
  detail: string;
  subject: string;
  ref: string;
  run_id?: string;
}
// --- Data library ---

export interface CompanyDocumentRow {
  doc_type: string;
  filename: string;
  size_bytes: number;
}

// Browsing cached parsed document text across all runs ---

// Deliberately not `extends CachedDocumentRow` -- the detail endpoint
// doesn't re-send the list-row metadata (id/parser_version/char_len/etc.),
// only the text plus the same company/doc_type/title/filename enrichment.
export interface CachedDocumentDetail {
  content_key: string;
  text_sha256: string;
  full_text: string;
  page_breaks: number[];
  company_id?: string | null;
  doc_type?: string | null;
  title?: string | null;
  filename?: string | null;
}

// ---- Presentation & Reporting Tool -----------------------------------------

export type AudienceLevel = Served<S["AudienceLevel"]>;
export type Tone = Served<S["Tone"]>;

export type AudienceProfile = Served<S["AudienceProfile"]>;

export type OutputFormat = Served<S["OutputFormat"]>;

export type LayoutInstructions = Served<S["LayoutInstructions"]>;

export type DatasetColumn = Served<S["DatasetColumn"]>;

export type QuantitativeDataset = Served<S["QuantitativeDataset"]>;

interface TemplateLayoutInfo {
  index: number;
  name: string;
  placeholder_types: string[];
}

export interface TemplateStyleProfile {
  template_id: string;
  source_filename: string;
  slide_width_emu: number;
  slide_height_emu: number;
  layouts: TemplateLayoutInfo[];
  theme_colors: Record<string, string>;
  major_font?: string | null;
  minor_font?: string | null;
  stored_path: string;
}

export type ChartType = Served<S["ChartType"]>;

export const CHART_TYPES: ChartType[] = [
  "bar", "column", "stacked_column", "line", "area", "pie", "doughnut", "scatter", "radar", "waterfall", "heatmap", "table",
];

export type ChartSpec = Served<S["ChartSpec"]>;

export type ContentItem = Served<S["ContentItem"]>;

export type SectionLayoutHint = Served<S["SectionLayoutHint"]>;

export type ReportSection = Served<S["ReportSection"]>;

export type ReportPlan = Served<S["ReportPlan"]>;

export interface ReportRequest {
  title: string;
  qualitative_notes: string;
  datasets: QuantitativeDataset[];
  audience: AudienceProfile;
  layout: LayoutInstructions;
  template_id?: string | null;
  goal?: string;
}

type ReportStatus = "pending" | "planning" | "plan_ready" | "storyline_ready" | "rendering" | "completed" | "failed";

export interface ReportManifest {
  report_id: string;
  created_at: string;
  updated_at: string;
  status: ReportStatus;
  title: string;
  output_format: OutputFormat;
  template_id?: string | null;
  output_filename?: string | null;
  error?: string | null;
  input_tokens: number;
  output_tokens: number;
  model?: string | null;
  output_files: string[];
  has_deck?: boolean;
  deck_edited_since_render?: boolean;
}

export type StorylineSlide = Served<S["StorylineSlide"]>;

export type Storyline = Served<S["Storyline"]>;

export interface Finding {
  slide: number;
  slot?: string | null;
  stage: "data" | "lint" | "fit" | "qa";
  rule: string;
  message: string;
}

// --- Transition Barrier Assessment (105-cell sector x region
// transition-feasibility matrix: 35 criteria x EU/US/China) ---
// Note H means transition is MORE feasible -- fewer barriers -- not that the
// barrier is high.

type BarrierRegion = "European Union" | "United States" | "China";
type BarrierPillar = "Technology" | "Regulation" | "Demand & Economics";
export type BarrierRating = "H" | "M" | "L";
type BarrierAccessPattern =
  | "periodic_pdf_report"
  | "government_agency_publication"
  | "legal_regulatory_text"
  | "industry_tracker_database"
  | "company_disclosure"
  | "structured_api_or_dashboard";

export type BarrierPrimarySource = Served<S["PrimarySource"]>;

export interface BarrierFact {
  id: string;
  label: string;
  definition: string;
  type: "number" | "boolean" | "enum" | "date" | null; // null: computed, cannot be entered
  unit: string | null;
  allowed_values: string[] | null;
}

interface BarrierParam {
  id: string;
  label: string;
  value: number | null;
  unit: string | null;
  rationale: string;
  source: { title: string; url: string | null; locator: string | null } | null;
  by_region: Record<string, { value: number; source: { title: string; url: string | null; locator: string | null } | null }>;
  status: "set" | "open";
  question: string;
}

export interface BarrierCriterion {
  code: string;
  sector: string;
  category: BarrierPillar;
  criterion: string;
  metric: string;
  unit: string;
  rating_rubric: Record<BarrierRating, string>;
  primary_sources: BarrierPrimarySource[];
  rationale: string;
  actions: string[];
  facts: BarrierFact[];
  params: BarrierParam[];
  rule_book_version: number | null;
}

export type BarrierScore = Served<S["BarrierScore"]>;

interface BarrierMatrixCell extends BarrierScore {
  stale: boolean;
  staleness_days: number;
}

interface BarrierRegistrySource {
  key: string;
  source_name: string;
  publisher: string;
  used_by_criteria: string[];
  access_pattern: BarrierAccessPattern;
  refresh_cadence: string;
  locator: string;
  url: string | null;
}

export interface BarrierMatrix {
  refresh_enabled: boolean;
  sectors: string[];
  regions: BarrierRegion[];
  pillars: BarrierPillar[];
  criteria: BarrierCriterion[];
  cells: Record<string, Record<string, BarrierMatrixCell>>;
  distribution: Record<string, Record<BarrierRating, number>>;
}

export interface BarrierCriterionDetail {
  criterion: BarrierCriterion;
  scores: BarrierScore[];
  sources: BarrierRegistrySource[];
}

export type BarrierValue = Served<S["BarrierValue"]>;

// which keys a history entry has depends on its kind, so they stay optional
export type BarrierCell = Omit<Served<S["BarrierCell"]>, "history"> & { history: S["BarrierHistoryEntry"][] };

export interface BarrierFactForm {
  fact: string;
  value: string;
  unit?: string;
  quote?: string;
  page?: string;
  locator?: string;
  source_key?: string;
  file?: File | null;
  title?: string;
  publisher?: string;
  as_of?: string;
  tier?: string;
}

export type BarrierStalenessReport = Served<S["StalenessReport"]>;

export type BarrierRefreshCoverage = Served<S["BarrierRefreshCoverage"]>;

// --- Decision Mechanism (scoring, ranking, tiering) ---

export interface StyleFlag {
  phrase: string;
  match: string;
  category: string;
  suggestion: string;
  start: number;
  end: number;
  line: number;
  context: string;
}

export type InteractionType = Served<S["InteractionType"]>;

export interface OutreachDraft {
  draft_id: string;
  company_id: string;
  company: string;
  issue_id: string;
  theme: string;
  type: string;
  text: string;
  proposed_interaction_type: InteractionType;
  proposed_because: string;
  interaction_type: InteractionType;
  style_flags: StyleFlag[];
  status: "draft" | "approved" | "sent";
  created_by: string;
  created_at: string;
  approved_by?: string;
  history: { at: string; by: string; action: string; note?: string }[];
}

export interface BlocklistEntry {
  phrase: string;
  category: string;
  suggestion?: string;
}

// Stage studios: versioned house policies (backend/arp/stewardship/policies.py)
export type StewardPolicyId = "monitoring_rules" | "coverage_rules" | "escalation_rules" | "phrase_blocklist" | "house_voting" | "priority_weights";

// The stewardship workbench (backend/arp/schemas/worklist.py)
export type WorkProgramme = Served<S["Programme"]>;
export type ProgrammeDetail = Served<S["ProgrammeDetail"]>;
export type PortfolioGroup = Served<S["PortfolioGroup"]>;
export type ProgrammeList = Served<S["ProgrammeList"]>;

interface PolicyVersionMeta {
  version: number;
  note: string;
  created_by: string;
  created_at: string | null;
}

interface PolicyActivation {
  version: number;
  approved_by: string;
  approved_at: string;
}

export interface StewardPolicyInfo {
  policy_id: StewardPolicyId;
  active_version: number;
  active: Record<string, unknown>;
  versions: PolicyVersionMeta[];
  activations: PolicyActivation[];
}

export type ExtractionProfile = "custom" | "transition_plan";

/** Per-run step settings from the node editor; a key left out keeps the app's setting. */
export type StepSettings = Served<S["StepSettings"]>;
type StepSettingKey = keyof StepSettings;

interface StepSettingInfo {
  label: string;
  type: "bool" | "number" | "model";
  help: string;
  min?: number;
  max?: number;
  step?: number;
}

interface PipelineNode {
  id: string;
  label: string;
  about: string;
  /** Runs once per item (field, indicator or company); false for the company-level steps. */
  per_item: boolean;
  settings: StepSettingKey[];
  /** A step before extraction that each run switches on or off. */
  optional?: boolean;
}

/** A profile's steps, read from the per-item graph the backend runs. */
export interface PipelineShape {
  profile: ExtractionProfile;
  nodes: PipelineNode[];
  edges: { source: string; target: string; conditional: boolean }[];
  setting_info: Record<StepSettingKey, StepSettingInfo>;
  defaults: Required<{ [K in StepSettingKey]: NonNullable<StepSettings[K]> }>;
  /** Run modes (cheap / normal / max): each fills these step settings. */
  modes: Record<string, StepSettings>;
}

export interface HolderStatus {
  holder_id: string;
  kind: "index" | "portfolio";
  name: string;
  /** null: a portfolio with no holder record (seeded or imported data), listed read-only. */
  source: "api" | "file" | null;
  as_of: string | null;
  last_pull_at: string | null;
  last_error: string | null;
  expected_as_of: string;
  stale: boolean;
  age_days: number | null;
}
export type RowError = Served<S["LoadError"]>;

// Universe workbench (wire format mirrors backend arp/api/routers/universe_workbench.py)
// One-company view (backend arp/db/company_view.py)
export type CompanyFactStatus = "auto_accepted" | "approved" | "edited" | "pending_review" | "held";

export type CompanySearchHit = Served<S["CompanySearchHit"]>;

export type CompanySummary = Served<S["CompanySummary"]>;

export type CompanyFactRow = Served<S["CompanyFactRow"]>;

// `company_id`: For the raw-file route, in the document registry's original case.
export type FactCitation = Served<S["CitationOut"]>;

export type FactVersion = Served<S["FactVersion"]>;

export type FactTrail = Served<S["FactTrail"]>;

export type TransitionShare = Served<S["ShareOut"]>;

export type CompanyTransition = Served<S["TransitionOut"]>;

export type TransitionKpi = Served<S["KpiOut"]>;

export type TransitionFlag = Served<S["FlagOut"]>;

export type TransitionAction = Served<S["ActionOut"]>;

export type TransitionComparison = Served<S["ComparisonOut"]>;

export type TransitionAssumption = Served<S["AssumptionOut"]>;
export type TransitionScenario = Served<S["ScenarioOut"]>;
