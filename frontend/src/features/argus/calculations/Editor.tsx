import "../../transition/workbench/workbench.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FormulaText } from "../../transition/workbench/FormulaText";
import { inFormula, listName, readable } from "../../transition/workbench/formulaForm";
import { ProposedTag } from "../../../components/ProposedTag";
import { LoadError } from "../../../components/LoadError";
import { HoldButton } from "../../../components/ui/HoldButton";
import { Select } from "../../../components/ui/Select";
import {
  MAX_WAYS, anyText, whenStepEnds, calcApi, calcHref, calcKeys, calcListQuery, calcQuery, sameBody, unknownName, valueText, yearOf, type CalcResult, type CalculationBody,
} from "../../../lib/argusCalculations";
import { projectApi, projectHref, projectKeys } from "../../../lib/argusProjects";
import { errorDetail } from "../../../lib/barrier";
import { useDebounced } from "../../../lib/useDebounced";
import type { Problem } from "../../transition/workbench/formulaForm";
import type { Project } from "../../../types";
import { AddField } from "./AddField";
import { CompanyTable } from "./CompanyTable";
import { useCompanyPanel } from "./CompanyPanel";
import { useProjectFields } from "./useProjectFields";
import { useCanEdit } from "../projects/useCanEdit";
import { useListSearch } from "../../../lib/useListSearch";
import { useShowPanel } from "../../../lib/contextPanel";

const LAST_YEAR = new Date().getFullYear() - 1; // the year to try in while the project has no values
const EMPTY: CalculationBody = { ways: [""], scope: null, group: null };
const FUNCTIONS: [call: string, meaning: string][] = [
  ["+ - * / ^ ( )", "arithmetic, with a check of the units"],
  ["= != < <= > >= and or not", "a condition, such as [A] > 25 or [B] = \"Germany\""],
  ["Total = [A] + [B]", "a named step, used as [Total] in the next line"],
  ["sum_found([A], [B])", "adds what was found"],
  ["value_in([A], [Base year])", "the value of A in another year"],
  ["year_before([A])", "the value one year earlier"],
  ["total([A])", "adds all rows of a field, such as segments"],
  ["abs(a)", "a without its sign"],
  ["if(condition, a, b)", "a when the condition is true, else b"],
  ["at_least(2, a, b, c)", "in a condition: at least 2 of these are true"],
  ["min(a, b)", "the smallest number"],
  ["max(a, b)", "the largest number"],
  ['contains([Field], "word")', "in a condition: the text holds the word, or one of several words"],
  ["year([Date field])", 'the year of a date; write a date as "2030-12-31"'],
  ['lookup("Table", [Field])', "the value of a reference table for this key; lookup(\"Limit\") for a single value"],
  ["shares([Parts], [Group], [Total])", "the share of each group in the total; the whole last line"],
];
/** The choices a person typed, one per line, without the empty lines. */
const choicesOf = (text: string) => text.split("\n").map((c) => c.trim()).filter(Boolean);
const wayLabel = (i: number, n: number) => (n === 1 ? "Formula" : i === 0 ? "Way 1" : `Way ${i + 1}, used when way ${i} lacks an input`);
const asProblem = (e: { message: string; start: number; end: number } | null): Problem | null => (e ? { part: "formula", message: e.message, start: e.start, end: e.end, unknown: null } : null);

/** What a key of `distinguish` asks, in words, and the answer read when none is chosen. */
const FIGURE_KEYS: Record<string, string> = { level: "level", net: "gross or net", gas: "gas", s2: "Scope 2 method", share: "share counted", timing: "timing", effect: "effect", span: "period" };
const DEFAULTS: Record<string, string> = { level: "group", net: "gross" };

/** A choice map with `key` set to `value`, or without it when the value is empty; undefined when nothing is left. */
const withKey = (map: Record<string, string> | null | undefined, key: string, value: string) => {
  const next = Object.fromEntries(Object.entries({ ...map, [key]: value }).filter(([, v]) => v));
  return Object.keys(next).length ? next : undefined;
};

