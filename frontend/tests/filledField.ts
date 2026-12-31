import type { FieldDefinition } from "../src/types";

/** Every entry the schema template asks of an amount beside its name, question and text: with it a schema can be released. */
export const FILLED: Partial<FieldDefinition> = {
  description: "What it asks", extraction_instructions: "What counts", whose: "company", value_kind: "actual", does_not_count: "Estimates", seed_keywords: ["one", "two", "three"],
};
