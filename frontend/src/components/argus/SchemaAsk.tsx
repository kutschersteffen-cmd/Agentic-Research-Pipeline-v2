import { useState } from "react";
import { api } from "../../api/client";
import { errorDetail } from "../../lib/barrier";
import type { FieldDefinition, FlowAssist } from "../../types";
import { OrbChat } from "./OrbChat";

type Action = FlowAssist["actions"][number];

/** Ask ARP on step 3 (spec argus-assist-review): ask for a field in words, or why the profile fits. Every proposal is a
 *  button; nothing is saved here. `profile` is the one the PROFILE select shows. */
export function SchemaAsk({ flowId, profile, disabled, have, onAddFields, onUseProfile }: {
  flowId: string;
  profile: string;
  disabled: boolean;
  /** The names of the fields the step shows now: a proposal for one of them reads `Added`. */
  have: string[];
  /** Puts drafted fields, each with its rules, in the step's unsaved draft; `asked` is the text they came from. */
  onAddFields: (fields: FieldDefinition[], asked: string) => void;
  onUseProfile: (name: string) => void;
}) {
  const [answer, setAnswer] = useState<FlowAssist | null>(null);
  const [asked, setAsked] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [prefill, setPrefill] = useState<{ text: string } | undefined>();

  async function ask(message?: string): Promise<boolean> {
    setWorking(true);
    setError("");
    try {
      setAnswer(await api.flowAssist(flowId, 3, message));
      setAsked(message ?? "");
      return true;
    } catch (err) {
      setError(errorDetail(err as Error));
      return false;
    } finally {
      setWorking(false);
    }
  }
  const fields = (answer?.actions ?? []).filter((a) => a.kind === "add_field" && a.field);
  const add = (list: Action[]) => onAddFields(list.map((a) => ({ ...(a.field as FieldDefinition), rules: a.rules as FieldDefinition["rules"] })), asked);
  const taken = new Set(have.map((n) => n.trim().toLowerCase()));
  const isAdded = (a: Action) => taken.has((a.field?.name ?? "").trim().toLowerCase());

  return (
    <OrbChat
      context="Fields and settings" phase={working ? "WORKING" : "READY"} placeholder="Add a field, e.g. grid capex" ready={!disabled && !working}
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
              <button key={a.field.field_id} type="button" className="secondary" disabled={disabled || isAdded(a)} onClick={() => add([a])}>
                {isAdded(a) ? `Added ${a.field.name}` : a.label}
              </button>
            ) : a.kind === "use_profile" && a.profile ? (
              <button key={`profile:${a.profile}`} type="button" className="secondary" disabled={disabled} onClick={() => onUseProfile(a.profile as string)}>
                {a.label}
              </button>
            ) : null,
          )}
          {fields.length > 1 && (
            <button type="button" className="secondary" disabled={disabled || fields.every(isAdded)} onClick={() => add(fields.filter((a) => !isAdded(a)))}>
              Add all
            </button>
          )}
        </div>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
    </OrbChat>
  );
}
