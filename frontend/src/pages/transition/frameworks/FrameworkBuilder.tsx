import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { ScreenHead } from "../../../components/ScreenHead";
import { BLANK_FIELDS, PILLARS, fieldsOf, frameworksApi, useSchemaChoices, type Fields, type Framework } from "../../../lib/frameworks";
import { useMe } from "../../../lib/reviewer";
import { BarriersStep } from "./BarriersStep";
import { RatifyStep } from "./RatifyStep";
import { RulesStep } from "./RulesStep";
import { SchemaStep } from "./SchemaStep";
import { ScoringStep } from "./ScoringStep";
import { ThemeStep } from "./ThemeStep";

const STEPS = ["Theme", "Schema", "Barriers", "Scoring", "Rules", "Ratify and publish"];
const message = (err: unknown) => (err as Error).message;
const sameFields = (a: Fields, b: Fields) => JSON.stringify(a) === JSON.stringify(b);

/** The pillars as saved: a criterion nobody typed into is dropped. */
const withoutBlanks = (f: Fields): Fields => ({
  ...f, pillars: { ...f.pillars, ...Object.fromEntries(PILLARS.map(([key]) => [key, f.pillars[key].filter((c) => c.trim())])) },
});

/** `#/transition/frameworks/<id>` (and `/new`): six steps that turn a theme into a framework, saved as one draft version. */
export function FrameworkBuilder({ frameworkId }: { frameworkId: string | null }) {
  const navigate = useNavigate();
  const location = useLocation();
  const qc = useQueryClient();
  const me = useMe();
  const choices = useSchemaChoices();
  const [version, setVersion] = useState<Framework | null>(null);
  const [fields, setFields] = useState<Fields>(BLANK_FIELDS);
  const returned = new URLSearchParams(location.search);
  const [step, setStep] = useState(returned.has("schema") && returned.has("draft") ? 1 : 0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const adopt = (doc: Framework) => {
    setVersion(doc);
    setFields(fieldsOf(doc));
    void qc.invalidateQueries({ queryKey: ["frameworks"] });
  };

  // Open the newest version of the framework in the address; `new` starts blank. After the first save the address
  // names the new framework and `version` already holds it, so nothing is loaded twice.
  useEffect(() => {
    if (!frameworkId) {
      setVersion(null);
      setFields(BLANK_FIELDS);
      setStep(0);
      return;
    }
    if (version?.framework_id === frameworkId) return;
    let current = true;
    frameworksApi.get(frameworkId).then((doc) => current && (adopt(doc), setLoadError(null)), (err) => current && setLoadError(message(err)));
    return () => { current = false; };
  }, [frameworkId]);

  const canEdit = !!me && me.role !== "viewer" && (!version || (version.status === "draft" && version.author === me.user_id));
  const locked = !canEdit;

  // Back from the Schema Workbench with a saved draft (`?schema=&draft=`): point the framework at the schema, take the
  // document's title as the standard when none is named, and clean the address. Once per address.
  const handled = useRef("");
  useEffect(() => {
    const schema = returned.get("schema");
    const draft = returned.get("draft");
    if (!schema || !draft || !version || locked || version.framework_id !== frameworkId || handled.current === location.search) return;
    handled.current = location.search;
    void run(async () => {
      let title: string | null = null;
      try {
        title = (await api.getSchemaDraft(draft)).document.title;
      } catch {
        // The schema is still applied; the standard can be typed in step 1.
      }
      const base = fieldsOf(version);
      adopt(await frameworksApi.save(version, { ...base, schema_id: schema, standards: base.standards.length || !title ? base.standards : [title] }));
      navigate(location.pathname, { replace: true });
    });
  }, [version, location.search]); // eslint-disable-line react-hooks/exhaustive-deps -- runs when the version or the address changes

  const save = async (): Promise<Framework | null> => {
    if (locked) return version;
    const clean = withoutBlanks(fields);
    if (!version) {
      const doc = await frameworksApi.create(clean);
      adopt(doc);
      navigate(`/transition/frameworks/${doc.framework_id}`, { replace: true });
      return doc;
    }
    if (sameFields(fieldsOf(version), clean)) return version;
    const doc = await frameworksApi.save(version, clean);
    adopt(doc);
    return doc;
  };

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  };

  const goTo = (to: number) => run(async () => { await save(); setStep(to); });
  const act = (what: "submit" | "ratify" | "return") => run(async () => {
    const saved = await save();
    if (!saved) return;
    adopt(await frameworksApi[what === "return" ? "sendBack" : what](saved));
  });
  const editAsNewVersion = () => run(async () => adopt(await frameworksApi.newVersion(version!.framework_id)));

  const name = version?.name ?? "New framework";
  const set = (patch: Partial<Fields>) => setFields((f) => ({ ...f, ...patch }));
  const stepProps = { fields, set, locked };
  return (
    <div className="page ti-page scr-page fw-page">
      <ScreenHead
        crumbs={[["Frameworks", "#/transition/frameworks"], [name]]}
        title={name}
        lead="Turn a theme into an assessment: pick the theme, say what to read, what blocks it, how to score and what to watch."
      />
      {loadError && <p className="error-text" role="alert">The framework could not be loaded: {loadError}</p>}
      {!loadError && frameworkId && !version && <p className="muted" role="status">Loading the framework…</p>}
      {(version || !frameworkId) && (
        <div className="fw-builder">
          <nav aria-label="Steps" className="fw-steps">
            <ol>
              {STEPS.map((label, i) => (
                <li key={label}>
                  <button type="button" aria-current={i === step ? "step" : undefined} disabled={busy} onClick={() => goTo(i)}>
                    <span className="fw-n">{i + 1}</span> {label}
                  </button>
                </li>
              ))}
            </ol>
          </nav>
          <div className="fw-step">
            {version && version.status !== "draft" && version.status !== "to_ratify" && me && me.role !== "viewer" && (
              <p className="fw-lock">
                {version.status === "live" ? "This version is live and cannot be edited." : "This version is retired."}{" "}
                <button type="button" className="secondary" disabled={busy} onClick={editAsNewVersion}>Edit as new version</button>
              </p>
            )}
            {step === 0 && <ThemeStep {...stepProps} />}
            {step === 1 && <SchemaStep {...stepProps} choices={choices} draftFrom={canEdit && version ? { frameworkId: version.framework_id, name: version.name } : undefined} />}
            {step === 2 && <BarriersStep {...stepProps} />}
            {step === 3 && <ScoringStep {...stepProps} />}
            {step === 4 && <RulesStep {...stepProps} />}
            {step === 5 && (
              <RatifyStep fields={fields} version={version} me={me} busy={busy} error={error}
                schemaName={choices?.find((c) => c.id === fields.schema_id)?.name ?? fields.schema_id ?? undefined} act={act} />
            )}
            {step !== 5 && error && <p className="error-text" role="alert">{error}</p>}
            <div className="fw-nav">
              {step > 0 && <button type="button" className="secondary" disabled={busy} onClick={() => goTo(step - 1)}>Back</button>}
              {step < STEPS.length - 1 && <button type="button" disabled={busy} onClick={() => goTo(step + 1)}>Next: {STEPS[step + 1]}</button>}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
