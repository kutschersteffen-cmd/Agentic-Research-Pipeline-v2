import { schemaRules } from "../../../lib/fieldRules";
import type { FieldDefinition } from "../../../types";
import type { Draft } from "./draftApi";

const TYPE_NAME: Record<string, string> = { percentage: "Percentage", currency_amount: "Amount", string: "Text", enum: "Choice", number: "Number", boolean: "Yes or no", date: "Date" };
export const typeName = (type: string) => TYPE_NAME[type] ?? type;

export const ruleCount = (view: Draft) => schemaRules((view.schema.fields ?? []) as unknown as FieldDefinition[]).length;

/** "1 activity", "2 activities". */
export const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
