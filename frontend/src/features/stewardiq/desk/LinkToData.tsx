import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { detailOf } from "../../../lib/board";
import type { S } from "../../../types";
import { Switch } from "../voting/Switch";
import { BY_PERSON, editBody, EVERY, OPS, opsFor, RESULTS, ruleOf, typedLimit, valueText, type Expectation, type Fact, type Manual, type Rule } from "./standards";
import { standards, tryRule, useFacts, useStandardsChange } from "./standardsApi";
import { Icon } from "../../../components/Icon";
import { storing, lastError } from "../../../lib/storing";

const HITS_SHOWN = 8;
type FormProps = { expectation: Expectation; onDone: () => void };

const about = (f: Fact): string => [f.units.length > 1 ? f.units.join(" or ") : f.unit, f.companies === 1 ? "1 company" : `${f.companies} companies`].filter(Boolean).join(", ");

/** Finds a fact by its name; those with the most values stand first. */
function FactPick({ facts, onPick }: { facts: Fact[]; onPick: (fact: Fact) => void }) {
  const [typed, setTyped] = useState("");
  const words = typed.toLowerCase().split(/\s+/).filter(Boolean);
  const found = facts.filter((f) => words.every((w) => `${f.label} ${f.fact}`.toLowerCase().includes(w))).slice(0, HITS_SHOWN);
  return (
    <div className="dk-find">
      <label className="field-label">Fact<input type="search" autoFocus placeholder="Search facts" value={typed} onChange={(e) => setTyped(e.target.value)} /></label>
      <ul aria-label="Facts found">
        {found.map((f) => <li key={f.fact}><button type="button" onClick={() => onPick(f)}><span>{f.label}</span><small>{about(f)}</small></button></li>)}
        {found.length === 0 && <li className="muted" role="status">No fact matches.</li>}
      </ul>
    </div>
  );
}

type LimitProps = { fact: Fact; value: string; unit: string; onChange: (value: string) => void; onUnit: (unit: string) => void };

function Limit({ fact, value, unit, onChange, onUnit }: LimitProps) {
  if (fact.type === "yes_no") return <select aria-label="Limit" required value={value} onChange={(e) => onChange(e.target.value)}><option value="">Choose</option><option value="yes">Yes</option><option value="no">No</option></select>;
  return (
    <>
      <input aria-label="Limit" required type={fact.type === "number" ? "number" : "text"} step="any" value={value} onChange={(e) => onChange(e.target.value)} />
      {fact.units.length > 1
        ? <select className="dk-unit" aria-label="Unit" required value={unit} onChange={(e) => onUnit(e.target.value)}><option value="">Unit</option>{fact.units.map((u) => <option key={u}>{u}</option>)}</select>
        : fact.unit && <span>{fact.unit}</span>}
    </>
  );
}

function TriedOut({ tried }: { tried: S["Tried"] }) {
  if (tried.met === null || tried.met === undefined) return <p className="muted">You may not see holdings.</p>;
  const counts: [string, number][] = [["Met", tried.met], ["Not met", tried.not_met!], ["Not checked", tried.not_checked!]];
  return (
    <>
      <section>
        <h3>Result for {counts.reduce((sum, [, n]) => sum + n, 0).toLocaleString("en")} companies</h3>
        <dl className="dk-pairs dk-counts">{counts.map(([name, n]) => <div key={name}><dt>{name}</dt><dd>{n.toLocaleString("en")}</dd></div>)}</dl>
      </section>
      <section>
        <h3>Examples</h3>
        <dl className="dk-pairs dk-counts">{tried.examples!.map((e) => <div key={e.company_uuid}><dt>{e.name}</dt><dd>{RESULTS[e.result]}{e.value !== null && <small>{valueText(e.value, e.unit)}</small>}</dd></div>)}</dl>
      </section>
    </>
  );
}

