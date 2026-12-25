import "./ui.css";
import { useEffect, useEffectEvent, useState, type KeyboardEvent, type ReactNode } from "react";
import type { BaseUIEvent } from "@base-ui/react/types";
import { Autocomplete } from "@base-ui/react/autocomplete";
import { Combobox as Base } from "@base-ui/react/combobox";
import { Icon } from "../Icon";
import { useListLayer } from "./layer";
import type { Option } from "./Select";

type Field = { name?: string; id?: string; placeholder?: string; disabled?: boolean };

function List({ children }: { children: ReactNode }) {
  const { place, portal } = useListLayer();
  return (
    <>
      {place}
      <Base.Portal {...portal}>
        <Base.Positioner align="start" sideOffset={4} collisionPadding={8}>
          <Base.Popup className="ui-pop ui-menu">{children}</Base.Popup>
        </Base.Positioner>
      </Base.Portal>
    </>
  );
}

/** With the list closed, Escape belongs to the window or pop-up around the field; Base UI would empty the field instead. */
const leaveEscape = (e: BaseUIEvent<KeyboardEvent<HTMLInputElement>>) => {
  if (e.key === "Escape" && e.currentTarget.getAttribute("aria-expanded") !== "true") e.preventBaseUIHandler();
};

/** A list to pick one of by typing. While the text is not a name of the list, nothing is chosen; such a text goes when the field is left.
 * `onType`: the caller looks the options up and says when it is `searching`, else the list filters itself. */
export function Combobox({ name, id, placeholder, disabled, options, value, onChange, onType, searching = false, none = "Nothing matches." }: Field & {
  options: Option[]; value: Option | null; onChange: (value: Option | null) => void; onType?: (text: string) => void; searching?: boolean;
  /** Stands in the list when no option matches. */
  none?: string;
}) {
  const [typed, setTyped] = useState<string | null>(null); // null: the field shows the name of `value`
  const [left, setLeft] = useState(false);
  const pick = (option: Option | null) => { setTyped(null); onChange(option); };
  const named = typed === null ? undefined : options.find((o) => o.label.toLowerCase() === typed.trim().toLowerCase());
  const settle = useEffectEvent(() => { setLeft(false); if (named) pick(named); else setTyped(null); });
  useEffect(() => { if (left && !searching) settle(); }, [left, searching]); // a name typed in full counts, also when the answer comes later
  return (
    <Base.Root items={options} value={value} disabled={disabled} filter={onType ? null : undefined} isItemEqualToValue={(a, b) => a.value === b.value}
      onValueChange={pick} inputValue={typed ?? value?.label ?? ""} onInputValueChange={(text, { reason }) => {
        if (reason !== "input-change") return; // Base UI also empties the text when the list closes
        setTyped(text);
        if (value) onChange(null);
        onType?.(text);
      }}>
      <Base.InputGroup className="ui-combo">
        <Base.Input id={id} aria-label={name} placeholder={placeholder} onFocus={() => setLeft(false)} onBlur={() => setLeft(true)}
          onKeyDown={(e) => {
            leaveEscape(e);
            if (e.key !== "Enter" || !typed || e.currentTarget.hasAttribute("aria-activedescendant")) return;
            e.preventDefault(); // a text that is no option yet must not send the form
            if (named) pick(named);
            else e.preventBaseUIHandler(); // the list stays open
          }} />
        {value && !disabled && <Base.Clear className="ui-combo-x" aria-label="Clear"><Icon name="Reject" /></Base.Clear>}
      </Base.InputGroup>
      <List>
        <Base.Empty><p className="ui-none">{none}</p></Base.Empty>
        <Base.List>{(o: Option) => <Base.Item key={o.value} value={o} className="ui-item">{o.label}<Base.ItemIndicator className="ui-tick"><Icon name="Approve" /></Base.ItemIndicator></Base.Item>}</Base.List>
      </List>
    </Base.Root>
  );
}

/** A text field with suggestions: any other text counts as well. `onLeave` runs when the field is left or Enter is pressed. */
export function Suggest({ name, id, placeholder, disabled, maxLength, options, value, onChange, onLeave }: Field & {
  maxLength?: number; options: readonly string[]; value: string; onChange: (text: string) => void; onLeave?: () => void;
}) {
  return (
    <Autocomplete.Root items={options} value={value} onValueChange={onChange} disabled={disabled} openOnInputClick>
      <Autocomplete.Input id={id} type="text" aria-label={name} placeholder={placeholder} maxLength={maxLength} onBlur={onLeave} onKeyDown={(e) => { leaveEscape(e); if (e.key === "Enter") onLeave?.(); }} />
      <List>
        <Autocomplete.List>{(text: string) => <Autocomplete.Item key={text} value={text} className="ui-item">{text}</Autocomplete.Item>}</Autocomplete.List>
      </List>
    </Autocomplete.Root>
  );
}
