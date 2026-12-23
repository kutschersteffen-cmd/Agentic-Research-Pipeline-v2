import type { S } from "../../../types";

/** What the page Outlook & Tracker (spec outlook-tracker-control) says about a meeting. Nothing here reads or draws. */

export type Meeting = S["MeetingOut"];
export type State = Meeting["state"];
export const TRACKER = "#/stewardiq/tracker";
export const REMINDERS_PAGE = "#/stewardiq/settings/reminders";

export const STATES: Record<State, string> = {
  missing: "Missing in tracker", to_check: "To check", upcoming: "Upcoming", in_tracker: "In tracker", dismissed: "Not an engagement",
};
export const NONE: Record<State, string> = {
  missing: "Every engagement meeting has its entry.", to_check: "Every meeting is recognised.", upcoming: "No meeting is planned for the next 90 days.",
  in_tracker: "No meeting of the last 60 days has an entry.", dismissed: "Nothing was left out.",
};
export const ORDER = Object.keys(STATES) as State[];
/** What stands on the page before a count is picked; what is settled is only counted. */
export const OPEN: State[] = ["missing", "to_check", "upcoming"];

/** The oldest gap first, the next meeting first, the newest settled one first. */
export function meetingsOf(all: Meeting[], state: State): Meeting[] {
  const found = all.filter((m) => m.state === state);
  return state === "in_tracker" || state === "dismissed" ? found.reverse() : found;
}

const DAY_MS = 86_400_000;
export function whenText(day: string, today: Date = new Date()): string {
  const days = Math.round((Date.parse(day) - Date.parse(today.toISOString().slice(0, 10))) / DAY_MS);
  if (days === 0) return "today";
  const counted = Math.abs(days) === 1 ? "1 day" : `${Math.abs(days)} days`;
  return days > 0 ? `in ${counted}` : `${counted} ago`;
}

const time = (at: string) => new Date(at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
export const hours = (m: Meeting): string => `${time(m.start)} to ${time(m.end)}`;

const STEP = (step: number) => (step < 4 ? `Reminder ${step}` : "Line manager told");

/** The mails that went out and the next one. `on` is false while no reminders are sent. */
export function mailText(m: Meeting, on: boolean, date: (day: string) => string): string {
  const last = m.reminders.at(-1);
  const said = last && (last.state === "failed" ? `${STEP(last.step)} could not be sent` : last.state === "sending" ? `${STEP(last.step)}: not known if it was sent` : `${STEP(last.step)} on ${date(last.at)}`);
  const next = m.next_mail && !m.problem && on ? (m.next_mail.to ? `${m.next_mail.step < 4 ? `reminder ${m.next_mail.step}` : "to the line manager"} from ${date(m.next_mail.on)}` : "no address of the line manager") : null;
  if (said && next) return `${said}, then ${next}`;
  if (said) return said;
  return next ? `${next[0].toUpperCase()}${next.slice(1)}` : "";
}
