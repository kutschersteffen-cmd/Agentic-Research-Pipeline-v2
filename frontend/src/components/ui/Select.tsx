import "./ui.css";
import { useState } from "react";
import { Select as Base } from "@base-ui/react/select";
import { Icon } from "../Icon";
import { useListLayer } from "./layer";
import { useSheet } from "./useSheet";

export type Option<T extends string = string> = { value: T; label: string; disabled?: boolean; /** The heading it stands under; options of one heading stand together. */ group?: string };

/** The options in their order, split where the heading changes. */
const byGroup = <T extends string>(options: Option<T>[]) => {
  const groups: Option<T>[][] = [];
  options.forEach((o, i) => (i > 0 && options[i - 1].group === o.group ? groups.at(-1)!.push(o) : groups.push([o])));
  return groups;
};

/** A list to pick one of. Inside a `<label>` it takes its name from there, else from `name`. `quiet`: a value in a table row that can be
 * changed there; it looks like the text of the row until the pointer or the focus is on it. */
export function Select<T extends string>({ name, id, value, options, disabled, busy, quiet, onChange }: {
  name?: string; id?: string; value: T; options: Option<T>[]; disabled?: boolean; /** Not to be changed for a moment; unlike `disabled` it keeps the focus. */ busy?: boolean; quiet?: boolean; onChange: (value: T) => void;
}) {
  const { place, portal } = useListLayer();
  const [open, setOpen] = useState(false);
  const { grab, shade, onOpenChange } = useSheet(setOpen);
  return (
    <Base.Root open={open} onOpenChange={onOpenChange} value={value} items={options} disabled={disabled} readOnly={busy} modal={false} onValueChange={(v) => { if (v !== null) onChange(v); }}>
      <Base.Trigger id={id} aria-label={name} className={quiet ? "ui-select ui-quiet" : "ui-select"}><Base.Value /></Base.Trigger>
      {place}
      <Base.Portal {...portal}>
        <Base.Backdrop {...shade} />
        <Base.Positioner align="start" sideOffset={4} collisionPadding={8} alignItemWithTrigger={false}>
          <Base.Popup className="ui-pop ui-menu ui-sheet">
            <div {...grab} />
            {byGroup(options).map((group) => (
              <Base.Group key={group[0].value}>
                {group[0].group && <Base.GroupLabel render={<p />}>{group[0].group}</Base.GroupLabel>}
                {group.map((o) => (
                  <Base.Item key={o.value} value={o.value} disabled={o.disabled} className="ui-item">
                    <Base.ItemText>{o.label}</Base.ItemText>
                    <Base.ItemIndicator className="ui-tick"><Icon name="Approve" /></Base.ItemIndicator>
                  </Base.Item>
                ))}
              </Base.Group>
            ))}
          </Base.Popup>
        </Base.Positioner>
      </Base.Portal>
    </Base.Root>
  );
}
