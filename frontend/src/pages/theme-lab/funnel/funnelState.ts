import type { RunView } from "../../theme-builder/themeApi";

type Row = RunView["rows"][number];

/** The five stages of a run, as the numbers of the page. Each number counts the companies that got through its stage. */
export type FunnelNumbers = {
  /** the companies of the list: the funnel starts with all of them */
  universe: number;
  /** 1 Companies: the companies of this run */
  companies: number;
  /** 2 Reports: have a usable report, or are not known yet (`waiting`) */
  withReport: number;
  /** 3 Search: go to the model, as far as known */
  toModel: number;
  /** 4 The model reads: reports read so far */
  read: number;
  /** 5 You decide: the companies of the ones read that fit or need a person */
  fit: number;
  /** the companies of stage 5 that wait for a decision */
  needYou: number;
  /** nothing is known about them yet: their dots wait in stage 3 and no number counts them. 0 after the end, but not after a stop */
  waiting?: number;
  searching: boolean;
};

/** A company that has only stored data, no report: it counts as "no report" and as one that needs you. */
const noReport = (r: Row) => r.status === "no_report" || r.not_read === "known_only";
const screenedOut = (r: Row) => !noReport(r) && r.not_read != null;
export const wasRead = (r: Row) => r.not_read == null && (r.status === "done" || r.status === "unclear" || r.status === "belongs" || r.status === "left_out");
/** Fits or may fit the theme, or a person has to decide. `done` with the rating "None" does not fit. */
export const fitsOrWaits = (r: Row) => r.status === "unclear" || ((r.status === "done" || r.status === "belongs") && r.rating != null && r.rating !== "None");

/** The numbers of a run from its rows. ARP searches and reads company by company, so while the run goes most of them are not known yet: they wait. */
export function runNumbers(run: Pick<RunView, "rows" | "state" | "phase">, universe?: number): FunnelNumbers {
  const going = run.state === "running" || run.state === "stopping";
  const rows = run.rows;
  const read = rows.filter(wasRead);
  const waiting = rows.filter((r) => r.status === "waiting" || r.status === "stopped").length;
  const withReport = rows.filter((r) => !noReport(r)).length;
  const toModel = withReport - waiting - rows.filter(screenedOut).length;
  return {
    universe: Math.max(universe ?? 0, rows.length),
    companies: rows.length,
    withReport,
    toModel,
    read: read.length,
    fit: read.filter(fitsOrWaits).length,
    needYou: rows.filter((r) => r.status === "unclear" || r.not_read === "known_only").length,
    waiting,
    searching: going && (run.phase === "meaning" || toModel === 0),
  };
}

/** How many dots a stage holds, and how many of them go on. A stage without dots shows neither name nor number. */
export type StageDots = { dots: number; goOn: number; shown: boolean };

/**
 * What the funnel shows. While the search goes, stages 1 to 3 have dots (the ones in stage 3 wait) and stages 4 and 5 none.
 * After it, the companies that go to the model are in stage 4, and the ones read so far have moved on to stage 5.
 */
export function funnelState(n: Pick<FunnelNumbers, "universe" | "companies" | "withReport" | "toModel" | "read" | "fit" | "searching" | "waiting" | "needYou">): StageDots[] {
  const stages: [number, number][] = [
    [n.universe, n.companies],
    [n.companies, n.withReport],
    [n.withReport, n.searching ? n.withReport : n.toModel + (n.waiting ?? 0)],
    n.searching ? [0, 0] : [n.toModel, n.read],
    n.searching ? [0, 0] : [n.read, n.fit],
  ];
  return stages.map(([dots, goOn], i) => ({ dots, goOn, shown: dots > 0 || (i === 4 && !n.searching && n.needYou > 0) }));
}

/** At most this many dots in the funnel: with more companies a dot stands for several. */
const MAX_DOTS = 2000;
export const perDot = (companies: number): number => Math.max(1, Math.ceil(companies / MAX_DOTS));

/** Every company of a run is in exactly one of these. */
export type Bucket = "noReport" | "notFound" | "waiting" | "read" | "failed" | "stopped";
export type Buckets = Record<Bucket, number>;

export function bucketOf(r: Row): Bucket {
  if (noReport(r)) return "noReport";
  if (r.status === "failed") return "failed";
  if (r.status === "stopped") return "stopped";
  if (r.status === "waiting") return "waiting";
  return screenedOut(r) ? "notFound" : "read";
}

export function runBuckets(rows: Row[]): Buckets {
  const b: Buckets = { noReport: 0, notFound: 0, waiting: 0, read: 0, failed: 0, stopped: 0 };
  for (const r of rows) b[bucketOf(r)]++;
  return b;
}
