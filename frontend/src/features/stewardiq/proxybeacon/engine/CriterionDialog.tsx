import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { Modal } from "../../../../components/ui/Modal";
import { errorDetail } from "../votes";
import { engineApi, type CriterionIn } from "./api";
import { OP_SIGNS, SOURCE_WORDS, criterionName, type CriterionRow } from "./labels";
import { Choice, Labelled } from "./ui";

// "New criterion": a fact a rule can read. Entered by an analyst, read from a filing with a question, or calculated from two number criteria.

type Props = { rows: CriterionRow[]; onClose: () => void; onDone: (key: string, type: string, use: boolean) => void; offerRule: boolean };
const SOURCES: [CriterionIn["source"], "Edit" | "Document" | "Criterion"][] = [["analyst", "Edit"], ["filing", "Document"], ["calculated", "Criterion"]];

export function CriterionDialog({ rows, onClose, onDone, offerRule }: Props) {
  const [x, setX] = useState<CriterionIn>({ name: "", type: "number", unit: "", level: "company", source: "analyst", form: "DEF 14A", question: "", a: null, op: "-", b: null });
  const form = useId();
  const calculated = x.source === "calculated";
  const parts = rows.filter((r) => r.type === "number" && r.source !== "calculated" && r.level === x.level);
  const taken = rows.some((r) => criterionName(r.key, r).toLowerCase() === x.name.trim().toLowerCase());
  const a = x.a ?? parts[0]?.key ?? null;
  const b = x.b ?? parts[1]?.key ?? parts[0]?.key ?? null;
  const ok = x.name.trim() !== "" && !taken && (x.source !== "filing" || (x.question ?? "").trim() !== "") && (!calculated || (a !== null && b !== null));
  const add = useMutation({
    mutationFn: async (use: boolean) => {
      const body: CriterionIn = { ...x, name: x.name.trim(), unit: x.type === "number" && !calculated ? ((x.unit ?? "").trim() || null) : null, form: x.source === "filing" ? x.form : null,
        question: x.source === "filing" ? (x.question ?? "").trim() : null, ...(calculated ? { type: "number", a, b, op: x.op } : { a: null, b: null, op: null }) };
      const made = await engineApi.addCriterion(body);
      return { made, use };
    },
    onSuccess: ({ made, use }) => onDone(made.key, made.type, use),
  });
  const up = (patch: Partial<CriterionIn>) => setX((v) => ({ ...v, ...patch }));
  return (
    <Modal title="New criterion" onClose={onClose} compact foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        {offerRule && <button type="button" className="secondary" disabled={!ok || add.isPending} onClick={() => add.mutate(true)}>Add and use in a rule</button>}
        <button type="submit" form={form} disabled={!ok || add.isPending} aria-busy={add.isPending}>Add criterion</button>
      </>
    )}>
      <form id={form} className="pe-dialog" onSubmit={(e) => { e.preventDefault(); if (ok) add.mutate(false); }}>
        <Labelled label="Name" wide>
          <input type="text" autoFocus aria-label="Criterion name" maxLength={80} value={x.name} placeholder="For example: Climate expertise on the board" onChange={(e) => up({ name: e.target.value })} />
        </Labelled>
        {taken && <p className="error-text" role="alert">This criterion already exists.</p>}
        <fieldset className="pe-sources"><legend>Where the value comes from</legend>
          <div className="seg">{SOURCES.map(([k, icon]) => <button key={k} type="button" aria-pressed={x.source === k} onClick={() => up({ source: k })}><Icon name={icon} />{SOURCE_WORDS[k]}</button>)}</div>
        </fieldset>
        {!calculated && (
          <div className="pe-pair">
            <div><span className="pe-label">Type</span><Choice label="Type" value={x.type} options={[["number", "Number"], ["bool", "Yes or no"]]} onChange={(type) => up({ type })} /></div>
            {x.type === "number" && <Labelled label="Unit"><input type="text" aria-label="Unit" maxLength={20} value={x.unit ?? ""} placeholder="%, years" onChange={(e) => up({ unit: e.target.value })} /></Labelled>}
            <div><span className="pe-label">Applies to</span><Choice label="Applies to" value={x.level} options={[["company", "Company"], ["director", "Each director"]]} onChange={(level) => up({ level })} /></div>
          </div>
        )}
        {x.source === "filing" && (
          <>
            <div className="pe-stack"><span className="pe-label">Filing</span><Choice label="Filing" value={x.form ?? "DEF 14A"} options={[["DEF 14A", "DEF 14A"], ["10-K", "10-K"]]} onChange={(form) => up({ form })} /></div>
            <Labelled label="Question to the filing" wide>
              <textarea aria-label="Question to the filing" rows={2} maxLength={500} value={x.question ?? ""} placeholder="For example: How many directors have climate expertise?" onChange={(e) => up({ question: e.target.value })} />
            </Labelled>
            <p className="pd-quiet">A value counts only with a quote from the filing. Until one is found, an analyst can enter it.</p>
          </>
        )}
        {calculated && (
          <div className="pe-formula">
            <span className="pe-label">Formula</span>
            <select aria-label="First criterion" value={a ?? ""} onChange={(e) => up({ a: e.target.value })}>{parts.map((r) => <option key={r.key} value={r.key}>{criterionName(r.key, r)}</option>)}</select>
            <Choice label="Operation" value={x.op ?? "-"} options={Object.entries(OP_SIGNS).map(([k, w]) => [k as "+", w])} onChange={(op) => up({ op })} />
            <select aria-label="Second criterion" value={b ?? ""} onChange={(e) => up({ b: e.target.value })}>{parts.map((r) => <option key={r.key} value={r.key}>{criterionName(r.key, r)}</option>)}</select>
          </div>
        )}
        {add.error && <p className="error-text" role="alert">{errorDetail(add.error)}</p>}
      </form>
    </Modal>
  );
}
