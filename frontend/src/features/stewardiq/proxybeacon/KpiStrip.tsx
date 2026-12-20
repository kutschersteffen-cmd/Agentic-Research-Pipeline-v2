import { useQuery } from "@tanstack/react-query";
import { pct, voteKeys, votesApi } from "./votes";

type Kpi = { figure: string; label: string; amber?: boolean };

/** The figures under the ProxyBeacon head, on every tab. */
export function KpiStrip() {
  const check = useQuery({ queryKey: voteKeys.check(null, "npx"), queryFn: () => votesApi.check(null) });
  const significant = useQuery({ queryKey: voteKeys.significant, queryFn: votesApi.significant });
  const meetings = useQuery({ queryKey: voteKeys.meetings, queryFn: votesApi.meetings });
  const readiness = useQuery({ queryKey: voteKeys.readiness, queryFn: votesApi.readiness });
  const split = useQuery({ queryKey: voteKeys.splitSummary, queryFn: votesApi.splitSummary });
  const kpis: Kpi[] = [];
  const c = check.data;
  if (c) {
    kpis.push(c.checked === 0
      ? { figure: "–", label: "shadow agreement, nothing checked yet" }
      : { figure: `${pct(c.agreement_pct ?? 0)} %`, label: `shadow agreement, ${c.checked - c.disagreements.length} of ${c.checked}` });
  }
  if (significant.data) kpis.push({ figure: String(significant.data.length), label: "significant votes" });
  if (meetings.data) {
    const open = meetings.data.reduce((n, m) => n + m.open_recommendations, 0); // items with a recommendation that waits on a person
    kpis.push({ figure: String(open), label: "recommendations to decide", amber: open > 0 });
  }
  const r = readiness.data;
  if (r) {
    const base = "ready 2 business days before cutoff";
    if (r.meetings === 0) kpis.push({ figure: "–", label: `${base}, no cutoff passed yet` });
    else if (r.items === 0) kpis.push({ figure: "–", label: `${base}, ${r.late} late, none on time to count` });
    else {
      const ready = r.ready_pct ?? 0;
      kpis.push({ figure: `${pct(ready)} %`, label: `${base}, target ${r.target_pct} %${r.late > 0 ? ` · ${r.late} late` : ""}`, amber: ready < r.target_pct });
    }
  }
  if (split.data) kpis.push({ figure: String(split.data.split_items), label: "split across mandates" });
  const settled = [check, significant, meetings, readiness, split].every((q) => !q.isPending);
  if (!settled) return null; // all the figures appear together
  return (
    <dl className="pb-kpis" aria-label="Key figures">
      {kpis.map((k) => (
        <div key={k.label}>
          <dt className={k.amber ? "pb-amber" : undefined}>{k.figure}</dt>
          <dd>{k.label}</dd>
        </div>
      ))}
    </dl>
  );
}
