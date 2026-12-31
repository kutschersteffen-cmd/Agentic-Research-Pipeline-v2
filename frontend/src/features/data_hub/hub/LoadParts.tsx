import { useListSearch } from "../../../lib/useListSearch";
import { formatRelative, formatVolume } from "../portfolios/format";
import { percent } from "../release/format";
import { Section } from "../release/parts";
import type { Check, FeedName } from "./api";
import { counted } from "./hubText";

type Part = Check["parts"][number];
/** From this distance to 100 on, a sum becomes an open point (spec decision 17). */
const SUM_IS_OFF = 0.1;

/** What a file brings, one row per portfolio or index, then how the largest weights change. */
export function Parts({ feed, parts }: { feed: FeedName; parts: Part[] }) {
  const { shown, search } = useListSearch(parts, (p) => p.name, feed === "index" ? "Search indices" : "Search portfolios");
  const positions = feed === "holdings" || feed === "index";
  if (!positions) return <p>{parts.map((p) => `${p.name}: ${counted(p.rows, "row")}`).join(", ")}.</p>;
  return (
    <>
      {search}
      <div className="scroll-box dh-points-box" role="region" aria-label="What the file brings" tabIndex={0}>
        <table className="co-table dh-table">
          <caption className="visually-hidden">What the file brings</caption>
          <thead>
            <tr>
              <th scope="col">{feed === "index" ? "Index" : "Portfolio"}</th><th scope="col">Positions</th>
              {feed === "holdings" && <><th scope="col">Value</th><th scope="col">Since the state in use</th></>}
              <th scope="col">Sum of weights</th><th scope="col">Without a company</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((p) => (
              <tr key={p.source_id} data-still="">
                <td>{p.name}</td><td data-head="Positions">{p.rows.toLocaleString("en")}</td>
                {feed === "holdings" && <><td data-head="Value">{formatVolume(p.value_eur)}</td><td data-head="Since the state in use">{formatRelative(p.value_eur, p.value_before)}</td></>}
                <td data-head="Sum of weights"><span className="dh-status" data-tone={off(p) ? "person" : undefined}>{percent(p.sum_pct)}</span></td>
                <td data-head="Without a company"><span className="dh-status" data-tone={p.unmatched ? "person" : undefined}>{p.unmatched}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Changes parts={parts} />
    </>
  );
}

const off = (p: Part) => p.sum_pct !== null && Math.abs(p.sum_pct - 100) > SUM_IS_OFF + 1e-9;

function Changes({ parts }: { parts: Part[] }) {
  const rows = parts.flatMap((p) => p.changes.map((c) => ({ ...c, of: p.name })));
  const { shown, search } = useListSearch(rows, (c) => `${c.name} ${c.of}`, "Search changes");
  if (rows.length === 0) return null;
  const by = (c: (typeof rows)[number]) => (c.now_pct ?? 0) - (c.before_pct ?? 0);
  const largest = Math.max(...rows.map((c) => Math.abs(by(c))));
  return (
    <Section title="Largest changes">
      {search}
      <div className="scroll-box dh-points-box" role="region" aria-label="Largest changes" tabIndex={0}>
        <table className="co-table dh-table">
          <caption className="visually-hidden">Largest changes</caption>
          <thead><tr><th scope="col">Company</th>{parts.length > 1 && <th scope="col">In</th>}<th scope="col">Before</th><th scope="col">Now</th><th scope="col" className="dr-bar-cell"><span className="visually-hidden">Change</span></th></tr></thead>
          <tbody>
            {shown.map((c, i) => (
              <tr key={i} data-still="">
                <td>{c.name}</td>{parts.length > 1 && <td data-head="In">{c.of}</td>}
                <td data-head="Before">{percent(c.before_pct)}</td><td data-head="Now">{percent(c.now_pct)}</td>
                <td className="dr-bar-cell"><span className="dr-bar" data-down={by(c) < 0 ? "" : undefined} style={{ "--share": Math.abs(by(c)) / largest } as React.CSSProperties} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}
