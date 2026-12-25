import "./ui.css";
import { useState, type ReactNode } from "react";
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

/** A list to pick one of by typing; the field never keeps a text that is not in the list. `onType`: the caller looks the options up,
 * else the list filters itself. */
export function Combobox({ name, id, placeholder, disabled, options, value, onChange, onType, none = "Nothing matches." }: Field & {
  options: Option[]; value: Option | null; onChange: (value: Option | null) => void; onType?: (text: string) => void;
  /** Stands in the list when no option matches. */
  none?: string;
}) {
  const [typed, setTyped] = useState<string | null>(null); // until something is picked or the field is left
  const named = typed && options.find((o) => o.label.toLowerCase() === typed.trim().toLowerCase());
  /** A name typed in full counts as picked; any other text goes. */
  const settle = () => { setTyped(null); if (named) onChange(named); };
  return (
    <Base.Root items={options} value={value} disabled={disabled} filter={onType ? null : undefined} isItemEqualToValue={(a, b) => a.value === b.value}
      onValueChange={onChange} inputValue={typed ?? value?.label ?? ""} onInputValueChange={(text, { reason }) => {
        const byHand = reason === "input-change" || reason === "input-clear";
        setTyped(byHand && text ? text : null);
        if (byHand) onType?.(text);
      }}>
      <Base.InputGroup className="ui-combo">
        <Base.Input id={id} aria-label={name} placeholder={placeholder} onBlur={settle}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || !typed || e.currentTarget.hasAttribute("aria-activedescendant")) return;
            e.preventDefault(); // a text that is no option yet must not send the form
            if (named) settle();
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
      <Autocomplete.Input id={id} type="text" aria-label={name} placeholder={placeholder} maxLength={maxLength} onBlur={onLeave} onKeyDown={(e) => { if (e.key === "Enter") onLeave?.(); }} />
      <List>
        <Autocomplete.List>{(text: string) => <Autocomplete.Item key={text} value={text} className="ui-item">{text}</Autocomplete.Item>}</Autocomplete.List>
      </List>
    </Autocomplete.Root>
  );
}
