import type { Company, Emitter, Engagement, Figures } from "../src/features/stewardiq/desk/figures/content";

export const engagement = (id: string, over: Partial<Engagement> = {}): Engagement => ({
  engagement_id: id, company_uuid: `c-${id}`, company: `Company ${id}`, sector: "Materials", region: "Europe ex UK", theme_id: "transition", purpose: "change",
  answered_on: "2025-02-10", step: "Acknowledged", escalation: [], result: "still_open", joint: null, ...over,
});
const listed = (id: string, over: Partial<Company> = {}): Company => ({
  company_uuid: `c-${id}`, name: `Company ${id}`, sector: "Materials", region: "Europe ex UK", themes: ["transition"], state: "engaged", engaged_on: "2025-02-10", ...over,
});
const emitter = (id: string, share: number, since: string | null, sector = "Materials"): Emitter => ({
  company_uuid: `c-${id}`, name: `Company ${id}`, sector, region: "Europe ex UK", held_eur: 1_000_000, financed_t: share * 10, share_pct: share, since,
});

/** Three engagements with companies a, b and c; a and b cover 40 % of the financed emissions. */
export const figuresOf = (year: number, over: Partial<Figures> = {}): Figures => ({
  year, version: 1, target: [5, 20, 45, 50], targets: { version: 0, total: null, themes: {} }, simulated: false, open: 0,
  list: [listed("a"), listed("b", { themes: ["transition", "ai"], sector: "Energy" }), listed("d", { state: "none", engaged_on: null })],
  engagements: [
    engagement("a", { answered_on: `${year}-02-10` }), engagement("b", { answered_on: `${year}-05-02`, sector: "Energy", step: "Delivered", result: "reached" }),
    engagement("c", { answered_on: `${year}-05-09`, theme_id: "ai", purpose: "information", step: null, result: "information" }),
  ],
  contacts: { call: 2, meeting: 1, letter: 4, email: 0, shareholder_meeting: 0, other: 3 },
  emissions: {
    as_of: `${year}-12-31`, coverage_pct: 80, total_t: 1000, without_value: 1,
    points: Array.from({ length: 12 }, (_, m) => ({ date: new Date(Date.UTC(year, m + 1, 0)).toISOString().slice(0, 10), covered_pct: m < 1 ? 0 : m < 4 ? 30 : 40, target_pct: 5 })),
    companies: [emitter("z", 60, null, "Energy"), emitter("a", 30, `${year}-02-10`), emitter("b", 10, `${year}-05-02`, "Energy")],
  },
  ...over,
});