/** `#/argus/projects/<id>/calculations/<calculation id>[/<company id>]`: the formula, what it gives for every company, and one company's page. */
export function Editor({ project, calculationId, companyId, search }: { project: Project; calculationId: string; companyId: string | null; search: string }) {
  const id = project.project_id;
  const canEdit = useCanEdit();
  const queryClient = useQueryClient();
  const companies = project.universe.length;
  const calc = useQuery(calcQuery(id, calculationId));
  const list = useQuery(calcListQuery(id));
  // Only for the company names, under a key of its own: the Results page's copy of the same answer is not the editor's to refresh.
  const names = useQuery({ queryKey: [...calcKeys.all(id), "names"], queryFn: () => projectApi.results(id), staleTime: 60_000 });
  const { fields, objectTypes: typeNames } = useProjectFields(project);
  const defs = useMemo(() => fields.map((f) => f.field), [fields]);

  const view = calc.data;
  const saved = view?.draft ?? view?.released ?? EMPTY;
  const [edit, setEdit] = useState<CalculationBody | null>(null); // what is typed and not yet saved; null: what is saved
  const body = edit ?? saved;
  const change = (next: CalculationBody) => setEdit(sameBody(next, saved) ? null : next);
  const setWay = (i: number, text: string) => change({ ...body, ways: body.ways.map((w, j) => (j === i ? text : w)) });
  const asked = useDebounced(body, 400);
  const [scopeOpen, setScopeOpen] = useState<boolean | null>(null); // null: open while a scope, a group list or `shares` is in use; a person's own choice wins
  const [choiceText, setChoiceText] = useState<string | null>(null); // the choices as typed, with their empty lines; the body holds the others
  const objectFields = defs.filter((f) => f.object_type && body.ways.some((w) => w.toLowerCase().includes(inFormula(f, defs).toLowerCase())));
  const answerKeys = [...new Set(objectFields.flatMap((f) => Object.keys(f.distinguish ?? {})))];
  const objectTypes = [...new Set(objectFields.map((f) => f.object_type!))];
  const withNames = (type: string) => [...new Set(rows.flatMap((r) => r.objects?.filter((o) => o.type_id === type).flatMap((o) => o.options) ?? []))].sort();
  const groupIncomplete = !!body.group && body.group.choices.length < 2;
  const checking = edit !== null && !sameBody(asked, body); // the 400 ms before the typed text is checked

  const years = view?.years ?? [];
  const year = yearOf(search) ?? list.data?.year ?? (years.length ? Math.max(...years) : LAST_YEAR);
  const tried = useQuery({
    queryKey: [...calcKeys.tries(id, calculationId), year, JSON.stringify(asked)],
    queryFn: () => calcApi.tryOut(id, calculationId, asked.group && asked.group.choices.length < 2 ? { ...asked, group: null } : asked, year),
    enabled: canEdit && !!view, placeholderData: keepPreviousData,
  });
  const stored = useQuery({ queryKey: [...calcKeys.one(id, calculationId), "results", year], queryFn: () => calcApi.results(id, calculationId, year), enabled: !canEdit && !!view });
  const rows: CalcResult[] = (canEdit ? tried.data?.rows : stored.data?.rows) ?? [];
  const nameOf = useMemo(() => new Map((names.data?.rows ?? []).map((r) => [r.company_id, r.name])), [names.data]);
  const { shown, search: find } = useListSearch(rows, (r) => nameOf.get(r.company_id) ?? r.company_id, "Search companies");

  const released = view?.released ?? null;
  const differs = !!released && !sameBody(body, released);
  const version = Math.max(0, ...(view?.versions ?? []).map((v) => v.version));
  const errors = canEdit ? tried.data?.errors ?? [] : [];
  const worksFor = tried.data?.works_for ?? [];
  const broken = errors.some((e) => e !== null) || body.ways.every((w) => !w.trim()) || groupIncomplete || checking;
  const unsaved = edit !== null;

  /** The calculation is read again: the answer of a write has no coverage of the inputs. Typed text stays until the new copy is in. */
  const put = async () => {
    await queryClient.invalidateQueries({ queryKey: calcQuery(id, calculationId).queryKey, exact: true });
    void queryClient.invalidateQueries({ queryKey: [...calcKeys.all(id), "list"] });
    setEdit(null);
    setChoiceText(null);
  };
  const save = useMutation({ mutationFn: () => calcApi.saveDraft(id, calculationId, view!.rev, body), onSuccess: put, onError: () => void queryClient.invalidateQueries({ queryKey: calcKeys.one(id, calculationId), exact: true }) });
  const release = useMutation({
    mutationFn: async () => calcApi.release(id, calculationId, unsaved ? (await calcApi.saveDraft(id, calculationId, view!.rev, body)).rev : view!.rev),
    onSuccess: async () => { await put(); void queryClient.invalidateQueries({ queryKey: projectKeys.one(id) }); whenStepEnds(queryClient, id); },
    onError: () => void queryClient.invalidateQueries({ queryKey: calcKeys.one(id, calculationId), exact: true }),
  });
  // After a conflict the draft on the server is the other person's: `Discard changes` then drops only what this person typed.
  const conflict = [save, release].some((m) => m.isError && /Someone else/.test(errorDetail(m.error)));
  const discard = useMutation({
    mutationFn: async () => (view!.draft && !(conflict && unsaved) ? calcApi.saveDraft(id, calculationId, view!.rev, null) : view!),
    onSuccess: async () => { save.reset(); release.reset(); await put(); },
  });

  // `Use it` or `Discard` on the agent's suggestion
  const suggest = useMutation({
    mutationFn: (take: boolean) => calcApi.suggestion(id, calculationId, view!.rev, take),
    onSuccess: async (_, take) => { // `Discard` leaves what the person typed; `Use it` replaces it
      if (take) return put();
      await queryClient.invalidateQueries({ queryKey: calcQuery(id, calculationId).queryKey, exact: true });
      void queryClient.invalidateQueries({ queryKey: [...calcKeys.all(id), "list"] });
    },
    onError: () => void queryClient.invalidateQueries({ queryKey: calcKeys.one(id, calculationId), exact: true }) });

  // `Write the formula`
  const [say, setSay] = useState("");
  const [proposal, setProposal] = useState<string | null>(null);
  const draft = useMutation({ mutationFn: () => calcApi.draftFormula(id, calculationId, say), onSuccess: (d) => setProposal(d.ways[0] ?? null) });
  const write = () => { if (say.trim() && !draft.isPending) { setProposal(null); draft.mutate(); } };

  // `Insert a field` goes into the way that had the focus last
  const wayList = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState(0);
  const insert = (fieldId: string) => {
    const f = defs.find((d) => d.field_id === fieldId);
    const at = Math.min(active, body.ways.length - 1);
    const area = wayList.current?.querySelectorAll("textarea")[at];
    if (!f || !area) return;
    area.setRangeText(inFormula(f, defs), area.selectionStart, area.selectionEnd, "end");
    setWay(at, area.value);
    area.focus();
  };

  const [adding, setAdding] = useState<string | null>(null); // the name a formula asked for, or "" for a field of its own
  const ways = body.ways.length;
  const rowOf = rows.find((r) => r.company_id === companyId) ?? null;
  const showPanel = useShowPanel();
  // After the address changed: the shell closes a panel a page opened when the route changes, so the pick cannot open it itself.
  useEffect(() => { if (companyId) showPanel(); }, [companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  useCompanyPanel({ project, calc: view, companyId, name: companyId ? nameOf.get(companyId) ?? companyId : null, year, result: rowOf, ways, title: `${view?.name ?? ""}, ${year}`, canEdit });

  if (calc.isError) return <LoadError what="The calculation" error={calc.error} />;
  if (!view) return <p className="muted loading" role="status">Loading…</p>;

  const was = (r: CalcResult): string | null => {
    if (!differs || r.parts) return null;
    const before = anyText(r.released_value, r.unit);
    return before !== valueText(r) ? before : null;
  };
  const yearHref = (y: number) => calcHref(id, calculationId, companyId ?? undefined, y);

  return (
    <div className="aprj-body calc">
      <p><a href={calcHref(id)}>All calculations</a></p>
      <div className="page-sub">
        <div>
          <h2 className="calc-title">{view.name}{view.unit && <small className="muted"> in {view.unit}</small>}</h2>
          <p className="page-what" role="status">{!released || differs || view.draft ? `Draft of version ${version + 1}` : `Released, version ${version}`}</p>
        </div>
        {canEdit && (
          <div className="scr-actions">
            {released && (unsaved || view.draft) && <button type="button" className="secondary" disabled={discard.isPending} onClick={() => discard.mutate()}>Discard changes</button>}
            <button type="button" className="secondary" disabled={!unsaved || groupIncomplete || save.isPending} aria-busy={save.isPending} onClick={() => save.mutate()}>Save draft</button>
            <HoldButton disabled={(!unsaved && !view.draft) || broken || release.isPending} aria-busy={release.isPending} onHold={() => release.mutate()}>Release</HoldButton>
          </div>
        )}
      </div>
      {[save, release, discard, suggest].map((m, i) => m.isError && <p key={i} className="error-text" role="alert">{errorDetail(m.error)}{m !== discard && m !== suggest && unsaved && /Someone else/.test(errorDetail(m.error)) && " The newest version is loaded and your text is kept; saving it now replaces what the other person saved, and Discard changes drops only your text."}</p>)}

      {view.suggestion && (
        <div className="calc-proposal" data-box="agent" role="group" aria-label="Suggestion from the agent">
          <ProposedTag>Proposed</ProposedTag>
          {view.suggestion.ways.map((w, i) => <pre key={i} className="mono">{w}</pre>)}
          {canEdit && (
            <div className="calc-row">
              <button type="button" disabled={suggest.isPending} onClick={() => suggest.mutate(true)}>{view.draft || unsaved ? "Replace my draft" : "Use it"}</button>
              <button type="button" className="secondary" disabled={suggest.isPending} onClick={() => suggest.mutate(false)}>Discard</button>
            </div>
          )}
        </div>
      )}

      {canEdit && (
        <div className="calc-say">
          <label className="field-label" htmlFor="calc-say">Say it in your own words</label>
          <div className="calc-row">
            <input id="calc-say" value={say} maxLength={1000} placeholder="Share of renewable energy in all energy used" onChange={(e) => setSay(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); write(); } }} />
            <button type="button" className="secondary" disabled={!say.trim() || draft.isPending} aria-busy={draft.isPending} onClick={write}>Write the formula</button>
          </div>
          {draft.isPending && <p className="muted" role="status">ARP writes the formula…</p>}
          {draft.isError && <p className="error-text" role="alert">{errorDetail(draft.error)}</p>}
          {proposal !== null && (
            <div className="calc-proposal" data-box="agent" role="group" aria-label="Proposed formula">
              <ProposedTag>Proposed</ProposedTag>
              <pre className="mono">{proposal}</pre>
              {body.ways[0]?.trim() && <p className="muted">It replaces {ways > 1 ? "way 1" : "your formula"}.</p>}
              <div className="calc-row">
                <button type="button" onClick={() => { change({ ...body, ways: [proposal, ...body.ways.slice(1)] }); setProposal(null); }}>Use it</button>
                <button type="button" className="secondary" onClick={() => setProposal(null)}>Dismiss</button>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="swb-form calc-ways" ref={wayList}>
        {body.ways.map((w, i) => {
          const error = errors[i] ?? null;
          const unknown = error && unknownName(error.message);
          return (
            <div key={i} className="calc-way" onFocus={() => setActive(i)}>
              {canEdit ? (
                <>
                  <FormulaText label={wayLabel(i, ways)} rows={Math.max(2, w.split("\n").length)} value={w} problem={asProblem(error)}
                    current={asked.ways[i] === w} fields={defs} placeholder="[Renewable energy] / [Total energy use] * 100" onChange={(text) => setWay(i, text)} onField={() => undefined} />
                  {unknown && <button type="button" className="secondary" onClick={() => setAdding(unknown)}>Add it to the extraction</button>}
                  {!error && tried.data && <p className="muted calc-works">Works for {worksFor[i] ?? 0} of {companies} companies.</p>}
                  {ways > 1 && <button type="button" className="link-button" onClick={() => change({ ...body, ways: body.ways.filter((_, j) => j !== i) })}>Remove {wayLabel(i, ways).split(",")[0].toLowerCase()}</button>}
                </>
              ) : (
                <><span className="swb-label">{wayLabel(i, ways)}</span><pre className="mono calc-read">{w}</pre></>
              )}
            </div>
          );
        })}
      </div>
      {canEdit && (
        <div className="calc-row">
          {ways < MAX_WAYS && <button type="button" className="secondary" onClick={() => change({ ...body, ways: [...body.ways, ""] })}>Add another way</button>}
          <Select name="Insert a field" value="" options={[{ value: "", label: "Insert a field", disabled: true }, ...readable(defs).map((f) => ({ value: f.field_id, label: listName(f, defs) }))]} onChange={insert} />
          <button type="button" className="secondary" onClick={() => setAdding("")}>Add a field</button>
        </div>
      )}
      <details className="calc-more">
        <summary>What a formula can do</summary>
        <ul className="swb-functions">{FUNCTIONS.map(([call, meaning]) => <li key={call}><span className="mono">{call}</span> <span className="muted">{meaning}</span></li>)}</ul>
      </details>
      <details className="calc-more" open={scopeOpen ?? (!!body.scope || !!body.group || objectFields.length > 0 || body.ways.some((w) => /shares\(/.test(w)))} onToggle={(e) => setScopeOpen(e.currentTarget.open)}>
        <summary>Scope and group list</summary>
        <div className="calc-form">
          <label className="field-label">Scope the inputs must cover
            <input value={body.scope ?? ""} maxLength={60} disabled={!canEdit} placeholder="For example Group" onChange={(e) => change({ ...body, scope: e.target.value || null })} />
          </label>
          <label className="field-label">Group list
            <input value={body.group?.name ?? ""} maxLength={60} disabled={!canEdit} placeholder="For example Industry"
              onChange={(e) => change({ ...body, group: e.target.value ? { name: e.target.value, choices: body.group?.choices ?? choicesOf(choiceText ?? "") } : null })} />
          </label>
          {body.group && (
            <label className="field-label">Choices of the group list, one per line
              <textarea rows={4} value={choiceText ?? body.group.choices.join("\n")} disabled={!canEdit}
                onChange={(e) => { setChoiceText(e.target.value); change({ ...body, group: { name: body.group!.name, choices: choicesOf(e.target.value) } }); }} />
            </label>
          )}
          {groupIncomplete && <p className="muted" role="status">A group list needs at least two choices.</p>}
          {answerKeys.map((key) => {
            const answers = [...new Set(objectFields.flatMap((f) => f.distinguish?.[key] ?? []))];
            const word = FIGURE_KEYS[key] ?? key;
            return (
              <label key={key} className="field-label">Which figures: {word}
                <Select name={`Which figures, ${word}`} value={body.figures?.[key] ?? ""} disabled={!canEdit}
                  options={[{ value: "", label: DEFAULTS[key] ? `Not chosen: ${DEFAULTS[key]}` : "Not chosen" }, ...answers.map((a) => ({ value: a, label: a }))]}
                  onChange={(a) => change({ ...body, figures: withKey(body.figures, key, a) })} />
              </label>
            );
          })}
          {objectTypes.map((type) => (
            <label key={type} className="field-label">Which object{objectTypes.length > 1 ? `: ${typeNames[type] ?? type}` : ""}
              <input value={body.objects?.[type] ?? ""} maxLength={200} disabled={!canEdit} list={`objects-${type}`} placeholder="Name as printed; empty: the only one there is"
                onChange={(e) => change({ ...body, objects: withKey(body.objects, type, e.target.value) })} />
              <datalist id={`objects-${type}`}>{withNames(type).map((n) => <option key={n} value={n} />)}</datalist>
            </label>
          ))}
        </div>
      </details>

      <section className="aprj-section" aria-labelledby="calc-inputs">
        <h3 id="calc-inputs" className="aprj-sub">Inputs the extraction reads</h3>
        <p className="muted">{view.inputs.length ? `${view.inputs.map((i) => `${i.name} (${i.companies_with_value} of ${companies})`).join(", ")}.` : "The fields of the formula appear here once the draft is saved."}</p>
      </section>

      <section className="aprj-section">
        <div className="page-sub calc-section-head">
          <h3 id="calc-companies" className="aprj-sub">Companies</h3>
          {(years.length > 1 || yearOf(search)) && (
            <label className="field-label calc-year">Year
              <select value={year} onChange={(e) => { window.location.hash = yearHref(Number(e.target.value)); }}>
                {[...new Set([...years, year])].sort((a, b) => b - a).map((y) => <option key={y} value={y}>{y}</option>)}
              </select>
            </label>
          )}
        </div>
        {canEdit && tried.isError && <LoadError what="The companies" error={tried.error} />}
        {find}
        {rows.length > 0 ? (
          <CompanyTable rows={shown} names={nameOf} ways={ways} chosen={companyId} was={was}
            pick={(company) => { if (company === companyId) showPanel(); else window.location.hash = calcHref(id, calculationId, company, yearOf(search)); }} />
        ) : (canEdit ? tried.isSuccess : stored.isSuccess) && <p className="scr-empty">This project has no companies yet. <a href={projectHref(id, "setup")}>Open Setup</a></p>}
      </section>
      {adding !== null && (
        <AddField project={project} name={adding} onClose={() => setAdding(null)}
          onAdded={() => { setAdding(null); void queryClient.invalidateQueries({ queryKey: calcKeys.tries(id, calculationId) }); }} />
      )}
    </div>
  );
}
