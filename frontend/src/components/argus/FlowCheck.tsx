import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { companiesConfirmed, companiesLocked, draftHint, flowHref, newestVersions, priorDay } from "../../lib/argusFlow";
import { NO_OVERRIDES, effectiveSettings, nextOverrides, pickedProfile } from "../../lib/argusProfiles";
import { StartBar } from "./SaveAs";
import { useAppSettings } from "../../lib/appSettings";
import { rulesLine } from "../../lib/argusFlowRules";
import { versioned } from "../../lib/argusStart";
import { SETTING_ROWS, settingText } from "../../lib/argusProjects";
import type { ArgusFlow as Flow, ArgusProfile, ArgusProfileOverrides, DataPointSchema } from "../../types";
import { Icon } from "../Icon";
import { Fold } from "../workbench/Fold";
import { Menu, MenuItem, MenuLink } from "../ui/Menu";
import { useListSearch } from "../../lib/useListSearch";
import { failedLine } from "../../lib/storing";
import { GAP } from "../../lib/gap";

const counted = (n: number, one: string, many: string) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

/** Companies in the page at first; more load when the list is scrolled to its end (spec new-screens, Many companies). */
const PAGE = 200;

/** The Check step of an extraction: an overview of its companies, whether each has its documents, and every setting. Only
 * a company extracted before can be skipped here; the bar at the bottom says whether the run can start, and starts it (Steffen 2026-12-22). */
