import { useState } from "react";
import { StepDetail } from "../../components/StepDetail";
import { when } from "../../lib/runs";
import type { FactVersion } from "../../types";
import { GAP } from "../../lib/gap";

const ROLE: Record<string, string> = {
  gate: "Evidence gate", extractor: "Extractor", verifier: "Verifier", adjudicator: "Adjudicator", vision: "Page check",
};

/** The model calls a value was read with, one line each. A click opens the call's prompt and answer below its line. */
export function ModelSteps({ version }: { version: FactVersion }) {
  const [open, setOpen] = useState<number | null>(null);
  if (version.calls_state === "not_recorded") return <><h3>Model steps</h3><p className="muted">No model steps recorded for this value</p></>;
  if (version.calls_state !== "linked") return null;
  return (
    <>
      <h3>Model steps</h3>
      <ul className="trail-steps">
        {version.calls.map((c) => {
          const line = <span><strong>{ROLE[c.role] ?? c.role}</strong>{GAP}{c.model}{GAP}<time dateTime={c.called_at}>{when(c.called_at)}</time></span>;
          const isOpen = open === c.call_id;
          return (
            <li key={c.call_id}>
              {c.available
                ? <button type="button" className="trail-step" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : c.call_id)}>{line}</button>
                : <>{line}<p className="muted">Prompt and answer were deleted after the retention period</p></>}
              {isOpen && <StepDetail callId={c.call_id} />}
            </li>
          );
        })}
      </ul>
    </>
  );
}
