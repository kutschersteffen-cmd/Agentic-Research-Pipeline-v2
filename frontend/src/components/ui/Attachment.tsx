import "./ui.css";
import type { IconName } from "../../lib/icons";
import { Icon } from "../Icon";

/** One thing that goes with a request, as a card in a `ui-attachments` list: what it is called, its kind, and the way to take it out again. */
export function Attachment({ icon, name, kind, disabled, onRemove }: { icon: IconName; name: string; kind: string; disabled?: boolean; onRemove: () => void }) {
  return (
    <li className="ui-attachment">
      <Icon name={icon} />
      <span><b title={name}>{name}</b><small>{kind}</small></span>
      <button type="button" aria-label={`Remove ${name}`} title="Remove" disabled={disabled} onClick={onRemove}><Icon name="Reject" /></button>
    </li>
  );
}
