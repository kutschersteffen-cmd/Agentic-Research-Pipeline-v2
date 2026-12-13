import { useState } from "react";
import { api } from "../../api/client";
import { errorDetail } from "../../lib/barrier";
import type { FieldDefinition, FlowAssist } from "../../types";
import { OrbChat } from "./OrbChat";

type Action = FlowAssist["actions"][number];

/** Ask ARP on step 3 (spec argus-assist-review): ask for a field in words, or why the profile fits. Every proposal is a
 *  button; nothing is saved here. `profile` is the one the PROFILE select shows. */
export function SchemaAsk({ flowId, profile, disabled, onAddField, onUseProfile }: {
  flowId: string;
  profile: string;
  disabled: boolean;
  /** Puts one drafted field, with its accepted rules, in the step's unsaved draft; `asked` is the text it came from. */
  onAddField: (field: FieldDefinition, asked: string) => void;
  onUseProfile: (name: string) => void;
}) {
  const [answer, setAnswer] = useState<FlowAssist | null>(null);
  const [asked, setAsked] = useState("");
  const [added, setAdded] = useState<string[]>([]);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [prefill, setPrefill] = useState<{ text: string } | undefined>();

  async function ask(message?: string): Promise<boolean> {
    setWorking(true);
    setError("");
    try {
      setAnswer(await api.flowAssist(flowId, 3, message));
      setAsked(message ?? "");
      setAdded([]);
      return true;
    } catch (err) {
      setError(errorDetail(err as Error));
      return false;
    } finally {
      setWorking(false);
    }
  }
  const fields = (answer?.actions ?? []).filter((a) => a.kind === "add_field" && a.field);
  const add = (a: Action) => {
    onAddField({ ...(a.field as FieldDefinition), rules: a.rules as FieldDefinition["rules"] }, asked);
    setAdded((now) => [...now, (a.field as FieldDefinition).field_id]);
  };
  const isAdded = (a: Action) => added.includes(a.field?.field_id ?? "");

  return (
    <OrbChat
      context="Fields and settings" phase={working ? "WORKING" : "READY"} placeholder="Add a field, e.g. grid capex" ready={!disabled}
      onAction={ask} prefill={prefill}
      say={answer && <p className="orb-chat-say">{answer.message}</p>}
    >
      <div className="row-actions">
        <button type="button" className="secondary" onClick={() => setPrefill({ text: "Add a field for " })}>+ Field</button>
        <button type="button" className="secondary" disabled={working || disabled} onClick={() => void ask()}>Why {profile}?</button>
      </div>
      {answer && (
        <div className="row-actions">
          {answer.actions.map((a) =>
            a.kind === "add_field" && a.field ? (
              <button key={a.field.field_id} type="button" className="secondary" disabled={disabled || isAdded(a)} onClick={() => add(a)}>
                {isAdded(a) ? `Added ${a.field.name}` : a.label}
              </button>
            ) : a.kind === "use_profile" && a.profile ? (
              <button key={`profile:${a.profile}`} type="button" className="secondary" disabled={disabled} onClick={() => onUseProfile(a.profile as string)}>
                {a.label}
              </button>
            ) : null,
          )}
          {fields.length > 1 && (
            <button type="button" className="secondary" disabled={disabled || fields.every(isAdded)} onClick={() => fields.filter((a) => !isAdded(a)).forEach(add)}>
              Add all
            </button>
          )}
        </div>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
    </OrbChat>
  );
}
