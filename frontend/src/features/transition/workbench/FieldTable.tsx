import type { FieldDefinition } from "../../../types";
import { TYPE_NAMES } from "./fieldForm";
import { choosable } from "./tables";

/** The fields of a schema; with `onChoose` a click chooses one, with `asks` each says what it asks. `tags` marks the new and changed ones of a later draft. */
export function FieldTable({ fields, chosen, tags, asks, onChoose }: {
  fields: FieldDefinition[]; chosen?: string; tags?: Map<string, "new" | "changed">; asks?: boolean; onChoose?: (field: FieldDefinition) => void;
}) {
  return (
    <div className={asks ? "wb-scroll swb-fields swb-asks" : "wb-scroll swb-fields"}>
      <table className="plain-table" aria-label="Fields">
        <thead><tr><th scope="col">Field</th><th scope="col">Type</th><th scope="col">Unit</th>{asks && <th scope="col">What it asks</th>}</tr></thead>
        <tbody>
          {fields.map((f) => (
            <tr key={f.field_id} {...(onChoose && choosable(f.field_id === chosen, () => onChoose(f)))}>
              <td>{f.name}{tags?.has(f.field_id) && <> <span className="swb-tag">{tags.get(f.field_id)}</span></>}</td>
              <td>{TYPE_NAMES[f.data_type]}</td>
              <td>{f.unit || "—"}</td>
              {asks && <td title={f.description}>{f.description || "—"}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
