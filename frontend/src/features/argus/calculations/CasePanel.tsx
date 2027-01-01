import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Select } from "../../../components/ui/Select";
import { anyText, calcApi, calcKeys, numberText, stateText, valueText, type CalcInput, type CalcResult } from "../../../lib/argusCalculations";
import { errorDetail } from "../../../lib/barrier";
import { useDebounced } from "../../../lib/useDebounced";
import type { Project, S } from "../../../types";
import { CaseNotice } from "./CaseNotice";
import { InputRow } from "./CaseInputs";
import { State } from "./CompanyTable";
import { bodyOf, formOf, keyOf, objectsFor, partsFor, usable, type Change, type Form } from "./caseForm";
import { useProjectFields } from "./useProjectFields";

const NOT_ASSIGNED = "Not assigned";
const CHANGED_AFTER = " changed after the case was approved.";
const LEAVE_OUT = "Leave out";
const without = <T,>(o: Record<string, T>, key: string) => Object.fromEntries(Object.entries(o).filter(([k]) => k !== key));
const worth = (r: Pick<CalcResult, "value" | "unit" | "parts">) => valueText(r) || "no value";

export type Args = { project: Project; calc: S["CalculationView"] | undefined; companyId: string | null; name: string | null; year: number; result: CalcResult | null; ways: number; title: string; canEdit: boolean };

