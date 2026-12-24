// The fixed words of the VOICE page (spec voice-influence, decisions 10 to 14 and 17) and what the page works out of the goals. Pure, so testable.
import type { S } from "../../../types";
import type { Goal } from "./api";

export type State = Goal["criteria"]["request"];
export type Criterion = keyof Goal["criteria"];
export type RoleGroup = "bilateral" | "active" | "passive";
type Level = NonNullable<Goal["level"]>;

export const STATE_WORDS: Record<State, string> = { yes: "Yes", no: "No", no_data: "No data" };
export const ROLE_GROUPS: Record<RoleGroup, string> = { bilateral: "Bilateral or lead", active: "Active support", passive: "Passive support" };
export const ROLE_WORDS: Record<Goal["role"], string> = { bilateral: "Bilateral", lead: "Lead", active: "Active support", passive: "Passive support" };
export const GOAL_TYPES = ["Transparency", "Operational", "Strategic"] as const;
export const GRID_LEVELS = [5, 4, 3, 2, 1] as const;

/** The six criteria, highest first, with the level each one gives. */
export const CRITERIA: { id: Criterion; short: string; name: string; level: Level; words: string; when: string }[] = [
  { id: "recognised", short: "Recognised", name: "Recognition", level: "5", words: "5 Recognised", when: "A company document names us and the goal, dated on or after the first contact" },
  { id: "obstacle", short: "Obstacle", name: "Removal of an obstacle", level: "4B", words: "4B Very likely, loop", when: "The obstacle, 2 contacts about it and its removal are each on record, with documents" },
  { id: "clues", short: "Clues", name: "Cluster of clues", level: "4A", words: "4A Very likely, clues", when: "3 of 5 clues, one of them from the company, and our added value on record" },
  { id: "outcome", short: "Outcome", name: "Outcome", level: "3", words: "3 Probable", when: "1 sub-target proven by a dated document, 30 days or more after the first and 24 months or less after the last contact" },
  { id: "follow_up", short: "Follow-up", name: "Follow-up activities", level: "2", words: "2 Not demonstrable", when: "1 more counted contact, at least 1 day after the first" },
  { id: "request", short: "Request", name: "Initiation activity", level: "1", words: "1 No influence", when: "Goal and reason on record, 1 counted contact, an answer asked for" },
];

const gridLevel = (level: Goal["level"]): number | null => (level ? Number(level[0]) : null);

/** The class of the FIR grid (page 32) for a whole level; level 1 has none. */
export function classOf(level: number, type: (typeof GOAL_TYPES)[number], role: RoleGroup): string {
  if (level === 1) return "N/A";
  if (level === 2 || role === "passive") return "Signal";
  if (level === 3) return type === "Transparency" ? "Signal" : "Contributory";
  return type === "Transparency" || role === "active" ? "Contributory" : "Transformation";
}

export const inGroup = (goal: Goal, role: RoleGroup): boolean => (goal.role === "lead" ? "bilateral" : goal.role) === role;

/** One field of the grid. */
export type Cell = { level: number; type: (typeof GOAL_TYPES)[number] };
export const inCell = (goal: Goal, cell: Cell, role: RoleGroup): boolean => gridLevel(goal.level) === cell.level && goal.goal_type === cell.type && inGroup(goal, role);

/** The rule gives a minimum, so every level below the highest reads `At least`. */
export const levelText = (goal: Goal): string => (!goal.level_name ? "No level yet" : goal.level === "5" ? goal.level_name : `At least ${goal.level_name}`);
export const classText = (goal: Goal): string => goal.voice_class ?? "No class yet";

export const CONTACT_LEVELS = [
  "Board / Chair", "Lead Independent Director", "C-Suite / Executive", "Operational Management", "Sustainability / ESG Team", "Investor Relations", "Other",
] as const satisfies NonNullable<S["ContactIn"]["level"]>[];
export const STARTED_BY = { us: "Us", company: "The company" } as const;
export const CONTACT_TYPES = ["1-on-1 Meeting", "Group / Coalition Meeting", "Board Call", "AGM Question"] as const satisfies NonNullable<S["GoalLinkIn"]["type"]>[];
