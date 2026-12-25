import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { Icon } from "../components/Icon";
import { ScreenHead } from "../components/argus/ScreenHead";
import { apiMessage } from "../lib/apiError";
import { flowHref } from "../lib/argusFlow";
import { PRESET_LABEL } from "../lib/transitionWorkbench";
import type { SchemaRef } from "../types";

/** The Transition plan template, preselected for step 3 by #/argus/new/transition_plan and the Transition Plan hand-over. */
export const PRESETS: Record<string, string> = { transition_plan: "transition_plan_indicators" };

/** Starts a new flow (optionally with a saved universe and a step 3 template) and opens its step 1,
 * replacing the current history entry so Back never lands on the creating route again. */
export async function openNewFlow({ preset, universePath, company, schema }: {
  preset?: string | null;
  universePath?: string;
  company?: NonNullable<Parameters<typeof api.addFlowCompanies>[1]["company"]>;
  schema?: SchemaRef;
} = {}) {
  // A hand-over (universePath) keeps the sending page in history; a redirect replaces the dead route.
  const { flow_id } = await api.createArgusFlow();
  try {
    const presetId = preset ? PRESETS[preset] ?? (preset in PRESET_LABEL ? preset : undefined) : undefined;
    const choice = schema ?? (presetId ? await api.installPreset(presetId) : undefined);
    if (choice) {
      await api.patchArgusFlow(flow_id, { schema_choice: {
        kind: "schema", schema_id: choice.schema_id, version: choice.version, profile: null, ...(schema && { pinned: true }),
      } });
    }
    if (universePath) await api.addFlowCompanies(flow_id, { universe_path: universePath });
    if (company) await api.addFlowCompanies(flow_id, { company });
  } catch (err) {
    await api.deleteArgusFlow(flow_id).catch(() => {}); // leave no empty draft behind; the caller shows the first error
    throw err;
  }
  if (universePath || schema) window.location.hash = flowHref(flow_id, 1);
  else window.location.replace(flowHref(flow_id, 1));
}

/** #/argus/new[/<preset>][?name=<company>&isin=<isin>]: where old links (Universe, Identify, Documents, Transition Plan)
 * and "Extract Missing in Argus" land; the latter brings its company and its field set. */
export function ArgusNew({ preset, search = "" }: { preset: string | null; search?: string }) {
  const [error, setError] = useState<string | null>(null);
  const [tries, setTries] = useState(1);
  const started = useRef(0); // the try under way: one flow each, even when React runs the effect twice
  useEffect(() => {
    if (started.current === tries) return;
    started.current = tries;
    // A visit with no preset opens the draft nobody has touched yet instead of making another one (F2-05).
    const open = async () => {
      if (!preset) {
        const { flows } = await api.listArgusFlows().catch(() => ({ flows: [] as Awaited<ReturnType<typeof api.listArgusFlows>>["flows"] }));
        const empty = flows.find((f) => !f.run_id && !f.companies.length && !f.schema_choice && !f.desk_chat && !f.benchmark && !f.discovery_run_id && !f.identity_run_id);
        if (empty) { window.location.replace(flowHref(empty.flow_id, 1)); return; }
      }
      const q = new URLSearchParams(search);
      const name = q.get("name");
      await openNewFlow({ preset, company: name ? { name, isin: q.get("isin") ?? undefined } : undefined });
    };
    open().catch((err) => setError(apiMessage(err).replace(/\.$/, "")));
  }, [preset, search, tries]);
  return (
    <div className="page">
      <ScreenHead title="New extraction" />
      {error ? (
        <div className="error-text load-error" role="alert">
          <span>The extraction could not be started: {error}. <a href="#/argus">Back to Argus View</a></span>
          <button type="button" className="secondary" onClick={() => { setError(null); setTries((n) => n + 1); }}><Icon name="Refresh" />Try again</button>
        </div>
      ) : (
        <p className="muted loading" role="status">Starting a new extraction…</p>
      )}
    </div>
  );
}
