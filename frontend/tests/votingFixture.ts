import type { Cube, Kind } from "../src/features/stewardiq/voting/cube";
import type { Line } from "../src/features/stewardiq/voting/api";
import type { Repeats } from "../src/features/stewardiq/voting/repeated";

/** A small vote cube for the tests of Voting Analytics. */

export const kind = (vote: string | null, more: Partial<Kind> = {}): Kind => ({
  against: vote === "against", area: "board", category: ["DIRECTOR ELECTIONS"], guidelines: ["board.independence"], pillar: "G", proponent: "issuer", reason: false, topic: null, vote, ...more,
} as Kind);

export const KINDS = {
  for: 0, against: 1, doNotVote: 2, auditAgainst: 3, shareholderAgainst: 4,
};
const kinds = [
  kind("for"), kind("against", { reason: true }), kind("do_not_vote"),
  kind("against", { area: "audit.auditor_tenure", category: ["AUDIT-RELATED"], guidelines: ["audit.tenure"] }),
  kind("against", { area: "gov.shareholder_proposals", category: ["SHAREHOLDER RIGHTS AND DEFENSES", "CORPORATE GOVERNANCE"], proponent: "shareholder", topic: "AI governance", guidelines: [] }),
];

export const cube = (more: Partial<Cube> = {}): Cube => ({
  stamp: "1", kinds,
  funds: [{ fund_id: "1:1", name: "World ETF", legal_entity: "Alpha" }, { fund_id: "1:2", name: "DAX ETF", legal_entity: "Beta" }],
  companies: [
    { isin: "DE0000000001", name: "Acme AG", names: ["Acme AG", "Acme"], sector: "Utilities" },
    { isin: null, name: "Borealis Inc", names: ["Borealis Inc"], sector: "Energy" },
  ],
  meetings: [
    ["vds", "2024-05-02", 0, "DE", "Europe (ex-UK)", "Annual", [0, 1], [KINDS.for, 2, KINDS.against, 1, KINDS.doNotVote, 1, KINDS.shareholderAgainst, 1]],
    ["vds", "2025-05-03", 0, "DE", "Europe (ex-UK)", "Annual", [0], [KINDS.for, 1, KINDS.against, 1, KINDS.auditAgainst, 1, KINDS.shareholderAgainst, 1]],
    ["vds", "2025-06-10", 1, "US", "North America", "Special", [1], [KINDS.for, 3]],
    ["npx_urth_demo", "2025-06-10", 1, "US", "North America", "Annual", [], [KINDS.for, 2, KINDS.against, 1]],
  ],
  ...more,
} as Cube);
export const filedOnly = (): Cube => cube({ meetings: cube().meetings.filter(([source]) => source !== "vds") });

export const repeats: Repeats = {
  again: 3, back: 1,
  items: [{ area: "board", category: ["DIRECTOR ELECTIONS"], company: "Acme AG", isin: "DE0000000001", item: "Elect Ann Lee", pillar: "G", meetings: [{ date: "2024-05-02", against: true }, { date: "2025-05-03", against: true }] }],
} as Repeats;

export const guidelines = [
  { id: "board", name: "Board composition", expects: "A majority of independent directors" }, { id: "audit.auditor_tenure", name: "Auditor tenure", expects: "Rotation" },
  { id: "board.independence", name: "Independence", expects: "A majority of independent directors" }, { id: "audit.tenure", name: "Audit firm tenure", expects: "Rotation" },
];

export const line = (more: Partial<Line> = {}): Line => ({
  item_id: "i1", meeting_date: "2025-05-03", company: "Acme AG", description: "Elect Ann Lee", categories: ["DIRECTOR ELECTIONS"], vote: "against", against_management: true,
  rationale: null, guidelines: [], ...more,
} as unknown as Line);
