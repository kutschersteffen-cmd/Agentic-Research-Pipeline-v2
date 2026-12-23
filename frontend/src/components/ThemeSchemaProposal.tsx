import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { apiMessage } from "../lib/apiError";
import { schemaPath } from "../lib/schemaAddress";
import type { FieldDefinition } from "../types";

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

/** Makes a schema draft from a ThemeGraph activity's terms and opens it in the Schema Workbench. */
export function ThemeSchemaProposal({ activity, origin, words }: Props) {
  const [selected, setSelected] = useState<Metric[]>([]);
  const [terms, setTerms] = useState(words.join("\n"));
  const navigate = useNavigate();
  const client = useQueryClient();
  const draft = useMutation({ mutationFn: prepare });

  const seeds = [
    ...new Set([
      activity,
      ...terms
        .split("\n")
        .map((x) => x.trim())
        .filter(Boolean),
    ]),
  ];

  async function prepare() {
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
    await api.registerSchema({
      schema_id: id,
      fields,
      name: activity,
      description: `Graph proposal · ${origin}`,
      created_at: new Date().toISOString(),
      version: 1,
      release_flag: false,
    });
    void client.invalidateQueries({ queryKey: ["schema-overview"] });
    void navigate(schemaPath(id));
  }

  return (
    <details className="tg-proposal">
      <summary>Prepare Workbench proposal · {activity}</summary>
      <p className="muted">
        {origin} · Nothing is released. Review broad terms before you open the draft.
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
      {draft.isError && <p className="error-text" role="alert">{apiMessage(draft.error)}</p>}
      <button type="button" disabled={!selected.length || draft.isPending} aria-busy={draft.isPending} onClick={() => draft.mutate()}>
        Open draft in Schema Workbench
      </button>
    </details>
  );
}
