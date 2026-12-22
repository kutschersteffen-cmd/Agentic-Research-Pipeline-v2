import { useState } from "react";
import { KINDS, LEVELS, ON_MISSING, OPS, RESULTS, ROLES, conditionText } from "./guidelines";
import type { Condition, FactEntry, Leaf, Position, Rule, RuleTest, RulesCheck } from "./votes";

type Group = { all: Condition[] } | { any: Condition[] };
const isGroup = (c: Condition): c is Group => "all" in c || "any" in c;
const members = (g: Group): Condition[] => ("all" in g ? g.all : g.any);
const withMembers = (g: Group, list: Condition[]): Group => ("all" in g ? { all: list } : { any: list });
/** A group nested deeper than the form edits (one group inside the top group). */
const tooDeep = (c: Condition, level = 1): boolean => isGroup(c) && (level > 2 || members(c).some((m) => tooDeep(m, level + 1)));

const OPS_BY_TYPE: Record<string, string[]> = { number: ["<", "<=", ">", ">="], bool: ["==", "!=", "is_not_true"], text: ["==", "!=", "contains_any"] };

/** The parameter names of a position, nested ones dotted (`audit.min_pct`). */
function paramNames(parameters: Record<string, unknown>, prefix = ""): string[] {
  return Object.entries(parameters).flatMap(([k, v]) => (v && typeof v === "object" && !Array.isArray(v) ? paramNames(v as Record<string, unknown>, `${prefix}${k}.`) : [`${prefix}${k}`]));
}

const csv = (list: string[] | undefined) => (list ?? []).join(", ");
const fromCsv = (text: string) => text.split(",").map((x) => x.trim()).filter(Boolean);

type Facts = Map<string, FactEntry>;

