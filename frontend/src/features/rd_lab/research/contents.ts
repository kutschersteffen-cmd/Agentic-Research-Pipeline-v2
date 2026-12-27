import type { components } from "../../../api/schema.gen";

type Schemas = components["schemas"];
export type FolderLine = Schemas["FolderLine"];
export type FolderView = Schemas["FolderView"];
export type StepView = Schemas["StepView"];
export type Step = StepView["step"];
/** What a folder can show: one of its seven steps, or the watch that goes on after them. */
export type Shown = Step | "watch";
export type WatchView = Schemas["WatchView"];
export type WatchItem = Schemas["WatchItem"];
export type WatchColumn = Schemas["WatchColumn"];
export type WatchReading = Schemas["WatchCell"]["reading"];
export type WatchChoice = Schemas["WatchDecisionIn"]["choice"];
export type GivenFigures = Schemas["GivenFigures"];
export type Figures = Schemas["CompanyFigures"];
export type Effect = Schemas["CashFlowEffect"];
type Valuation = Schemas["ValueCompanyRequest"];
export type Valued = Schemas["ValueCompanyResponse"];

// What each step holds: the shapes of backend `arp/domains/rd_lab/research_folder/contents.py`. The API sends a step's content as a plain object.
export type Question = { question: string; companies: string[]; figures: GivenFigures[]; plan: string; searches: string[]; counter_searches: string[]; filing_words?: string[] };
export type Source = { id: string; title: string; authors: string; year: number | null; url: string; text: string; abstract_only: boolean; why: string };
export type Finding = {
  id: string; source_id: string; cause: string; effect: string; direction: "up" | "down" | "none" | "mixed"; size: number | null; unit: string;
  method: string; period: string; region: string; quote: string;
};
export type CompanyCase = { company: string; valuation: Valuation; notes: string[]; filing?: { title: string; url: string; text: string; quotes: string[] } | null };
export type Contents = {
  question: Question;
  sources: { sources: Source[] };
  findings: { findings: Finding[]; left_out: string[] };
  assumptions: { cases: CompanyCase[] };
  calculation: { results: { company: string; answer: Valued }[] };
  check: {
    checked_with: string; companies: { company: string; enterprise_value: number; value_change: number }[];
    objections: string[]; remarks: string[]; counter_evidence: { claim: string; url: string }[];
  };
  report: { text: string; limits: string[] };
};

export const stepOf = (folder: FolderView, step: Step): StepView => folder.steps.find((s) => s.step === step)!;
/** What `step` holds; null while nobody has written it. */
export const contentOf = <S extends Step>(folder: FolderView, step: S): Contents[S] | null => (stepOf(folder, step).record?.content as Contents[S] | undefined) ?? null;
export const versionOf = (folder: FolderView, step: Step): number => stepOf(folder, step).record?.version ?? 0;
