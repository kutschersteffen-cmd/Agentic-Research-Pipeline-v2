import { useState } from "react";
import type { FieldDefinition } from "../../../types";
import { missingLabel, type FieldForm } from "./fieldForm";
import { settingsProblem, typeBlocked, type Problem } from "./fieldSettings";

/** What the open form of a field holds, and the input that keeps it from being saved: `missing` is empty, `problem` is wrong. */
export function useFieldForm(start: FieldForm) {
  const [form, setForm] = useState(start);
  const [missing, setMissing] = useState<string | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const put = (next: FieldForm) => { setForm(next); setMissing(null); setProblem(null); };
  /** Marks the first input that is empty or wrong. `blocked` is the reason no single input has, `ok` that the form can be saved. */
  const check = (edited: FieldDefinition | null, fields: FieldDefinition[]) => {
    const label = missingLabel(form);
    const wrong = label ? null : settingsProblem(form);
    const blocked = edited && typeBlocked(edited, form, fields);
    setMissing(label);
    setProblem(wrong);
    return { ok: !label && !wrong && !blocked, blocked };
  };
  return { form, put, missing, problem, check };
}
