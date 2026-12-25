import { useMemo, useState } from "react";
import { keepPreviousData, useQueries, useQuery } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { Select } from "../../../../components/ui/Select";
import { Slider } from "../../../../components/ui/Slider";
import type { ResearchedMeeting } from "../reviews";
import { dateText, errorDetail, voteKeys, votesApi, type Leaf, type Position, type Rule } from "../votes";
import { useDebounced } from "../../../../lib/useDebounced";
import { leaves } from "../guidelines";
import { engineApi, engineKeys, type RuleTrialMeeting } from "./api";
import { FALLBACK, criterionName, rangeOf, valueText, type CriterionRow } from "./labels";
import { boolOn, factsOf, kindOf, limitValueOf, rowOf, ruleSentence, type Ctx } from "./rule";
import { Choice, Direction } from "./ui";

// The right side of the rule editor: what the rule does to the newest researched meetings (`POST /rules/try`). Nothing is stored.

type Assumed = Record<string, number | boolean>;
type Committee = "as_filed" | "unknown" | "not_up";


/** The value of a criterion that makes the rule apply: what `If` asks for, one step past the limit; what `Only if` asks for; the opposite of `Unless`. */
function hitValue(key: string, rule: Rule, ctx: Ctx): number | boolean {
  const asked = (l: Leaf, flip: boolean): number | boolean => {
    if (kindOf(ctx, key) === "bool") return boolOn(l) !== flip;
    const limit = typeof l.value === "object" && l.value !== null && "fact" in l.value ? 10 : (limitValueOf(ctx, rule, l) ?? 0);
    const step = rangeOf(rowOf(ctx, key), limit)[2];
    const up = l.op === ">" || l.op === ">=";
    return (l.op === ">" || l.op === "<") !== flip ? limit + (up ? step : -step) : limit;
  };
  for (const [c, flip] of [[rule.fires_if, false], [rule.when, false], [rule.unless, true]] as const) {
    const leaf = leaves(c).find((l) => l.fact === key);
    if (leaf) return asked(leaf, flip);
  }
  return kindOf(ctx, key) === "bool" ? true : 0;
}

type Props = { rule: Rule; positions: Position[]; rows: CriterionRow[]; meetings: ResearchedMeeting[]; ctx: Ctx };

export function RuleTest({ rule, positions, rows, meetings, ctx }: Props) {
  const [ids, setIds] = useState<string[]>(() => meetings.slice(0, 2).map((m) => m.meeting_id));
  const [committee, setCommittee] = useState<Committee>("as_filed");
  const [own, setOwn] = useState<Assumed>({});
  const shown = useDebounced(rule, 350);
  const body = (values: Assumed) => ({
    rule: shown as unknown as Record<string, unknown>, positions: positions.filter((p) => p.issue_id === shown.issue_id) as unknown as Record<string, unknown>[],
    criteria: rows.flatMap((r) => (r.definition ? [r.definition] : [])) as unknown as Record<string, unknown>[], meeting_ids: ids, assume: { values, committee },
  });
  const keyed = JSON.stringify([shown, positions.find((p) => p.issue_id === shown.issue_id), ids, committee]);
  const probe = useQuery({ queryKey: [...engineKeys.criteria, "try-probe", keyed], queryFn: () => engineApi.tryRule(body({})), enabled: ids.length > 0, placeholderData: keepPreviousData });
  const missing = useMemo(() => [...new Set((probe.data?.meetings ?? []).flatMap((m) => m.missing))], [probe.data]);
  const assumed: Assumed = useMemo(() => ({ ...Object.fromEntries(missing.map((k) => [k, hitValue(k, shown, ctx)])), ...own }), [missing, shown, ctx, own]);
  const hasAssumed = Object.keys(assumed).length > 0;
  const run = useQuery({ queryKey: [...engineKeys.criteria, "try", keyed, JSON.stringify(assumed)], queryFn: () => engineApi.tryRule(body(assumed)), enabled: probe.isSuccess && hasAssumed, placeholderData: keepPreviousData });
  const result = hasAssumed ? run.data : probe.data; // nothing assumed: the probe already answered the same question
  const names = useQueries({ queries: ids.map((id) => ({ queryKey: voteKeys.meeting(id), queryFn: () => votesApi.meeting(id), staleTime: 300_000 })) });
  const itemName = (meeting: string, item: string) => {
    const d = names[ids.indexOf(meeting)]?.data;
    const i = d?.items.find((x) => x.item_id === item);
    return i ? `Item ${i.item_number ?? ""}${i.director_name ? `, ${i.director_name}` : i.description ? `, ${i.description}` : ""}`.replace("Item , ", "Item ") : item;
  };
  const responsible = rule.responsible !== undefined;
  const keys = factsOf(rule).filter((k) => rowOf(ctx, k)?.source !== "calculated" && rowOf(ctx, k)?.type !== "text");
  const error = probe.error ?? run.error;

  return (
    <div className="pe-test">
      <p className="pe-assume"><Icon name="Alert" />Assumed values for a test, not real findings about these companies.</p>
      <div className="pe-test-meetings">
        {ids.map((id, i) => (
          <Select key={i} name={`Meeting ${i + 1}`} value={id} onChange={(to) => setIds(ids.map((x, j) => (j === i ? to : x)))}
            options={meetings.map((m) => ({ value: m.meeting_id, label: `${m.company_name ?? m.meeting_id}${m.meeting_date ? `, ${dateText(m.meeting_date)}` : ""}` }))} />
        ))}
        {ids.length < 3 && ids.length < meetings.length && <button type="button" className="link-button" onClick={() => setIds([...ids, meetings.find((m) => !ids.includes(m.meeting_id))?.meeting_id ?? ids[0]])}>Add a meeting</button>}
        {ids.length > 1 && <button type="button" className="link-button" onClick={() => setIds(ids.slice(0, -1))}>Remove the last meeting</button>}
      </div>
      {keys.length > 0 && (
        <ul className="pe-assumed">
          {keys.map((k) => {
            const row = rowOf(ctx, k);
            const v = k in assumed ? assumed[k] : undefined;
            return (
              <li key={k}>
                <span>{criterionName(k, row)}</span>
                {v === undefined ? <button type="button" className="link-button" onClick={() => setOwn({ ...own, [k]: hitValue(k, shown, ctx) })}>Real value, change</button>
                  : typeof v === "boolean" ? <Choice label={`Assumed: ${criterionName(k, row)}`} value={v} options={[[true, "Yes"], [false, "No"]]} onChange={(x) => setOwn({ ...own, [k]: x })} />
                    : <AssumedNumber name={criterionName(k, row)} value={v} range={rangeOf(row, v)} onChange={(x) => setOwn({ ...own, [k]: x })} />}
              </li>
            );
          })}
        </ul>
      )}
      {responsible && (
        <Choice<Committee> label="Committee" value={committee} options={[["as_filed", "As filed"], ["unknown", "Committee not found"], ["not_up", "Not up for election"]]} onChange={setCommittee} />
      )}
      {error && <p className="error-text" role="alert">{errorDetail(error)}</p>}
      {(result?.meetings ?? []).map((m) => <MeetingResult key={m.meeting_id} m={m} rule={rule} ctx={ctx} assumed={assumed} committee={committee} wasMissing={probe.data?.meetings.find((x) => x.meeting_id === m.meeting_id)?.missing ?? []} company={meetings.find((x) => x.meeting_id === m.meeting_id)?.company_name ?? ""} itemName={itemName} />)}
      {(probe.isPending || (hasAssumed && run.isPending)) && !error && <p className="pd-quiet loading" role="status">Trying the rule…</p>}
    </div>
  );
}

