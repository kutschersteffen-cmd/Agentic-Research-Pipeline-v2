import { useEffect, useRef, useState, type ChangeEvent, type ReactNode } from "react";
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
const BLANK = { number: 0, bool: true, text: "" };
const blankLeaf = (facts: Facts, fact = [...facts.keys()][0] ?? "attendance_pct"): Leaf => {
  const kind = facts.get(fact)?.type ?? "number";
  return { fact, op: OPS_BY_TYPE[kind][0], value: BLANK[kind as keyof typeof BLANK] };
};
const plainObject = (v: unknown): v is Record<string, unknown> => v != null && typeof v === "object" && !Array.isArray(v);

/** The text of an input that is typed into: kept here, so that what is typed (`DE, FR`, `-`, a space) stays as typed while
 * the parsed value goes up. `parse` answers undefined for text that is not a value yet (it is not sent). The text is
 * written again only when the value changes from outside. */
function useDraft<T>(value: T, parse: (text: string) => T | undefined, format: (v: T) => string) {
  const [text, setText] = useState(() => format(value));
  const sent = useRef(value);
  useEffect(() => {
    if (JSON.stringify(value) === JSON.stringify(sent.current)) return;
    sent.current = value;
    setText(format(value));
  }, [value, format]);
  const edit = (next: string, send: (v: T) => void) => {
    setText(next);
    const parsed = parse(next);
    if (parsed === undefined) return;
    sent.current = parsed;
    send(parsed);
  };
  return [text, edit] as const;
}

const textOf = (v: string | null | undefined) => v ?? "";
const keepText = (t: string) => t;
const parseCsv = (t: string) => fromCsv(t);
const parseNumber = (t: string) => (t.trim() !== "" && Number.isFinite(Number(t)) ? Number(t) : null); // an emptied field is no number: null, which a check refuses
const parseFacts = (t: string) => {
  try {
    const v: unknown = JSON.parse(t);
    return plainObject(v) ? v : undefined;
  } catch { return undefined; }
};
const formatFacts = (v: Record<string, unknown>) => JSON.stringify(v);
const formatNumber = (v: number | null | undefined) => String(v ?? "");
const formatValue = (v: unknown) => (Array.isArray(v) ? csv(v as string[]) : String(v ?? ""));

function TextInput({ label, value, onValue, id, hint }: { label: string; value: string | null | undefined; onValue: (v: string) => void; id?: string; hint?: string }) {
  const [text, edit] = useDraft(textOf(value), keepText, textOf);
  return <input id={id} aria-label={id ? undefined : label} placeholder={hint} value={text} onChange={(e) => edit(e.target.value, onValue)} />;
}

function ListInput({ id, value, onValue }: { id: string; value: string[] | undefined; onValue: (v: string[]) => void }) {
  const [text, edit] = useDraft(value ?? [], parseCsv, csv);
  return <input id={id} value={text} onChange={(e) => edit(e.target.value, onValue)} />;
}

type Facts = Map<string, FactEntry>;

function NumberValue({ value, onValue }: { value: number | null; onValue: (v: number | null) => void }) {
  const [text, edit] = useDraft<number | null>(value, parseNumber, formatNumber);
  return <input aria-label="Value" type="number" aria-invalid={parseNumber(text) === null} value={text} onChange={(e) => edit(e.target.value, onValue)} />;
}

function TextValue({ value, list, onValue }: { value: unknown; list: boolean; onValue: (v: string | string[]) => void }) {
  const [text, edit] = useDraft<unknown>(value, (t) => (list ? fromCsv(t) : t), formatValue);
  return <input aria-label="Value" type="text" value={text} onChange={(e) => edit(e.target.value, (v) => onValue(v as string | string[]))} />;
}