function LeafRow({ leaf, facts, params, onChange, onRemove }: { leaf: Leaf; facts: Facts; params: string[]; onChange: (l: Leaf) => void; onRemove: () => void }) {
  const kind = facts.get(leaf.fact)?.type ?? "number";
  const isParam = leaf.value != null && typeof leaf.value === "object" && !Array.isArray(leaf.value);
  const set = (patch: Partial<Leaf>) => onChange({ ...leaf, ...patch });
  const setFact = (fact: string) => {
    const t = facts.get(fact)?.type ?? "number";
    onChange({ fact, op: OPS_BY_TYPE[t][0], value: t === "bool" ? true : t === "number" ? 0 : "" });
  };
  const setOp = (op: string) => set(op === "is_not_true" ? { op, value: undefined } : { op, value: leaf.value ?? (kind === "bool" ? true : kind === "number" ? 0 : "") });
  return (
    <div className="pb-cond-row">
      <select aria-label="Fact" value={leaf.fact} onChange={(e) => setFact(e.target.value)}>
        {!facts.has(leaf.fact) && <option value={leaf.fact}>{leaf.fact}</option>}
        {[...facts.keys()].map((k) => <option key={k} value={k}>{k}</option>)}
      </select>
      <select aria-label="Operator" value={leaf.op} onChange={(e) => setOp(e.target.value)}>
        {OPS_BY_TYPE[kind].map((o) => <option key={o} value={o}>{OPS[o]}</option>)}
      </select>
      {leaf.op !== "is_not_true" && kind === "number" && (
        <select aria-label="Value from" value={isParam ? "param" : "number"} onChange={(e) => set({ value: e.target.value === "param" ? { param: params[0] ?? "" } : 0 })}>
          <option value="number">number</option><option value="param">parameter</option>
        </select>
      )}
      {leaf.op !== "is_not_true" && (isParam ? (
        <select aria-label="Parameter" value={(leaf.value as { param: string }).param} onChange={(e) => set({ value: { param: e.target.value } })}>
          {params.map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
      ) : kind === "bool" ? (
        <select aria-label="Value" value={String(leaf.value)} onChange={(e) => set({ value: e.target.value === "true" })}><option value="true">true</option><option value="false">false</option></select>
      ) : kind === "number" ? (
        <input aria-label="Value" type="number" value={String(leaf.value ?? "")} onChange={(e) => set({ value: Number(e.target.value) })} />
      ) : (
        <input aria-label="Value" type="text" value={Array.isArray(leaf.value) ? csv(leaf.value as string[]) : String(leaf.value ?? "")}
          onChange={(e) => set({ value: leaf.op === "contains_any" ? fromCsv(e.target.value) : e.target.value })} />
      ))}
      <button type="button" className="secondary" aria-label="Remove condition" onClick={onRemove}>Remove</button>
    </div>
  );
}

function GroupEditor({ group, facts, params, nested, onChange, onRemove }: { group: Group; facts: Facts; params: string[]; nested: boolean; onChange: (g: Group) => void; onRemove?: () => void }) {
  const list = members(group);
  const first = [...facts.keys()][0] ?? "attendance_pct";
  const setList = (next: Condition[]) => onChange(withMembers(group, next));
  const replace = (i: number, c: Condition) => setList(list.map((x, j) => (j === i ? c : x)));
  return (
    <div className={nested ? "pb-cond-group pb-cond-nested" : "pb-cond-group"}>
      <label>Match
        <select value={"all" in group ? "all" : "any"} onChange={(e) => onChange(e.target.value === "all" ? { all: list } : { any: list })}>
          <option value="all">all of</option><option value="any">any of</option>
        </select>
      </label>
      {list.map((c, i) => isGroup(c)
        ? <GroupEditor key={i} group={c} facts={facts} params={params} nested onChange={(g) => replace(i, g)} onRemove={() => setList(list.filter((_, j) => j !== i))} />
        : <LeafRow key={i} leaf={c} facts={facts} params={params} onChange={(l) => replace(i, l)} onRemove={() => setList(list.filter((_, j) => j !== i))} />)}
      <div className="pb-bar2">
        <button type="button" className="secondary" onClick={() => setList([...list, { fact: first, op: OPS_BY_TYPE[facts.get(first)?.type ?? "number"][0], value: 0 }])}>Add condition</button>
        {!nested && !list.some(isGroup) && <button type="button" className="secondary" onClick={() => setList([...list, { any: [{ fact: first, op: "<", value: 0 }] }])}>Add group</button>}
        {onRemove && <button type="button" className="secondary" onClick={onRemove}>Remove group</button>}
      </div>
    </div>
  );
}

function ConditionEditor({ label, value, facts, params, onChange }: { label: string; value: Condition | null | undefined; facts: Facts; params: string[]; onChange: (c: Condition | null) => void }) {
  const first = [...facts.keys()][0] ?? "attendance_pct";
  return (
    <section aria-label={label} className="pb-cond">
      <h4>{label}</h4>
      {!value ? (
        <p className="muted">{label === "Applies when" ? "Always" : "Always fires"} <button type="button" className="secondary" onClick={() => onChange({ all: [{ fact: first, op: OPS_BY_TYPE[facts.get(first)?.type ?? "number"][0], value: 0 }] })}>Add condition</button></p>
      ) : tooDeep(value) ? (
        <><p className="muted">Nested deeper than the form edits; shown as JSON, read-only.</p><pre className="pb-json">{JSON.stringify(value, null, 2)}</pre></>
      ) : (
        <GroupEditor group={isGroup(value) ? value : { all: [value] }} facts={facts} params={params} nested={false} onChange={onChange} />
      )}
      {value && <p className="muted">{conditionText(value)}</p>}
      {value && !tooDeep(value) && <button type="button" className="secondary" onClick={() => onChange(null)}>Remove all conditions</button>}
    </section>
  );
}

function Checks({ name, options, value, onChange }: { name: string; options: string[]; value: string[] | undefined; onChange: (v: string[]) => void }) {
  const have = new Set(value ?? []);
  return (
    <fieldset className="pb-checks"><legend>{name}</legend>
      {options.map((o) => (
        <label key={o} className="pb-check-field"><input type="checkbox" checked={have.has(o)} onChange={(e) => onChange(options.filter((x) => (x === o ? e.target.checked : have.has(x))))} />{o.replaceAll("_", " ")}</label>
      ))}
    </fieldset>
  );
}

function TestRow({ test, result, onChange, onRemove }: { test: RuleTest; result: RulesCheck["tests"][number] | undefined; onChange: (t: RuleTest) => void; onRemove: () => void }) {
  const [text, setText] = useState(JSON.stringify(test.facts));
  const [bad, setBad] = useState(false);
  const commit = (value: string) => {
    setText(value);
    try { onChange({ ...test, facts: JSON.parse(value) as Record<string, unknown> }); setBad(false); } catch { setBad(true); }
  };
  return (
    <li className="pb-test">
      <input aria-label="Test name" value={test.name} onChange={(e) => onChange({ ...test, name: e.target.value })} />
      <select aria-label="Expected outcome" value={test.expect} onChange={(e) => onChange({ ...test, expect: e.target.value })}>
        {["fired", "passed", "missing", "not_applicable", "skipped", "excepted"].map((o) => <option key={o} value={o}>{o.replaceAll("_", " ")}</option>)}
      </select>
      <input aria-label="Test facts (JSON)" aria-invalid={bad} value={text} onChange={(e) => commit(e.target.value)} />
      {result && <span className={result.ok ? "pb-checked" : "error-text"}>{result.ok ? "ok" : `got ${result.got}`}</span>}
      <button type="button" className="secondary" aria-label="Remove test" onClick={onRemove}>Remove</button>
    </li>
  );
}

export type RuleFormProps = {
  rule: Rule; position: Position | undefined; positions: Position[]; facts: Facts; tests: RuleTest[]; check: RulesCheck | null; canEdit: boolean;
  onRule: (patch: Partial<Rule>) => void; onTests: (tests: RuleTest[]) => void; onRun: () => void; running: boolean;
  onCopy: () => void; onDelete: () => void;
};

/** One rule as a form (read-only for viewers): scope, conditions, result and its tests. */
export function RuleForm({ rule, position, positions, facts, tests, check, canEdit, onRule, onTests, onRun, running, onCopy, onDelete }: RuleFormProps) {
  const params = paramNames(position?.parameters ?? {});
  const results = (check?.tests ?? []).filter((t) => t.rule_id === rule.rule_id);
  const passed = results.filter((t) => t.ok).length;
  const own = tests.filter((t) => t.rule_id === rule.rule_id);
  const setTest = (t: RuleTest, next: RuleTest | null) => onTests(tests.flatMap((x) => (x === t ? (next ? [next] : []) : [x])));
  return (
    <form className="pb-ruleform" onSubmit={(e) => e.preventDefault()}>
      <fieldset disabled={!canEdit}>
        <div className="pb-field"><label htmlFor="rf-id">Rule id</label><input id="rf-id" value={rule.rule_id} onChange={(e) => onRule({ rule_id: e.target.value })} /></div>
        <div className="pb-field"><label htmlFor="rf-issue">Position</label>
          <select id="rf-issue" value={rule.issue_id} onChange={(e) => onRule({ issue_id: e.target.value })}>{positions.map((p) => <option key={p.issue_id} value={p.issue_id}>{p.issue_id}</option>)}</select>
        </div>
        <div className="pb-field"><label htmlFor="rf-level">Level</label>
          <select id="rf-level" value={rule.level} onChange={(e) => onRule({ level: e.target.value, result: e.target.value === "exception" ? null : (rule.result ?? "against") })}>{LEVELS.map((l) => <option key={l} value={l}>{l}</option>)}</select>
        </div>
        <Checks name="Kinds" options={KINDS} value={rule.kinds} onChange={(kinds) => onRule({ kinds })} />
        <Checks name="Roles" options={ROLES} value={rule.roles} onChange={(roles) => onRule({ roles })} />
        <div className="pb-field"><label htmlFor="rf-markets">Markets (ISO codes or EU)</label><input id="rf-markets" value={csv(rule.markets)} onChange={(e) => onRule({ markets: fromCsv(e.target.value) })} /></div>
        <div className="pb-field"><label htmlFor="rf-sectors">Sectors</label><input id="rf-sectors" value={csv(rule.sectors)} onChange={(e) => onRule({ sectors: fromCsv(e.target.value) })} /></div>
        <div className="pb-field"><label htmlFor="rf-from">Valid from</label><input id="rf-from" type="date" value={rule.valid_from ?? ""} onChange={(e) => onRule({ valid_from: e.target.value || null })} /></div>
        <div className="pb-field"><label htmlFor="rf-to">Valid to</label><input id="rf-to" type="date" value={rule.valid_to ?? ""} onChange={(e) => onRule({ valid_to: e.target.value || null })} /></div>
        <ConditionEditor label="Applies when" value={rule.when} facts={facts} params={params} onChange={(when) => onRule({ when })} />
        <ConditionEditor label="Fires when" value={rule.fires_if} facts={facts} params={params} onChange={(fires_if) => onRule({ fires_if })} />
        {rule.level !== "exception" && (
          <div className="pb-field"><label htmlFor="rf-result">Result</label>
            <select id="rf-result" value={rule.result ?? "against"} onChange={(e) => onRule({ result: e.target.value })}>{RESULTS.map((r) => <option key={r} value={r}>{r}</option>)}</select>
          </div>
        )}
        <div className="pb-field"><label htmlFor="rf-missing">On missing</label>
          <select id="rf-missing" value={rule.on_missing ?? "refer"} onChange={(e) => onRule({ on_missing: e.target.value })}>{ON_MISSING.map((m) => <option key={m} value={m}>{m}</option>)}</select>
        </div>
        {rule.level === "exception" && <div className="pb-field"><label htmlFor="rf-over">Overrides (rule ids)</label><input id="rf-over" value={csv(rule.overrides)} onChange={(e) => onRule({ overrides: fromCsv(e.target.value) })} /></div>}
        <div className="pb-field"><label htmlFor="rf-why">Rationale</label><textarea id="rf-why" value={rule.rationale ?? ""} onChange={(e) => onRule({ rationale: e.target.value })} /></div>
      </fieldset>
      <section aria-label="Tests">
        <h4>Tests</h4>
        <ul className="pb-tests">{own.map((t, i) => <TestRow key={`${t.name}-${i}`} test={t} result={results.find((r) => r.name === t.name)} onChange={(n) => setTest(t, n)} onRemove={() => setTest(t, null)} />)}</ul>
        <div className="pb-bar2">
          {canEdit && <button type="button" className="secondary" onClick={() => onTests([...tests, { rule_id: rule.rule_id, name: "new test", facts: {}, expect: "passed" }])}>Add test</button>}
          <button type="button" disabled={!canEdit || running} onClick={onRun}>Run tests</button>
          {check && results.length > 0 && <span role="status">{passed} of {results.length} tests pass</span>}
        </div>
        {check && check.errors.length > 0 && <ul className="error-text" role="alert">{check.errors.map((e) => <li key={e}>{e}</li>)}</ul>}
        {check?.untested.filter((u) => u.rule_id === rule.rule_id).map((u) => <p key={u.rule_id} className="muted">Needs a test for: {u.needs.join(", ")}</p>)}
      </section>
      {canEdit && (
        <div className="pb-bar2">
          <button type="button" className="secondary" onClick={onCopy}>Copy rule</button>
          <button type="button" className="secondary" onClick={onDelete}>Delete rule</button>
        </div>
      )}
    </form>
  );
}
