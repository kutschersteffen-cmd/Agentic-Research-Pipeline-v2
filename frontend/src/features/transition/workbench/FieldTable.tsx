import type { FieldDefinition } from "../../../types";
import { isNumber, KIND_NAMES, WHOSE_NAMES } from "../../../lib/schemaTemplate";
import { Missing } from "./FieldDetails";
import { TYPE_NAMES } from "./fieldForm";
import { groupsOf } from "./fieldMeaning";
import { choosable } from "./tables";

/** The fields of a schema; with `onChoose` a click chooses one, with `asks` each says what it asks. `tags` marks the new and changed ones of a later draft. */
export function FieldTable({ fields, chosen, tags, asks, itemOf, onChoose }: {
  fields: FieldDefinition[]; chosen?: string; tags?: Map<string, "new" | "changed">; asks?: boolean; onChoose?: (field: FieldDefinition) => void;
  /** The name of an object type, for the fields that describe one. */
  itemOf?: (typeId: string) => string;
}) {
  return (
    <div className={asks ? "wb-scroll swb-fields swb-asks" : "wb-scroll swb-fields"} role="region" aria-label="Fields" tabIndex={0}>
      <table className="plain-table" aria-label="Fields">
        <thead><tr><th scope="col">Field</th><th scope="col">Type</th><th scope="col">Unit</th>{asks && <><th scope="col">Whose value</th><th scope="col">Which value</th><th scope="col">What it asks</th></>}</tr></thead>
        {(asks ? groupsOf(fields) : [["", fields] as const]).map(([group, inGroup], _, all) => (
          <tbody key={group}>
            {all.length > 1 || group ? <tr className="swb-group-row"><th scope="rowgroup" colSpan={3}>{group || "No group"} <span className="muted">{inGroup.length}</span></th><td colSpan={3} /></tr> : null}
            {inGroup.map((f) => (
              <tr key={f.field_id} {...(onChoose && choosable(f.field_id === chosen, () => onChoose(f)))}>
                <td>{f.name}{tags?.has(f.field_id) && <> <span className="swb-tag">{tags.get(f.field_id)}</span></>}</td>
                <td>{TYPE_NAMES[f.data_type]}</td>
                <td>{f.unit || "—"}</td>
                {asks && <Meant field={f} itemOf={itemOf} />}
                {asks && <td title={f.description}>{f.description || "—"}</td>}
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}

/** Whose value and which value the field asks for. One that is made from other fields asks for nothing itself. */
function Meant({ field, itemOf }: { field: FieldDefinition; itemOf?: (typeId: string) => string }) {
  const made = !!field.derived_rule || !!field.computed_from;
  const whose = field.object_type ? `Each ${itemOf?.(field.object_type).toLowerCase() ?? "item"}` : field.whose ? WHOSE_NAMES[field.whose] : made ? "—" : <Missing />;
  const kind = !isNumber(field) || made ? "—" : field.value_kind ? KIND_NAMES[field.value_kind] : <Missing />;
  return <><td>{whose}</td><td>{kind}</td></>;
}
