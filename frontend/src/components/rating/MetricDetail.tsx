import { useRef } from "react";
import { addThreshold, betterOf, findMetric, flipBetter, mapMetric, moveThreshold, snapTo, stepFor, type CompanyResult, type Metric, type MissingPolicy, type RatingField } from "../../lib/ratingBoard";
import { Slider } from "./Slider";
import { useBoard } from "./dnd";
import { Segs, type Edit } from "./shared";

const MISSING: [MissingPolicy, string][] = [["reweight", "Missing: skip and reweight"], ["score_0", "Missing: counts as 0"], ["exclude", "Missing: no score for the theme"]];
const AWAITING_TEXT = "Click the strip where a threshold should go. The system never invents one.";

/** One of four shades for how many of the metric's points a company got; none when it has no value. */
const shade = (points: number | null, max: number, waiting: boolean) => (points == null || waiting ? "n" : String(Math.max(0, Math.min(3, Math.round((points / (max || 1)) * 3)))));

const fmtValue = (v: unknown) => (typeof v === "boolean" ? (v ? "yes" : "no") : String(v));

/** The open metric: how it scores, with the companies as dots on a strip (numbers) or in buckets (yes/no and lists). */
export function MetricDetail({ edit, field, fieldId, companies, follow }: { edit: Edit; field: RatingField | undefined; fieldId: string; companies: CompanyResult[]; follow: string | null }) {
  const { edit: canEdit } = useBoard();
  const track = useRef<HTMLDivElement>(null);
  const at = findMetric(edit.draft, fieldId);
  if (!at) return null;
  const m: Metric = edit.draft.pillars[at[0]].themes[at[1]].metrics[at[2]];
  const name = field?.name ?? fieldId;
  const here = `${edit.draft.pillars[at[0]].name} › ${edit.draft.pillars[at[0]].themes[at[1]].name}`;
  const patch = (fn: (x: Metric) => Metric) => edit.replace((d) => mapMetric(d, at, fn));
  const rows = companies.map((c) => ({ c, ind: c.indicators[fieldId] })).filter((x) => x.ind);
  const withValue = rows.filter((x) => x.ind.value != null && !x.ind.missing);
  const known = rows.length > 0; // the companies' values arrive with the first preview that holds this metric
  const missing = rows.filter((x) => x.ind.missing || x.ind.value == null);
  const numeric = field && !["boolean", "enum"].includes(field.data_type);
  const rule = m.rule;
  const waiting = rule.type === "scale" && rule.bands.length === 0;

  return (
    <section className="rb-panel" aria-label={`Metric ${name}`}>
      <h2 className="rb-h2"><span>{name}</span><span className="rb-dim">{here} · dots are companies</span></h2>
      <div className="rb-row rb-between">
        {numeric ? (
          <Segs label="How it scores" value={rule.type === "rank" ? "rank" : "scale"} disabled={!canEdit}
            options={[["scale", "Thresholds"], ["rank", "Rank among companies"]]}
            onPick={(v) => patch((x) => ({ ...x, rule: v === "rank" ? { type: "rank", better: "higher" } : { type: "scale", bands: [] } }))} />
        ) : <span className="rb-tag">{rule.type === "yes_no" ? "Yes / no" : "Points per value"}</span>}
        {rule.type === "scale" && (
          <Segs label="Which direction is better" value={betterOf(rule.bands)} disabled={!canEdit} options={[["higher", "higher is better"], ["lower", "lower is better"]]}
            onPick={(v) => patch((x) => (x.rule.type === "scale" ? { ...x, rule: { type: "scale", bands: flipBetter(x.rule.bands, v) } } : x))} />
        )}
        {rule.type === "rank" && (
          <Segs label="Which direction is better" value={rule.better} disabled={!canEdit} options={[["higher", "higher is better"], ["lower", "lower is better"]]}
            onPick={(v) => patch((x) => ({ ...x, rule: { type: "rank", better: v } }))} />
        )}
        <select aria-label="Missing value" value={m.missing_policy} disabled={!canEdit} onChange={(e) => patch((x) => ({ ...x, missing_policy: e.target.value as MissingPolicy }))}>
          {MISSING.map(([k, text]) => <option key={k} value={k}>{text}</option>)}
        </select>
      </div>

      {numeric && (rule.type === "scale" || rule.type === "rank") && (() => {
        const values = withValue.map((x) => Number(x.ind.value)).filter((v) => Number.isFinite(v));
        const bands = rule.type === "scale" ? rule.bands : [];
        const all = [...values, ...bands.map((b) => b.value)];
        const step = stepFor(values);
        const pad = (Math.max(...all, 1) - Math.min(...all, 0)) * 0.08 || 1;
        const lo = Math.floor(Math.min(...all, 0) - (all.length ? pad : 0)), hi = Math.ceil(Math.max(...all, 1) + pad);
        const pos = (x: number) => `${Math.max(0, Math.min(100, ((x - lo) / (hi - lo)) * 100))}%`;
        const median = values.length ? [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)] : (lo + hi) / 2;
        const add = (v: number) => known && patch((x) => (x.rule.type === "scale" ? { ...x, rule: { type: "scale", bands: addThreshold(x.rule.bands, snapTo(v, step)) } } : x));
        const better = betterOf(bands);
        const unit = field?.unit ? ` (${field.unit})` : "";
        return (
          <>
            <div
              ref={track}
              className="rb-strip"
              data-rank={rule.type === "rank" ? "" : undefined}
              data-waiting={waiting ? "" : undefined}
              onClick={(e) => {
                if (!canEdit || rule.type !== "scale" || !known) return;
                const rect = e.currentTarget.getBoundingClientRect();
                add(rect.width > 0 ? lo + ((e.clientX - rect.left) / rect.width) * (hi - lo) : median);
              }}
            >
              {withValue.map(({ c, ind }, k) => (
                <span key={c.issuer_ref} className="rb-dot" data-shade={shade(ind.points, ind.max_points, waiting)} data-me={c.issuer_ref === follow ? "" : undefined}
                  style={{ left: pos(Number(ind.value)), top: 10 + (k % 3) * 15 }} title={`${c.company}: ${fmtValue(ind.value)} → ${waiting ? "–" : ind.points} points`} />
              ))}
              {bands.map((b, i) => {
                const prev = bands[i - 1]?.value, next = bands[i + 1]?.value;
                const min = better === "higher" ? (next !== undefined ? next + step : lo) : (prev !== undefined ? prev + step : lo);
                const max = better === "higher" ? (prev !== undefined ? prev - step : hi) : (next !== undefined ? next - step : hi);
                return (
                  <Slider key={i} className="rb-thr" style={{ left: pos(b.value) }} label={`Threshold ${i + 1}`} value={b.value} min={Math.min(min, b.value)} max={Math.max(max, b.value)}
                    from={lo} to={hi} track={track} step={step} snap={(v) => snapTo(v, step)} disabled={!canEdit} onBegin={edit.begin}
                    onChange={(v) => edit.tweak((d) => { const r = d.pillars[at[0]].themes[at[1]].metrics[at[2]].rule; if (r.type === "scale") r.bands = moveThreshold(r.bands, i, v); })}>
                    <span className="rb-thr-tag">{b.value}</span>
                  </Slider>
                );
              })}
              <span className="rb-axis"><span>{lo}</span><span>{name}{unit}</span><span>{hi}</span></span>
            </div>
            <p className="rb-dim rb-note">
              {!known ? "Loading the companies' values…"
                : rule.type === "rank" ? "Points = rank among the companies in this rating, 0 to 3."
                : waiting ? AWAITING_TEXT : "Drag a threshold, drag the points number, or click the strip to add a threshold."}
            </p>
            {rule.type === "scale" && (
              <ul className="rb-thr-list" aria-label="Thresholds">
                {bands.map((b, i) => (
                  <li key={i}>
                    <span className="rb-mono">{b.op} {b.value}</span> →
                    <Slider className="rb-scrub" label={`Points at threshold ${i + 1}`} title="Points: drag left or right" value={b.score} min={0} max={20} pxPerUnit={10} disabled={!canEdit} onBegin={edit.begin}
                      onChange={(v) => edit.tweak((d) => { const r = d.pillars[at[0]].themes[at[1]].metrics[at[2]].rule; if (r.type === "scale") r.bands[i].score = v; })}>{b.score}</Slider> points
                    {canEdit && <button type="button" className="rb-x" aria-label={`Remove threshold ${i + 1}`} onClick={() => patch((x) => (x.rule.type === "scale" ? { ...x, rule: { type: "scale", bands: x.rule.bands.filter((_, j) => j !== i) } } : x))}>×</button>}
                  </li>
                ))}
                {canEdit && <li><button type="button" className="rb-quiet" onClick={() => add(median)}>Add threshold</button></li>}
              </ul>
            )}
          </>
        );
      })()}

      {(rule.type === "yes_no" || rule.type === "enum") && (
        <div className="rb-buckets">
          {(rule.type === "yes_no" ? [true, false] : Object.keys(rule.map)).map((val) => {
            const pts = rule.type === "yes_no" ? (val ? 1 : 0) : rule.map[val as string];
            const cs = withValue.filter((x) => x.ind.value === val);
            return (
              <div key={String(val)} className="rb-bucket">
                <div><span className="rb-tag">{fmtValue(val)}</span> →{" "}
                  {rule.type === "enum" ? (
                    <Slider className="rb-scrub" label={`Points for ${val}`} title="Points: drag left or right" value={pts} min={0} max={20} pxPerUnit={10} disabled={!canEdit} onBegin={edit.begin}
                      onChange={(v) => edit.tweak((d) => { const r = d.pillars[at[0]].themes[at[1]].metrics[at[2]].rule; if (r.type === "enum") r.map[val as string] = v; })}>{pts}</Slider>
                  ) : pts} points</div>
                <div>{cs.map(({ c, ind }) => (
                  <span key={c.issuer_ref} className="rb-cdot" data-shade={shade(ind.points, ind.max_points, false)} data-me={c.issuer_ref === follow ? "" : undefined}>{c.company}</span>
                ))}{cs.length === 0 && <span className="rb-dim">no company</span>}</div>
              </div>
            );
          })}
        </div>
      )}
      {missing.length > 0 && <p className="rb-dim rb-note">No value: {missing.map((x) => x.c.company).join(", ")} · {MISSING.find((x) => x[0] === m.missing_policy)![1].replace("Missing: ", "")}</p>}
    </section>
  );
}
