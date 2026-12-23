import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { companiesConfirmed, companiesLocked, draftHint, flowHref, newestVersions } from "../../lib/argusFlow";
import { NO_OVERRIDES, effectiveSettings, pickedProfile } from "../../lib/argusProfiles";
import { StartBar } from "./SaveAs";
import { useAppSettings } from "../../lib/appSettings";
import { rulesLine } from "../../lib/argusFlowRules";
import { versioned } from "../../lib/argusStart";
import { SETTING_ROWS, settingText } from "../../lib/argusProjects";
import type { ArgusFlow as Flow, ArgusProfile, DataPointSchema } from "../../types";

const counted = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** The Check step of an extraction: an overview of its companies, whether each has its documents, and every setting. Only
 * a company extracted before can be skipped here; the bar at the bottom says whether the run can start, and starts it (Steffen 2026-12-22). */
export function FlowCheck({ flow, schema, canRelease, lastRun, busy, onStart, onRepeat, onSaved }: {
  flow: Flow;
  schema: DataPointSchema | null;
  canRelease: boolean;
  /** Time and cost of the last run with this schema. */
  lastRun: string | null;
  busy: boolean;
  onStart: () => void;
  /** A company extracted before with the same schema and files: leave it out of this run, or take it back in. */
  onRepeat: (companyId: string, to: "skip" | "run") => void;
  /** The study was saved under a name. */
  onSaved: (flow: Flow) => void;
}) {
  const [profiles, setProfiles] = useState<ArgusProfile[] | null>(null);
  useEffect(() => {
    api.listArgusProfiles().then(setProfiles, () => undefined);
  }, []);
  const [newest, setNewest] = useState<number | null>(null); // a run saves its schema, so it starts only with the newest version
  const choice = flow.schema_choice;
  useEffect(() => {
    setNewest(null);
    if (!choice?.schema_id || choice.pinned) return;
    api.listSchemas().then((all) => setNewest(newestVersions(all).find((s) => s.schema_id === choice.schema_id)?.version ?? null), () => undefined);
  }, [choice?.schema_id, choice?.pinned]);
  const [clicked, setClicked] = useState(false); // Start was pressed: the button says so until the page answers
  useEffect(() => {
    if (!busy) setClicked(false);
  }, [busy]);
  const picked = profiles ? pickedProfile(profiles, flow.settings.profile) : undefined;
  const settings = picked && effectiveSettings(picked.settings, flow.settings.overrides ?? NO_OVERRIDES);
  const appSettings = useAppSettings(settings);

  const kept = flow.files.filter((f) => f.state === "kept" && f.content_key);
  const rows = flow.companies.map((c) => ({
    id: c.company_id,
    name: c.name,
    documents: kept.filter((f) => f.company_id === c.company_id).length,
    before: flow.repeat_rows.find((r) => r.kind === "same" && r.company_id === c.company_id),
    skipped: flow.repeat[c.company_id] === "skip" && flow.repeat_rows.some((r) => r.kind === "same" && r.company_id === c.company_id),
  }));
  const read = rows.filter((r) => r.documents > 0 && !r.skipped);
  const without = rows.filter((r) => r.documents === 0);
  const started = companiesLocked(flow); // a second start would replace the run this study points to
  const missing = [
    !started && !companiesConfirmed(flow) && "confirm the companies",
    !flow.schema_choice && "choose what to extract",
    !started && newest !== null && choice?.version !== newest && `pick version ${newest}, the newest, of ${schema?.name ?? "the schema"} on Extraction Profile`,
    read.length === 0 && (rows.some((r) => r.skipped) ? "run at least one company again" : "keep a document for at least one company"),
  ].filter(Boolean);
  const version = flow.schema_choice?.version;
  const note = schema ? draftHint(!!schema.release_flag, read.length, canRelease) : null;

  return (
    <section aria-label="Check" className="flow-check">
      <div className="flow-check-cols">
        <div>
          <div className="flow-check-head">
            <h2>Companies and documents</h2>
            <a href={flowHref(flow.flow_id, 1)}>Change</a>
          </div>
          <div className="wb-scroll wb-fixed flow-check-table" role="region" aria-label="Companies in this run" tabIndex={0}>
            <table className="plain-table">
              <thead><tr><th scope="col">Company</th><th scope="col">Documents</th><th scope="col">In this run</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>{r.name}</td>
                    <td className={r.documents ? undefined : "await-text"}>{r.documents || "None"}</td>
                    <td>
                      {r.skipped ? "Skipped" : r.documents ? "Yes" : "No"}
                      {r.before && (
                        <span className="muted">
                          {" · "}
                          <a href={`#/review/extraction/${encodeURIComponent(r.before.run_id)}`} title={`${r.before.approved} approved, ${r.before.waiting} waiting`}>extracted {r.before.date}</a>
                          {!started && (
                            <>
                              {" · "}
                              <button type="button" className="link-button" disabled={busy} aria-label={`${r.skipped ? "Run again" : "Skip"} ${r.name}`} onClick={() => onRepeat(r.id, r.skipped ? "run" : "skip")}>
                                {r.skipped ? "Run again" : "Skip"}
                              </button>
                            </>
                          )}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div>
          <div className="flow-check-head">
            <h2>Schema, rules and settings</h2>
            <a href={flowHref(flow.flow_id, 3)}>Change</a>
          </div>
          {/* Every row stands from the start, with a dash until its value is there: the Start bar below must not move. */}
          <dl className="flow-check-settings">
            <div><dt>Schema</dt><dd>{schema ? versioned(schema.name, version) : choice ? "—" : "Not chosen yet"}</dd></div>
            {choice && <div><dt>Fields</dt><dd>{schema ? schema.fields?.length ?? 0 : "—"}</dd></div>}
            {choice && <div><dt>Rules</dt><dd>{rulesLine(flow)}</dd></div>}
            <div><dt>Settings template</dt><dd>{picked?.name ?? flow.settings.profile ?? "Standard"}</dd></div>
            <div><dt>Speed</dt><dd>{flow.settings.batch ? "Batch" : "Live"}</dd></div>
            {SETTING_ROWS.map((row) => <div key={row.key}><dt>{row.label}{row.key === "cost_limit_usd" && " (USD)"}</dt><dd>{settings ? settingText(row, settings[row.key], appSettings) : "—"}</dd></div>)}
          </dl>
        </div>
      </div>
      <StartBar flow={flow} busy={busy} onSaved={onSaved} start={!started ? <button type="button" className="flow-start-go" disabled={busy || missing.length > 0} onClick={() => { setClicked(true); onStart(); }}>{busy && clicked ? "Starting…" : "Start"}</button>
        : flow.run_id && <a className="button-link secondary" href={`#/argus/glasbox/${encodeURIComponent(flow.run_id)}`}>Open progress</a>}>
          {started ? (
            <>
              <strong>This extraction has started</strong>
              <span>Make a new study to run it with other companies or settings.</span>
            </>
          ) : missing.length === 0 ? (
            <>
              <strong>Ready to start</strong>
              <span>{counted(read.length, "company", "companies")}, {counted(kept.filter((f) => read.some((r) => r.id === f.company_id)).length, "document", "documents")}{without.length > 0 && <span className="await-text"> · {counted(without.length, "company has no document", "companies have no document")} and {without.length === 1 ? "is" : "are"} left out</span>}</span>
              {lastRun && <span>{lastRun}</span>}
              {note && <span>{note}</span>}
            </>
          ) : (
            <>
              <strong>Not ready yet</strong>
              <span>Something is still missing: {missing.join(", ")}.</span>
            </>
          )}
      </StartBar>
    </section>
  );
}
