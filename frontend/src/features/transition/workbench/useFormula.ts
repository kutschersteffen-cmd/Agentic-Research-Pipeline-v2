import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useDebounced } from "../../../lib/useDebounced";
import type { DataPointSchema, FormulaRule } from "../../../types";
import { holders, inputOfRule, inputProblem, NEW_FORMULA, ruleOf, sectorsOf, valuesOf, type Checked, type FormulaInput } from "./formulaForm";
import { formulaQuery, type FormulaText } from "./queries";

const PAUSE_MS = 300;

/** A formula rule being written: its input and what the server says about it. `changed` is the input once a person touched it; until then
 * it is `stored`, the rule being changed and the field that holds it, or empty. `input` is missing while the stored one is still read. */
export function useFormula(schema: DataPointSchema, changed: FormulaInput | undefined, stored: { rule: FormulaRule; at: string } | null) {
  const { fields } = schema;
  const written = useQuery({ ...formulaQuery(schema, { rule: stored?.rule as FormulaRule }), enabled: !!stored });
  const input = changed ?? (stored ? written.data && inputOfRule(stored.rule, stored.at, written.data) : NEW_FORMULA);

  const { formula, only_if, sectors, examples } = input ?? NEW_FORMULA;
  const now = JSON.stringify({ formula, only_if, sectors: sectorsOf(sectors), examples: examples.map((e) => ({ values: valuesOf(e, fields) })) });
  const asked = useDebounced(now, PAUSE_MS);
  const check = useQuery({ ...formulaQuery(schema, { text: JSON.parse(asked) as FormulaText }), enabled: !!input, placeholderData: keepPreviousData });
  const checked = check.data;
  /** The answer is about what stands in the inputs now. */
  const current = now === asked && !check.isPlaceholderData && !!checked;
  // The last formula without a mistake: its examples stay on the screen while the next one is typed.
  const [readable, setReadable] = useState<Checked>();
  if (checked?.test && checked !== readable) setReadable(checked);

  const offered = holders(checked, fields);
  if (stored && !offered.some((f) => f.field_id === stored.at)) offered.push(...fields.filter((f) => f.field_id === stored.at));
  const chosen = offered.find((f) => f.field_id === input?.holder) ?? (checked?.reads.some((r) => r.field_id) ? offered[0] : undefined);
  const problem = input && checked?.test ? inputProblem(input, checked.reads.map((r) => r.key), fields) : null;
  const right = !!checked?.test && !!chosen && !problem;
  const complete = current && right;
  return {
    input, checked, current, readable, offered, problem, holder: chosen?.field_id ?? "",
    /** A question to the report is asked after the values are read, so the rule cannot apply while they are. */
    asks: !!readable?.reads.some((r) => r.question),
    error: written.error ?? check.error,
    /** The rule as it can be stored, or null while something is missing or wrong. */
    rule: (id: string) => (complete ? ruleOf(input!, checked, fields, id) : null),
    complete, right,
  };
}