function LeafRow({ leaf, facts, params, onChange, onRemove }: { leaf: Leaf; facts: Facts; params: string[]; onChange: (l: Leaf) => void; onRemove: () => void }) {
  const kind = facts.get(leaf.fact)?.type ?? "number";
  const isParam = leaf.value != null && typeof leaf.value === "object" && !Array.isArray(leaf.value);
  const set = (patch: Partial<Leaf>) => onChange({ ...leaf, ...patch });
  const setFact = (fact: string) => onChange(blankLeaf(facts, fact));
  const setOp = (op: string) => {
    if (op === "is_not_true") return set({ op, value: undefined });
    const value = leaf.value ?? BLANK[kind as keyof typeof BLANK];
    if (op === "contains_any") return set({ op, value: Array.isArray(value) ? value : fromCsv(String(value)) });
    set({ op, value: Array.isArray(value) ? csv(value as string[]) : value });
  };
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
        <NumberValue value={leaf.value as number | null} onValue={(value) => set({ value })} />
      ) : (
        <TextValue value={leaf.value} list={leaf.op === "contains_any"} onValue={(value) => set({ value })} />
      ))}
      <button type="button" className="secondary" aria-label="Remove condition" onClick={onRemove}>Remove</button>
    </div>
  );
}

function GroupEditor({ group, facts, params, nested, onChange, onRemove }: { group: Group; facts: Facts; params: string[]; nested: boolean; onChange: (g: Group) => void; onRemove?: () => void }) {
  const list = members(group);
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
        <button type="button" className="secondary" onClick={() => setList([...list, blankLeaf(facts)])}>Add condition</button>
        {!nested && !list.some(isGroup) && <button type="button" className="secondary" onClick={() => setList([...list, { any: [blankLeaf(facts)] }])}>Add group</button>}
        {onRemove && <button type="button" className="secondary" onClick={onRemove}>Remove group</button>}
      </div>
    </div>
  );
}

type ConditionEditorProps = { label: string; value: Condition | null | undefined; facts: Facts; params: string[]; onChange: (c: Condition | null) => void };