/** `Fact and rule`: it can be saved once it was tried on our companies. */
function RuleForm({ expectation: e, facts, onDone }: FormProps & { facts: Fact[] }) {
  const [fact, setFact] = useState<Fact | null>(facts.find((f) => f.fact === e.rule?.fact) ?? null);
  const [op, setOp] = useState<Rule["op"]>(e.rule?.op ?? "at_least");
  const [limit, setLimit] = useState(typedLimit(e.rule));
  const [unit, setUnit] = useState(e.rule?.unit ?? "");
  const trying = useMutation({ mutationFn: (rule: Rule) => tryRule(rule, e.sectors) });
  const save = useStandardsChange();
  if (!fact) return <><FactPick facts={facts} onPick={(f) => { setFact(f); setOp(opsFor(f.type)[0]); setLimit(""); setUnit(""); }} /><div className="row-actions"><button type="button" className="secondary" onClick={onDone}>Cancel</button></div></>;
  const rule = ruleOf(fact, op, limit, unit || null);
  const change = (apply: () => void) => { apply(); trying.reset(); };
  const error = lastError(trying, save);
  return (
    <form className="co-form dk-form" onSubmit={(event) => { event.preventDefault(); if (rule) trying.mutate(rule); }}>
      <div className="dk-picked-fact"><span className="muted">Fact</span><b>{fact.label}</b><button type="button" className="link-button" onClick={() => change(() => setFact(null))}>Choose another</button></div>
      <div className="dk-condition">
        <label className="field-label">Met when<select value={op} onChange={(event) => change(() => setOp(event.target.value as Rule["op"]))}>{opsFor(fact.type).map((o) => <option key={o} value={o}>{OPS[o]}</option>)}</select></label>
        {op !== "exists" && <Limit fact={fact} value={limit} unit={unit} onChange={(value) => change(() => setLimit(value))} onUnit={(value) => change(() => setUnit(value))} />}
      </div>
      <p className="muted">Without a value{fact.units.length > 1 && ", or with one in another unit"}: Not checked. A person can record the result then.</p>
      <button type="submit" className="secondary" disabled={trying.isPending} aria-busy={trying.isPending}>Try it on our companies</button>
      {trying.data && <TriedOut tried={trying.data} />}
      {error && <p className="error-text" role="alert">{detailOf(error)}</p>}
      <div className="row-actions">
        <button type="button" className="btn-primary" disabled={!trying.data || !rule || save.isPending} aria-busy={save.isPending}
          onClick={() => save.mutate(() => storing(() => standards.edit(e.id, editBody(e, { rule, manual: null }))), { onSuccess: onDone })}><Icon name="Save" />Save</button>
        <button type="button" className="secondary" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}

function ManualForm({ expectation: e, onDone }: FormProps) {
  const [who, setWho] = useState(e.manual?.who ?? "Lead of the engagement");
  const [every, setEvery] = useState<Manual["every"]>(e.manual?.every ?? "year");
  const save = useStandardsChange();
  return (
    <form className="co-form dk-form" onSubmit={(event) => { event.preventDefault(); save.mutate(() => storing(() => standards.edit(e.id, editBody(e, { rule: null, manual: { who, every } }))), { onSuccess: onDone }); }}>
      <label className="field-label">Who<input required value={who} onChange={(event) => setWho(event.target.value)} /></label>
      <label className="field-label">How often<select value={every} onChange={(event) => setEvery(event.target.value as Manual["every"])}>{Object.entries(EVERY).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
      {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
      <div className="row-actions">
        <button type="submit" className="btn-primary" disabled={save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button>
        <button type="button" className="secondary" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}

/** How an expectation is checked: by a published fact with a limit, or by a person. */
export function LinkToData({ expectation, onDone }: FormProps) {
  const [how, setHow] = useState<"rule" | "manual">(expectation.manual ? "manual" : "rule");
  const facts = useFacts();
  return (
    <>
      <Switch label="How it is checked" options={{ rule: "Fact and rule", manual: BY_PERSON }} value={how} onChange={setHow} />
      <h3>{expectation.text}</h3>
      {how === "manual" && <ManualForm expectation={expectation} onDone={onDone} />}
      {how === "rule" && facts.data && <RuleForm expectation={expectation} facts={facts.data} onDone={onDone} />}
      {how === "rule" && facts.isPending && <p className="muted loading" role="status">Loading…</p>}
      {how === "rule" && facts.isError && <p className="error-text" role="alert">{detailOf(facts.error)}</p>}
    </>
  );
}