function AssumedNumber({ name, value, range, onChange }: { name: string; value: number; range: [number, number, number]; onChange: (v: number) => void }) {
  return (
    <span className="pe-slide">
      <Slider name={`Assumed: ${name}`} min={range[0]} max={range[1]} step={range[2]} value={value} onChange={onChange} />
      <output>{value}</output>
    </span>
  );
}

function MeetingResult({ m, rule, ctx, assumed, committee, wasMissing, company, itemName }: { m: RuleTrialMeeting; rule: Rule; ctx: Ctx; assumed: Assumed; committee: Committee; wasMissing: string[]; company: string; itemName: (meeting: string, item: string) => string }) {
  const [quote, setQuote] = useState(false);
  const resp = m.responsible as { committee?: string | null; persons?: string[]; page?: number | null; quote?: string | null; fallback?: string | null } | null;
  const fired = m.finding === true;
  const used = [...new Set([...wasMissing, ...m.missing])].filter((k) => k in assumed); // the values that stood in for what the filing does not give
  const finding = fired ? (used.length ? used.map((k) => `${criterionName(k, rowOf(ctx, k))}: ${valueText(assumed[k], rowOf(ctx, k)?.unit)} (assumed)`).join("; ") : ruleSentence(rule, ctx)) : m.excepted ? "An exception applies." : m.finding === "missing" ? `A value is missing: ${m.missing.map((k) => criterionName(k, rowOf(ctx, k))).join(", ")}.` : "The rule does not apply. Nothing changes.";
  return (
    <section className="pe-result" aria-label={company}>
      <h4>{company}</h4>
      <Step icon={fired ? "Alert" : "Done"} head="Finding">{finding}</Step>
      {fired && rule.responsible && (
        <>
          <Step icon="Committee" head="Responsible committee" warn={!resp?.committee}>
            {resp?.committee ? <>{resp.committee}{" "}<button type="button" className="link-button" aria-expanded={quote} onClick={() => setQuote(!quote)}>{resp.page ? `Page ${resp.page}` : "Proxy statement"}</button>{quote && resp.quote && <mark className="pe-mark">{resp.quote}</mark>}</> : committee === "unknown" ? "Not named in the proxy statement" : "No committee entered yet"}
          </Step>
          <Step icon="Person" head={rule.responsible.members === "all" ? "Members" : "Responsible person"} warn={!resp?.persons?.length}>
            {resp?.persons?.length ? resp.persons.join(", ") : "Unknown"}
            {resp?.fallback && <span className="pd-quiet pe-line">Fallback: {FALLBACK[resp.fallback] ?? resp.fallback.replaceAll("_", " ")}</span>}
          </Step>
        </>
      )}
      {fired && (
        <Step icon="Vote" head="Ballot item and recommendation">
          {m.items.filter((i) => i.direction).length > 0
            ? <ul className="pe-items">{m.items.filter((i) => i.direction).map((i) => <li key={i.item_id}><span>{itemName(m.meeting_id, i.item_id)}</span><Direction value={i.direction ?? ""} /></li>)}</ul>
            : m.unplaced.length > 0 ? (m.unplaced[0] as { reason?: string }).reason ?? "No ballot item carries this finding." : "No matching ballot item at this meeting."}
        </Step>
      )}
    </section>
  );
}

function Step({ icon, head, warn, children }: { icon: "Alert" | "Done" | "Committee" | "Person" | "Vote"; head: string; warn?: boolean; children: React.ReactNode }) {
  return (
    <div className="pe-step" data-warn={warn || undefined}>
      <Icon name={icon} />
      <div><span className="pd-quiet">{head}</span><p>{children}</p></div>
    </div>
  );
}