function ConditionEditor({ label, value, facts, params, onChange }: ConditionEditorProps) {
  return (
    <section aria-label={label} className="pb-cond">
      <h4>{label}</h4>
      {!value ? (
        <p className="muted">{label === "Applies when" ? "Always" : "Always fires"} <button type="button" className="secondary" onClick={() => onChange({ all: [blankLeaf(facts)] })}>Add condition</button></p>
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

const TEST_OUTCOMES = ["fired", "passed", "missing", "not_applicable", "skipped"];

type TestRowProps = { test: RuleTest; result: RulesCheck["tests"][number] | undefined; onChange: (t: RuleTest) => void; onRemove: () => void };

/** One test of a rule: a name, the outcome it expects and the facts, market, sector and roles it is run with. */
function TestRow({ test, result, onChange, onRemove }: TestRowProps) {
  const [facts, editFacts] = useDraft(test.facts, parseFacts, formatFacts);
  const [roles, editRoles] = useDraft(test.roles ?? [], parseCsv, csv);
  const [bad, setBad] = useState(false);
  const set = (patch: Partial<RuleTest>) => onChange({ ...test, ...patch });
  const optional = (key: "market" | "sector") => (value: string) => set({ [key]: value || undefined });
  return (
    <li className="pb-test">
      <TextInput label="Test name" value={test.name} onValue={(name) => set({ name })} />
      <select aria-label="Expected outcome" value={test.expect} onChange={(e) => set({ expect: e.target.value })}>
        {TEST_OUTCOMES.map((o) => <option key={o} value={o}>{o.replaceAll("_", " ")}</option>)}
      </select>
      <input aria-label="Test facts (JSON)" aria-invalid={bad} value={facts}
        onChange={(e) => { editFacts(e.target.value, (f) => set({ facts: f })); setBad(parseFacts(e.target.value) === undefined); }} />
      <TextInput label="Test market" hint="Market, e.g. DE" value={test.market} onValue={optional("market")} />
      <TextInput label="Test sector" hint="Sector" value={test.sector} onValue={optional("sector")} />
      <input aria-label="Test roles" placeholder="Roles, e.g. board_chair" value={roles} onChange={(e) => editRoles(e.target.value, (r) => set({ roles: r.length > 0 ? r : undefined }))} />
      {result && <span className={result.ok ? "pb-checked" : "error-text"}>{result.ok ? "ok" : `got ${result.got}`}</span>}
      <button type="button" className="secondary" aria-label="Remove test" onClick={onRemove}>Remove</button>
    </li>
  );
}

/** The id of a rule. A free id is taken as it is typed (a tap on "Copy rule" may come without the field being left); an id another rule
 * has is refused with a message and not taken, and the rule goes back to the id it had when the field got the focus, so typing through
 * another rule's id cannot merge the two or leave a cut-off id behind. */
function RuleId({ id, taken, onRename }: { id: string; taken: Set<string>; onRename: (id: string) => void }) {
  const [text, setText] = useState(id);
  const atFocus = useRef(id);
  const focused = useRef(false);
  const sent = useRef<string | null>(null); // the id this field itself last asked for
  // The text follows the id of the rule, except while the field is being typed in and the id is the one it asked for itself.
  useEffect(() => { if (!focused.current || id !== sent.current) { setText(id); atFocus.current = id; sent.current = null; } }, [id]);
  const next = text.trim();
  const error = next === id ? "" : !next ? "A rule needs an id." : taken.has(next) ? `A rule with the id ${next} exists already.` : "";
  const type = (value: string) => {
    setText(value);
    const typed = value.trim();
    if (typed && typed !== id && !taken.has(typed)) { sent.current = typed; onRename(typed); }
    else if (taken.has(typed) && id !== atFocus.current) { sent.current = atFocus.current; onRename(atFocus.current); }
  };
  return (
    <div className="pb-field"><label htmlFor="rf-id">Rule id</label>
      <input id="rf-id" value={text} aria-invalid={error !== ""} onFocus={() => { atFocus.current = id; focused.current = true; }}
        onChange={(e) => type(e.target.value)} onBlur={() => { focused.current = false; setText(id); }} />
      {error && <p className="error-text" role="alert">{error}</p>}
    </div>
  );
}

export type RuleFormProps = {
  rule: Rule; position: Position | undefined; positions: Position[]; facts: Facts; tests: RuleTest[]; check: RulesCheck | null; canEdit: boolean;
  takenIds: Set<string>; onRule: (patch: Partial<Rule>) => void; onTests: (tests: RuleTest[]) => void; onRun: () => void; running: boolean;
  onCopy?: () => void; onDelete?: () => void; // a rule that is not in the version yet has neither
};

function Field({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return <div className="pb-field"><label htmlFor={id}>{label}</label>{children}</div>;
}

function Select({ id, value, options, onValue }: { id: string; value: string; options: readonly string[]; onValue: (v: string) => void }) {
  return <select id={id} value={value} onChange={(e) => onValue(e.target.value)}>{options.map((o) => <option key={o} value={o}>{o}</option>)}</select>;
}

function Rationale({ value, onValue }: { value: string | undefined; onValue: (v: string) => void }) {
  const [text, edit] = useDraft(textOf(value), keepText, textOf);
  return <textarea id="rf-why" value={text} onChange={(e) => edit(e.target.value, onValue)} />;
}

const newTestName = (own: RuleTest[]): string => {
  const have = new Set(own.map((t) => t.name));
  let name = "new test";
  for (let n = 2; have.has(name); n++) name = `new test ${n}`;
  return name;
};

/** One rule as a form (read-only for viewers): scope, conditions, result and its tests. */
export function RuleForm({ rule, position, positions, facts, tests, check, canEdit, takenIds, onRule, onTests, onRun, running, onCopy, onDelete }: RuleFormProps) {
  const params = paramNames(position?.parameters ?? {});
  const results = (check?.tests ?? []).filter((t) => t.rule_id === rule.rule_id); // in the order of the tests; a check is dropped when anything is edited
  const passed = results.filter((t) => t.ok).length;
  const own = tests.filter((t) => t.rule_id === rule.rule_id);
  const setTest = (t: RuleTest, next: RuleTest | null) => onTests(tests.flatMap((x) => (x === t ? (next ? [next] : []) : [x])));
  const date = (key: "valid_from" | "valid_to") => (e: ChangeEvent<HTMLInputElement>) => onRule({ [key]: e.target.value || null });
  return (
    <form className="pb-ruleform" onSubmit={(e) => e.preventDefault()}>
      <fieldset disabled={!canEdit}>
        <RuleId id={rule.rule_id} taken={takenIds} onRename={(id) => onRule({ rule_id: id })} />
        <Field id="rf-issue" label="Position"><Select id="rf-issue" value={rule.issue_id} options={positions.map((p) => p.issue_id)} onValue={(issue_id) => onRule({ issue_id })} /></Field>
        <Field id="rf-level" label="Level">
          <Select id="rf-level" value={rule.level} options={LEVELS} onValue={(level) => onRule({ level, result: level === "exception" ? null : (rule.result ?? "against") })} />
        </Field>
        <Checks name="Kinds" options={KINDS} value={rule.kinds} onChange={(kinds) => onRule({ kinds })} />
        <Checks name="Roles" options={ROLES} value={rule.roles} onChange={(roles) => onRule({ roles })} />
        <Field id="rf-markets" label="Markets (ISO codes or EU)"><ListInput id="rf-markets" value={rule.markets} onValue={(markets) => onRule({ markets })} /></Field>
        <Field id="rf-sectors" label="Sectors"><ListInput id="rf-sectors" value={rule.sectors} onValue={(sectors) => onRule({ sectors })} /></Field>
        <Field id="rf-from" label="Valid from"><input id="rf-from" type="date" value={rule.valid_from ?? ""} onChange={date("valid_from")} /></Field>
        <Field id="rf-to" label="Valid to"><input id="rf-to" type="date" value={rule.valid_to ?? ""} onChange={date("valid_to")} /></Field>
        <ConditionEditor label="Applies when" value={rule.when} facts={facts} params={params} onChange={(when) => onRule({ when })} />
        <ConditionEditor label="Fires when" value={rule.fires_if} facts={facts} params={params} onChange={(fires_if) => onRule({ fires_if })} />
        {rule.level !== "exception" && (
          <Field id="rf-result" label="Result"><Select id="rf-result" value={rule.result ?? "against"} options={RESULTS} onValue={(result) => onRule({ result })} /></Field>
        )}
        <Field id="rf-missing" label="On missing"><Select id="rf-missing" value={rule.on_missing ?? "refer"} options={ON_MISSING} onValue={(on_missing) => onRule({ on_missing })} /></Field>
        {rule.level === "exception" && <Field id="rf-over" label="Overrides (rule ids)"><ListInput id="rf-over" value={rule.overrides} onValue={(overrides) => onRule({ overrides })} /></Field>}
        <Field id="rf-why" label="Rationale"><Rationale value={rule.rationale} onValue={(rationale) => onRule({ rationale })} /></Field>
      </fieldset>
      <section aria-label="Tests">
        <h4>Tests</h4>
        <ul className="pb-tests">
          {own.map((t, i) => <TestRow key={`${rule.rule_id}-${i}`} test={t} result={results[i]} onChange={(n) => setTest(t, n)} onRemove={() => setTest(t, null)} />)}
        </ul>
        <div className="pb-bar2">
          {canEdit && <button type="button" className="secondary" onClick={() => onTests([...tests, { rule_id: rule.rule_id, name: newTestName(own), facts: {}, expect: "passed" }])}>Add test</button>}
          <button type="button" disabled={!canEdit || running} aria-busy={running} onClick={onRun}>Run tests</button>
          {check && results.length > 0 && <span role="status">{passed} of {results.length} tests pass</span>}
        </div>
        {check && check.errors.length > 0 && <ul className="error-text" role="alert">{check.errors.map((e) => <li key={e}>{e}</li>)}</ul>}
        {check?.untested.filter((u) => u.rule_id === rule.rule_id).map((u) => <p key={u.rule_id} className="muted">Needs a test for: {u.needs.join(", ")}</p>)}
      </section>
      {canEdit && onDelete && (
        <div className="pb-bar2">
          <button type="button" className="secondary" onClick={onCopy}>Copy rule</button>
          <button type="button" className="secondary" onClick={onDelete}>Delete rule</button>
        </div>
      )}
    </form>
  );
}