/** One company's page in the right panel: its value, how it was worked out, and its case: what a person changes for this company only. */
export function CasePanel({ project, calc, companyId, name, year, result, ways, canEdit }: Required<Omit<Args, "title" | "calc" | "companyId" | "name" | "result">> & { calc: S["CalculationView"]; companyId: string; name: string; result: CalcResult }) {
  const id = project.project_id, calculationId = calc.calculation_id, released = calc.released;
  const queryClient = useQueryClient();
  const mine = calcKeys.company(id, calculationId, companyId);
  const cases = useQuery({ queryKey: [...mine, "cases"], queryFn: () => calcApi.cases(id, calculationId, companyId), staleTime: 0 });
  const { fields } = useProjectFields(project);
  const stored = useQuery({ queryKey: [...mine, "values"], queryFn: () => calcApi.values(id, calculationId, companyId), enabled: canEdit && !!released, staleTime: 0 });
  const here = cases.data?.cases.filter((c) => c.year === year) ?? [];
  const approved = here.find((c) => c.state === "approved"), proposed = here.find((c) => c.state === "proposed"), suggested = here.find((c) => c.state === "suggested");
  // The document and page of each input come from the run, so only this company's row asks for them.
  const sourced = useQuery({ queryKey: [...mine, "sources", year], queryFn: () => calcApi.results(id, calculationId, year, companyId), staleTime: 0 });
  const sourceOf = (i: CalcInput) => sourced.data?.rows.find((r) => r.company_id === companyId)?.inputs.find((s) => s.field_id === i.field_id && s.year === i.year && s.part === i.part);
  const [touched, setTouched] = useState<Form | null>(null); // null: nothing changed, the approved case (if any) is the starting point
  const form = touched ?? { ...formOf(approved?.body), parts: partsFor(cases.data?.cases ?? [], year), objects: objectsFor(cases.data?.cases ?? [], year) }; // the choices that count in this year, also those of another year
  const [open, setOpen] = useState<string | null>(null); // the input whose `Change` is open
  const [reason, setReason] = useState("");
  const change = (patch: Partial<Form>) => setTouched({ ...form, ...patch });
  const setValue = (key: string, next: Change | null) => change({ values: next ? { ...form.values, [key]: next } : without(form.values, key) });

  const group = released?.group ?? null;
  const choices = (result.objects ?? []).filter((o) => o.options.length > 0);
  const parts = [...new Set(result.inputs.flatMap((i) => (i.part ? [i.part] : [])))];
  const ready = canEdit && !!released && touched !== null && usable(form);
  const typed = bodyOf(form), body = useDebounced(typed, 400);
  const settled = JSON.stringify(body) === JSON.stringify(typed); // the preview waits until the typing has paused
  const preview = useQuery({
    queryKey: [...mine, "preview", year, JSON.stringify(body)], queryFn: () => calcApi.tryOut(id, calculationId, released!, year, { company_id: companyId, body }),
    enabled: ready && settled, placeholderData: keepPreviousData,
  });
  const own = ready ? preview.data?.rows.find((r) => r.company_id === companyId) : undefined;
  const save = useMutation({
    mutationFn: () => calcApi.saveCase(id, calculationId, companyId, year, bodyOf(form), reason.trim()),
    onSuccess: async () => { setTouched(null); setReason(""); setOpen(null); await queryClient.invalidateQueries({ queryKey: calcKeys.all(id) }); },
  });
  // The check shown is the first one the case does not accept; once something is changed it is the preview's, and while that loads there is none.
  const shown = touched !== null && ready ? own : result;
  const view = shown && (shown.state === "check" || result.state === "check") ? shown : result; // the state line follows the preview only where a check stands: it is the same row as the check below it
  const check = shown?.state === "check" && shown.reason && !form.accepted.includes(shown.reason) ? shown.reason : null;
  const changedAfter = !!check && check.endsWith(CHANGED_AFTER); // settled by saving the case again, never accepted
  const accept = canEdit && check && !changedAfter ? check : null;
  const resave = canEdit && !!released && !touched && changedAfter && usable(form); // the case is unchanged, saving it with a reason settles the check
  const mayHave = ready || resave;
  const before = (own ?? result).released_value;

  return (
    <div className="calc-panel">
      <p className="calc-big">{worth(result)}</p>
      {result.parts && <ul className="calc-lines">{result.parts.map((p) => <li key={p.name}><span>{p.name}</span><b>{numberText(p.share, "%")}</b></li>)}</ul>}
      {result.worked && <p className="calc-work mono">{result.worked}</p>}
      <p><State r={view} ways={ways} /></p>
      {view.state !== "calculated" && view.reason && stateText(view, ways) !== view.reason && <p className="muted">{view.reason}</p>}
      {accept && <div><button type="button" className="secondary" onClick={() => change({ accepted: [...form.accepted, accept] })}>Use it with this note</button></div>}
      {canEdit && form.accepted.map((text) => (
        <p key={text} className="muted">Accepted: {text} <button type="button" className="link-button" onClick={() => change({ accepted: form.accepted.filter((t) => t !== text) })}>Undo</button></p>
      ))}
      {suggested && <CaseNotice projectId={id} calculationId={calculationId} c={suggested} canEdit={canEdit} />}
      {proposed && <CaseNotice projectId={id} calculationId={calculationId} c={proposed} canEdit={canEdit} />}
      {approved && <CaseNotice projectId={id} calculationId={calculationId} c={approved} canEdit={canEdit} />}

      <h3 className="aprj-sub">Inputs</h3>
      {result.inputs.some((i) => !i.part) ? (
        <ul className="calc-inputs">
          {result.inputs.filter((i) => !i.part).map((i) => {
            const key = keyOf(i, year);
            const field = fields.find((f) => f.field.field_id === i.field_id)?.field;
            return <InputRow key={key} i={i} source={sourceOf(i)} change={form.values[key]} open={open === key} canChange={canEdit && !!released}
              choosing={!!field?.object_type && choices.some((o) => o.type_id === field.object_type && !o.chosen)}
              field={field} fieldUnit={field?.unit ?? (field?.data_type === "percentage" ? "%" : null)}
              others={stored.data?.fields.find((f) => f.field_id === i.field_id && f.year === i.year)?.values ?? []}
              onOpen={(on) => setOpen(on ? key : null)} onChange={(next) => setValue(key, next)} />;
          })}
        </ul>
      ) : <p className="muted">{parts.length ? "The value is made from the parts below." : "No input was found."}</p>}
      {!!result.tables?.length && (
        <ul className="calc-inputs" aria-label="From reference tables">
          {result.tables.map((t) => (
            <li key={`${t.table}/${t.key}`} className="calc-input">
              <div><span>{t.key ? `${t.table} for ${t.key}` : t.table}</span><span className="mono">{[t.value, t.unit].filter((x) => x !== null).join(" ")}</span></div>
              <div className="muted">Reference table, version {t.version}</div>
              <div className="muted">{t.source}</div>
            </li>
          ))}
        </ul>
      )}

      {parts.length > 0 && (
        <>
          <h3 className="aprj-sub">Parts{group ? ` by ${group.name}` : ""}</h3>
          <ul className="calc-parts">
            {result.inputs.filter((i) => i.part).map((i) => (
              <li key={i.part!} className="calc-part">
                <span>{i.part}</span><span className="mono">{typeof i.value === "number" ? numberText(i.value, i.unit) : ""}</span>
                {group && canEdit && (
                  <Select name={i.part!} value={form.parts[i.part!] ?? ""} onChange={(choice) => change({ parts: { ...form.parts, [i.part!]: choice } })}
                    options={[{ value: "", label: "Not chosen", disabled: true }, ...group.choices.map((c) => ({ value: c, label: c })), { value: NOT_ASSIGNED, label: NOT_ASSIGNED }, { value: LEAVE_OUT, label: LEAVE_OUT }]} />
                )}
                {(!canEdit || !group) && form.parts[i.part!] && <span className="muted">{form.parts[i.part!]}</span>}
              </li>
            ))}
          </ul>
        </>
      )}

      {choices.length > 0 && (
        <>
          <h3 className="aprj-sub">Which object</h3>
          <ul className="calc-parts">
            {choices.map((o) => (
              <li key={o.type_id} className="calc-part">
                <span>{o.name}</span>
                {canEdit ? (
                  <Select name={choices.length > 1 ? `Which object, ${o.name}` : "Which object"} value={form.objects[o.type_id] ?? o.chosen ?? ""}
                    onChange={(name) => change({ objects: name ? { ...form.objects, [o.type_id]: name } : without(form.objects, o.type_id) })}
                    options={[...(form.objects[o.type_id] ? [{ value: "", label: "As the calculation says" }] : o.chosen ? [] : [{ value: "", label: "Not chosen", disabled: true }]),
                      ...o.options.map((n) => ({ value: n, label: n }))]} />
                ) : <span className="muted">{form.objects[o.type_id] ?? o.chosen ?? "Not chosen"}</span>}
              </li>
            ))}
          </ul>
        </>
      )}

      {canEdit && released && (
        <>
          <details className="calc-more" open={form.formula !== null}>
            <summary>Another formula for this company only</summary>
            <label className="field-label">Formula for this company
              <textarea rows={3} className="mono" value={form.formula ?? ""} placeholder={released.ways[0]} onChange={(e) => change({ formula: e.target.value })} />
            </label>
          </details>
          {ready && (
            <p role="status">
              {own ? <>With your change: <b>{worth(own)}</b></> : preview.isError ? <span className="error-text">{errorDetail(preview.error)}</span> : "Checking…"}
              {own && <br />}{own && <>Without your change: <b>{anyText(before, own.unit) || "no value"}</b></>}
              {own?.state === "check" && own.reason && <><br /><span className="muted">{own.reason}</span></>}
            </p>
          )}
          <label className="field-label">Reason
            <textarea rows={2} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why this company is different" />
          </label>
          <div className="calc-row">
            <button type="button" disabled={!mayHave || !reason.trim() || save.isPending} aria-busy={save.isPending} onClick={() => save.mutate()}>Save for {name} only</button>
            {touched !== null && <button type="button" className="secondary" onClick={() => { setTouched(null); setOpen(null); }}>Discard</button>}
          </div>
          {save.isError && <p className="error-text" role="alert">{errorDetail(save.error)}</p>}
        </>
      )}
    </div>
  );
}
