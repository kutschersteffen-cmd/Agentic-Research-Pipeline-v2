import type { ReactNode } from "react";
import { lightTokens } from "../../../../components/charts/elementPng";
import { dayMonth } from "../../../../lib/issuer360";
import { plural } from "../figures/content.ts";
import { KeyVotes } from "./KeyVotes";
import { ShownCharts } from "./ReportCharts";
import type { Chart, Picture } from "./charts";
import type { Code, Report } from "./reports";
import type { ChartData } from "./useCharts";

/** The whole report as it will be read, on white pages; what is still open is marked where it belongs. */
export function Preview({ report, code, charts, data, kept, record }: { report: Report; code: Code; charts: Chart[]; data: ChartData; kept?: Picture[] | null; /** The figures and case studies of the year. */ record: ReactNode }) {
  const open = (keys: string[]) => report.open_points.filter((p) => keys.includes(p.section)).length;
  const { signature } = code;
  return (
    <div className="uk-pages" style={{ ...lightTokens(), colorScheme: "light" }}>
      <section className="uk-page uk-title">
        <h2>{report.title}</h2>
        <p>{signature ? `Approved by ${signature.body} on ${dayMonth(signature.approved_on)} and signed by ${signature.name}, ${signature.role}.` : report.state === "approved" ? "Approved, not signed." : "Draft"}</p>
      </section>
      {code.sections.map((s) => {
        const waiting = open([s.key, ...s.parts, ...(s.key === "p3" ? ["case_studies"] : [])]);
        return (
          <section key={s.key} className="uk-page" aria-label={s.title}>
            <h3>{s.title}</h3>
            {waiting > 0 && <p className="dk-amber">{waiting === 1 ? "1 point is still open here." : `${plural(waiting, "point")} are still open here.`}</p>}
            {s.parts.map((key) => {
              const part = report.sections.find((x) => x.key === key)!;
              const votes = key === "key_votes" && code.key_votes.length > 0;
              return (part.text || votes) && <div key={key}><h4>{part.title}</h4>{part.text && <p className="dk-text">{part.text}</p>}{votes && <KeyVotes report={report} code={code} />}</div>;
            })}
            <ShownCharts charts={charts.filter((c) => c.section === s.key)} data={data} kept={kept} />
            {s.key === "p3" && record}
          </section>
        );
      })}
    </div>
  );
}
