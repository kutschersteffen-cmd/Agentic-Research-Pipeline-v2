import type { ReactNode } from "react";
import { dayMonth } from "../../../../lib/issuer360";
import type { S } from "../../../../types";
import { plural } from "../figures/content.ts";
import { classCounts, VOICE_CRITERIA, VOICE_ROLES } from "./reports";

const FIR = "Reporting carried out in accordance with the FIR – engagement assessment method VOICE.";

/** A heading and a table; a long one scrolls inside its box. */
function Listing({ title, columns, rows, empty }: { title: string; columns: string[]; rows: ReactNode[][]; empty: string }) {
  return (
    <section>
      <h3>{title}</h3>
      {rows.length === 0 ? <p className="muted">{empty}</p> : (
        <div className="scroll-box dk-voice" tabIndex={0} role="region" aria-label={title}>
          <table className="co-table">
            <thead><tr>{columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
            <tbody>{rows.map((cells, n) => <tr key={n}>{cells.map((cell, i) => <td key={columns[i]}>{cell}</td>)}</tr>)}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** What a VOICE influence report says (spec voice-influence, decision 19), in the order of its files. */
export function VoiceContent({ voice, year }: { voice: S["VoiceReport"]; year: number }) {
  const { goals, open_goals: open, unnamed } = voice;
  const proven = goals.filter((g) => g.level && g.level >= "3").length;
  const none = "No goal was closed in the year.";
  return (
    <>
      <section>
        <h3>Summary</h3>
        <p>{plural(goals.length, "goal")} closed in {year}, {proven} of them at level 3 or higher. {plural(open.length, "goal")} still open.</p>
        {unnamed > 0 && <p>{unnamed === 1 ? "1 company is" : `${unnamed} companies are`} shown without a name for at least one goal, because its case study does not clear it.</p>}
        <p className="muted">{FIR}</p>
      </section>
      <Listing title={`Classes in ${year}`} {...classCounts(goals)} empty={none} />
      <Listing title={`Goals closed in ${year}`} columns={["Company", "Goal", "Goal type", "Role", "Level", "Class"]} empty={none}
        rows={goals.map((g) => [g.company, g.goal, g.goal_type ?? "–", VOICE_ROLES[g.role], g.level_name ?? "No level", g.voice_class ?? "No class"])} />
      <Listing title="Criteria met" columns={["Company", ...Object.values(VOICE_CRITERIA)]} empty={none}
        rows={goals.map((g) => [g.company, ...(Object.keys(VOICE_CRITERIA) as (keyof typeof VOICE_CRITERIA)[]).map((c) => (g.criteria[c] === "yes" ? "Yes" : "No"))])} />
      <Listing title="Sources" columns={["Company", "Shows", "Source"]} empty="No closed goal has a proven change." rows={goals.flatMap((g) => g.sources.map((s) => [g.company, s.shows, s.source]))} />
      <Listing title="Goals still open" columns={["Company", "Goal", "Role", "Started", "Contacts"]} empty="None."
        rows={open.map((g) => [g.company, g.goal, VOICE_ROLES[g.role], g.started_on ? `${dayMonth(g.started_on)}${g.started_with_engagement ? " (engagement)" : ""}` : "–", g.contacts])} />
    </>
  );
}