export function FlowCheck({ flow, schema, canRelease, lastRun, busy, onStart, onRepeat, onRemove, onRemoveSchema, onSettings, onSaved }: {
  flow: Flow;
  schema: DataPointSchema | null;
  canRelease: boolean;
  /** Time and cost of the last run with this schema. */
  lastRun: string | null;
  busy: boolean;
  onStart: () => void;
  /** A company extracted before with the same schema and files: leave it out of this run, or take it back in. */
  onRepeat: (companyId: string, to: "skip" | "run") => void;
  /** A company leaves the study; true when it did. */
  onRemove: (companyId: string) => Promise<boolean>;
  /** The schema is taken off the study. */
  onRemoveSchema: () => void;
  /** The settings template and its overrides changed (the cost limit); rejects when they were not stored. */
  onSettings: (profile: string, overrides: ArgusProfileOverrides) => Promise<unknown>;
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
  const picked = profiles ? pickedProfile(profiles, flow.settings.profile) : undefined;
  const settings = picked && effectiveSettings(picked.settings, flow.settings.overrides ?? NO_OVERRIDES);
  const appSettings = useAppSettings(settings);

  const kept = flow.files.filter((f) => f.state === "kept" && f.content_key);
  const withDoc = new Set(kept.map((f) => f.company_id));
  const repeatRows = new Map(flow.repeat_rows.filter((r) => r.kind === "same").map((r) => [r.company_id, r]));
  const rows = flow.companies.map((c) => ({
    id: c.company_id,
    name: c.name,
    sector: c.sector ?? "",
    documents: withDoc.has(c.company_id) ? kept.filter((f) => f.company_id === c.company_id).length : 0,
    before: repeatRows.get(c.company_id),
    skipped: flow.repeat[c.company_id] === "skip" && repeatRows.has(c.company_id),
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

  const [only, setOnly] = useState<"all" | "none">("all");
  const [limit, setLimit] = useState(PAGE);
  const base = only === "none" && without.length > 0 ? without : rows;
  const { shown, search } = useListSearch(base, (r) => `${r.name} ${r.sector}`, "Search company or sector");
  const [cost, setCost] = useState<string | null>(null); // what is typed in the cost field, until the answer to its save is there
  const [costError, setCostError] = useState("");
  const costNow = settings?.cost_limit_usd;
  const costSave = useRef<Promise<boolean>>(Promise.resolve(true));
  const costField = useRef<HTMLInputElement>(null);
  /** Stores the typed limit; false when it is not allowed or could not be stored, then it stays in the field with its reason. */
  const saveCost = () => {
    const n = Number(cost);
    const store = async () => {
      if (cost === null || !picked || !settings) return true;
      if (cost.trim() === "" || !Number.isFinite(n) || n < 0.01) {
        setCostError("The limit must be at least 0.01");
        return false;
      }
      setCostError("");
      try {
        if (n !== costNow) await onSettings(picked.name, nextOverrides(picked.settings, flow.settings.overrides ?? NO_OVERRIDES, { cost_limit_usd: n }));
      } catch (err) {
        setCostError(failedLine(err, () => "The limit could not be saved. Try again."));
        return false;
      }
      setCost(null);
      return true;
    };
    costSave.current = store();
    return costSave.current;
  };
  /** Start never runs with another limit than the one typed: it waits for the save, and stops when there was none. */
  const go = async () => {
    if (cost !== null && !(await costSave.current) && !(await saveCost())) return costField.current?.focus(); // the limit is what stops Start, so that is where to go
    onStart();
  };
  const remove = async (id: string, next: string | undefined) => {
    if (!(await onRemove(id)) || !next) return;
    requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-company="${CSS.escape(next)}"] [data-remove]`)?.focus()); // the next row's button, not the page
  };

  return (
    <section aria-label="Check" className="flow-check">
      <StartBar flow={flow} busy={busy} onSaved={onSaved} start={!started ? <button type="button" className="flow-start-go" disabled={busy || missing.length > 0} aria-busy={busy} onClick={() => void go()}><Icon name="Start" />Start</button>
        : flow.run_id && <a className="button-link secondary" href={`#/argus/glasbox/${encodeURIComponent(flow.run_id)}`}>Open progress</a>}>
          {started ? (
            <>
              <strong>This extraction has started</strong>
              <span>Make a new study to run it with other companies or settings.</span>
            </>
          ) : missing.length === 0 ? (
            <>
              <strong>Ready to start</strong>
              <span>{counted(read.length, "company", "companies")}, {counted(kept.filter((f) => read.some((r) => r.id === f.company_id)).length, "document", "documents")}{without.length > 0 && <span className="await-text">{GAP}{counted(without.length, "company has no document", "companies have no document")} and {without.length === 1 ? "is" : "are"} left out, because a company without a kept document is not read</span>}</span>
              {note && <span>{note}</span>}
            </>
          ) : (
            <>
              <strong>Not ready yet</strong>
              <span>Something is still missing: {missing.join(", ")}.</span>
            </>
          )}
      </StartBar>
      <div className="flow-check-cols">
        <div className="flow-check-list">
          <div className="flow-check-head">
            <h2>Companies</h2>
            <span className="muted">{counted(rows.length, "company", "companies")}{without.length > 0 && <>{GAP}{without.length.toLocaleString("en-US")} without a report yet</>}</span>
          </div>
          <div className="flow-check-tools">
            {search}
            {without.length > 0 && (
              <span className="chips" role="group" aria-label="Show">
                <button type="button" aria-pressed={only === "all"} onClick={() => { setOnly("all"); setLimit(PAGE); }}>All</button>
                <button type="button" aria-pressed={only === "none"} onClick={() => { setOnly("none"); setLimit(PAGE); }}>No report yet</button>
              </span>
            )}
            <a className="button-link secondary" href={flowHref(flow.flow_id, 1)}><Icon name="Edit" />Change list</a>
          </div>
          <div
            className="scroll-box flow-check-table"
            role="region"
            aria-label="Companies in this run"
            tabIndex={0}
            onScroll={(e) => { const b = e.currentTarget; if (b.scrollTop + b.clientHeight >= b.scrollHeight - 80) setLimit((n) => (n < shown.length ? n + PAGE : n)); }}
          >
            <table className="plain-table phone-rows">
              <thead><tr><th scope="col">Company</th><th scope="col">Sector</th><th scope="col">Report</th><th scope="col" aria-label="Actions" /></tr></thead>
              <tbody>
                {shown.slice(0, limit).map((r, i) => (
                  <tr key={r.id} data-company={r.id}>
                    <td data-name>{r.name}</td>
                    <td data-label="Sector" className="muted">{r.sector}</td>
                    <td data-label="Report" className={r.documents ? undefined : "await-text"}>{r.documents ? (r.skipped ? "On file, skipped" : "On file") : "None"}</td>
                    <td data-do><span className="flow-check-actions">
                      {r.before && !started && (
                        <Menu label="…" name={`Actions for ${r.name}`} className="link-button" align="right" disabled={busy}>
                          <MenuLink href={`#/review/extraction/${encodeURIComponent(r.before.run_id)}`}>Extracted {priorDay(r.before)}{GAP}{r.before.approved} approved, {r.before.waiting} waiting</MenuLink>
                          <MenuItem onClick={() => onRepeat(r.id, r.skipped ? "run" : "skip")}>{r.skipped ? "Run again" : "Skip"}</MenuItem>
                        </Menu>
                      )}
                      {r.before && started && <a href={`#/review/extraction/${encodeURIComponent(r.before.run_id)}`} className="muted" title={`${r.before.approved} approved, ${r.before.waiting} waiting`}>Extracted {priorDay(r.before)}</a>}
                      {!started && <button type="button" className="link-button" data-remove disabled={busy} aria-busy={busy} aria-label={`Remove ${r.name}`} title={`Remove ${r.name}`} onClick={() => void remove(r.id, (shown[i + 1] ?? shown[i - 1])?.id)}><Icon name="Reject" /></button>}
                    </span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div className="flow-check-side">
          <section className="flow-check-card" data-box="card" aria-label="What to extract">
            <h2><Icon name="Settings" />What to extract</h2>
            <p className="flow-check-name">{schema ? versioned(schema.name, version) : choice ? "—" : "Not chosen yet"}</p>
            {choice && <p className="muted">{schema ? counted(schema.fields?.length ?? 0, "field", "fields") : "—"}{GAP}Rules: {rulesLine(flow)}</p>}
            <dl className="flow-check-settings">
              {choice && <div><dt>Version</dt><dd>{version ?? "—"}{schema?.release_flag ? ", released" : ""}</dd></div>}
              <div><dt>Settings</dt><dd>{picked?.name ?? flow.settings.profile ?? "Standard"}</dd></div>
            </dl>
            {!started && (
              <div className="flow-check-card-buttons">
                {choice && <button type="button" className="secondary" disabled={busy} onClick={onRemoveSchema}>Remove</button>}
                <a className="button-link secondary" href={flowHref(flow.flow_id, 3)}>Change</a>
              </div>
            )}
          </section>
          <section className="flow-check-card" data-box="card" aria-label="Cost">
            <h2><Icon name="Finance" />Cost</h2>
            <label className="flow-check-cost">
              <span className="muted">Stop at (USD)</span>
              <input
                ref={costField}
                type="number" inputMode="decimal" min={0.01} step={1}
                value={cost ?? (costNow ?? "")}
                disabled={started || !settings}
                aria-invalid={costError ? true : undefined}
                aria-describedby={costError ? "flow-cost-error" : undefined}
                onChange={(e) => { setCost(e.target.value); setCostError(""); }}
                onBlur={() => void saveCost()}
                onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
              />
            </label>
            {costError && <p id="flow-cost-error" className="error-text" role="alert">{costError}</p>}
            {lastRun && <p className="muted">{lastRun}</p>}
          </section>
        </div>
      </div>
      <Fold title="All settings" summary="What the run uses, in words">
        <dl className="flow-check-settings">
          <div><dt>Settings template</dt><dd>{picked?.name ?? flow.settings.profile ?? "Standard"}</dd></div>
          <div><dt>Speed</dt><dd>{flow.settings.batch ? "Batch" : "Live"}</dd></div>
          {SETTING_ROWS.map((row) => <div key={row.key}><dt>{row.label}{row.key === "cost_limit_usd" && " (USD)"}</dt><dd>{settings ? settingText(row, settings[row.key], appSettings) : "—"}</dd></div>)}
        </dl>
      </Fold>
    </section>
  );
}
