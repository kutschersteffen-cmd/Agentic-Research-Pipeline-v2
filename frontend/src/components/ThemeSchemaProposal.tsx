import { useState } from "react";
import type { DataPointSchema, FieldDefinition } from "../types";
import { SchemaWorkbench } from "../features/data_hub/definitions/SchemaWorkbench";

const METRICS = {
  revenue_amount: "Revenue",
  capex_amount: "Capital expenditure",
  rd_amount: "Research and development spending",
  rd_programme: "Research programme",
  backlog: "Order backlog",
  capacity: "Production capacity",
  component: "Bill of materials input",
} as const;

type Metric = keyof typeof METRICS;

interface Props {
  activity: string;
  origin: string;
  words: string[];
}

/** Prepares an unsaved Extraction Schema Workbench proposal from a ThemeGraph activity's terms (AC-8). */
export function ThemeSchemaProposal({ activity, origin, words }: Props) {
  const [selected, setSelected] = useState<Metric[]>([]);
  const [terms, setTerms] = useState(words.join("\n"));
  const [draft, setDraft] = useState<DataPointSchema>();
  const [saved, setSaved] = useState(false);

  const seeds = [
    ...new Set([
      activity,
      ...terms
        .split("\n")
        .map((x) => x.trim())
        .filter(Boolean),
    ]),
  ];

  function prepare() {
    const id = "sch_graph_" + crypto.randomUUID().replaceAll("-", "");
    const fields = selected.map(
      (key): FieldDefinition => ({
        field_id: `${id}_${key}`,
        name: `${activity} · ${METRICS[key]}`,
        description: `${METRICS[key]} for ${activity}`,
        data_type:
          key === "component" || key === "rd_programme"
            ? "string"
            : key === "capacity"
              ? "number"
              : "currency_amount",
        required: false,
        source_doc_types: [],
        seed_keywords: [...seeds, METRICS[key]],
        graph_keywords: seeds.filter((x) => words.includes(x)),
        search_queries: [`${METRICS[key]} for ${activity}`],
        extraction_instructions:
          `Extract only explicit ${METRICS[key]} for ${activity}. Cite the source, period, scope and unit. ` +
          "Separate actual and planned figures. Do not assign corporate totals to an activity. Leave missing values null.",
      }),
    );
    setDraft({
      schema_id: id,
      fields,
      name: activity,
      description: `Graph proposal · ${origin}`,
      created_at: new Date().toISOString(),
      version: 1,
      release_flag: false,
    });
  }

  if (draft) {
    return saved ? (
      <a href={`#/definitions/extraction/${encodeURIComponent(draft.schema_id)}`}>Open saved schema</a>
    ) : (
      <SchemaWorkbench schemaId={draft.schema_id} unsaved={draft} onChange={() => setSaved(true)} />
    );
  }

  return (
    <details className="tg-proposal">
      <summary>Prepare Workbench proposal · {activity}</summary>
      <p className="muted">
        {origin} · No automatic save or release. Review broad terms before creating a draft.
      </p>
      <label className="field-label">
        Additional search terms, one per line
        <textarea rows={4} value={terms} onChange={(e) => setTerms(e.target.value)} />
      </label>
      <div className="controls">
        {(Object.keys(METRICS) as Metric[]).map((k) => (
          <label key={k}>
            <input
              type="checkbox"
              checked={selected.includes(k)}
              onChange={(e) =>
                setSelected(e.target.checked ? [...selected, k] : selected.filter((v) => v !== k))
              }
            />
            {METRICS[k]}
          </label>
        ))}
      </div>
      <button type="button" disabled={!selected.length} onClick={prepare}>
        Open unsaved draft in Schema Workbench
      </button>
    </details>
  );
}
