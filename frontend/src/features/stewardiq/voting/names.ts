import type { S } from "../../../types";
import { FILED, OWN, companyKey, type Dimension, type Votes } from "./cube";

/** The words the screen uses for what the data calls by a code. */

export const DIMENSIONS: Record<Dimension, string> = {
  year: "Year", month: "Month", category: "Proposal category", region: "Region", sector: "Sector", country: "Country", vote: "Vote cast",
  proponent: "Who proposed it", meeting_type: "Meeting type", company: "Company", fund: "Fund", legal_entity: "Legal entity",
  pillar: "E, S or G", topic: "New topics", area: "Subject", guideline: "Policy guideline", source: "Source",
};
/** The name of a dimension inside a sentence. */
export const inText = (d: Dimension) => (d === "pillar" ? DIMENSIONS.pillar : DIMENSIONS[d].toLowerCase());

const CATEGORIES: Record<string, string> = {
  "DIRECTOR ELECTIONS": "Director elections", "CORPORATE GOVERNANCE": "Corporate governance", "SECTION 14A SAY-ON-PAY VOTES": "Say on pay",
  "CAPITAL STRUCTURE": "Capital structure", "EXTRAORDINARY TRANSACTIONS": "Extraordinary transactions", "AUDIT-RELATED": "Audit",
  "SHAREHOLDER RIGHTS AND DEFENSES": "Shareholder rights", "ENVIRONMENT OR CLIMATE": "Environment and climate",
  "OTHER SOCIAL ISSUES": "Other social issues", "COMPENSATION": "Compensation", "HUMAN RIGHTS OR HUMAN CAPITAL/WORKFORCE": "Human rights and workforce",
  "DIVERSITY, EQUITY, AND INCLUSION": "Diversity and inclusion", "INVESTMENT COMPANY MATTERS": "Investment company matters",
};
export const VOTES: Record<string, string> = { for: "For", against: "Against", abstain: "Abstain", withhold: "Withhold", do_not_vote: "Did not vote", one_year: "One year" };
const PILLARS: Record<string, string> = { E: "Environment", S: "Social", G: "Governance" };
const PROPONENTS: Record<string, string> = { issuer: "Management proposals", shareholder: "Shareholder proposals" };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const INDEX_FUND = "MSCI World index fund";

const sentence = (code: string) => code.charAt(0).toUpperCase() + code.slice(1).toLowerCase().replaceAll("_", " ");
const regions = new Intl.DisplayNames(["en"], { type: "region" });
/** Where the browser has another name than the files of the server. */
const COUNTRIES: Record<string, string> = { HK: "Hong Kong", TR: "Turkey", CZ: "Czech Republic", CW: "Curacao" };
const countryName = (code: string) => COUNTRIES[code] ?? (/^[A-Z]{2}$/.test(code) ? (regions.of(code) ?? code) : code);

export type Guidelines = S["Guideline"][];
export type NameOf = (dimension: Dimension, key: string) => string;

/** Names every group of a chart; the names of funds, companies and guidelines come from the data. */
export function namesOf(votes: Votes, guidelines: Guidelines): NameOf {
  const funds = new Map(votes.funds.map((f) => [f.fund_id, f.name]));
  const companies = new Map(votes.companies.map((c) => [companyKey(c), c.name]));
  const rules = new Map(guidelines.map((g) => [g.id, g.name]));
  return (dimension, key) => {
    switch (dimension) {
      case "category": return CATEGORIES[key] ?? sentence(key);
      case "vote": return VOTES[key] ?? sentence(key);
      case "pillar": return PILLARS[key] ?? key;
      case "proponent": return PROPONENTS[key] ?? key;
      case "month": return MONTHS[Number(key) - 1] ?? key;
      case "country": return countryName(key);
      case "company": return companies.get(key) ?? key;
      case "fund": return key === FILED ? INDEX_FUND : (funds.get(key) ?? key);
      case "legal_entity": return key === FILED ? INDEX_FUND : key;
      case "source": return key === FILED ? INDEX_FUND : key === OWN ? "Own votes" : key;
      case "area": case "guideline": return rules.get(key) ?? key;
      default: return key;
    }
  };
}

export const count = (n: number) => Math.round(n).toLocaleString("en-US");
/** With its sign, for a distance in percentage points. */
export const points = (n: number) => `${n < 0 ? "−" : "+"}${Math.abs(n).toFixed(1)}`;
export const percent = (n: number) => `${n.toFixed(1)}%`;
export const shareText = (n: number | null) => (n === null ? "–" : percent(n));
export const itemsText = (n: number) => `${count(n)} ${n === 1 ? "item" : "items"}`;
export function dateText(iso: string): string {
  const [year, month, day] = iso.split("-").map(Number);
  return `${day} ${MONTHS[month - 1]} ${year}`;
}

type Line = S["VoteLine"];
export const dayText = (line: Line) => (line.meeting_date ? dateText(line.meeting_date) : "–");
export const categoriesText = (line: Line, names: NameOf) => line.categories.map((c) => names("category", c)).join(", ");
/** `Against management`, or what we voted where that word alone does not say it. */
export const voteText = (line: Pick<Line, "vote" | "against_management">, names: NameOf) => {
  const vote = line.vote ? names("vote", line.vote) : "No vote";
  return !line.against_management ? vote : line.vote === "against" ? "Against management" : `${vote}, against management`;
};
