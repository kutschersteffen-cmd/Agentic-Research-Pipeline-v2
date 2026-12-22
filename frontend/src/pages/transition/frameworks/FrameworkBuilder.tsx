import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { ScreenHead } from "../../../components/ScreenHead";
import { barriersApi } from "../../../lib/frameworkBarriers";
import { FRAMEWORK_STEPS as STEPS, frameworkPath, frameworkStepIn } from "../../../lib/frameworkSteps";
import { BLANK_FIELDS, fieldsOf, frameworksApi, templateCriteria, useSchemaChoices, type Fields, type Framework } from "../../../lib/frameworks";
import { useMe } from "../../../lib/reviewer";
import { BarriersStep } from "./BarriersStep";
import { RatifyStep } from "./RatifyStep";
import { RulesStep } from "./RulesStep";
import { SchemaStep } from "./SchemaStep";
import { ScoringStep } from "./ScoringStep";
import { ThemeStep } from "./ThemeStep";

const message = (err: unknown) => (err as Error).message;
const sameFields = (a: Fields, b: Fields) => JSON.stringify(a) === JSON.stringify(b);

/** `#/transition/frameworks/<id>[/<step>]` (and `/new`): six steps that turn a theme into a framework, saved as one draft version.
 * The step is in the address; the left pane's stepper links to each (spec workbench-shell 3.6). */
export function FrameworkBuilder({ frameworkId }: { frameworkId: string | null }) {
  const navigate = useNavigate();
  const location = useLocation();
  const qc = useQueryClient();
  const me = useMe();
  const choices = useSchemaChoices();
  const [version, setVersion] = useState<Framework | null>(null);
  const [fields, setFields] = useState<Fields>(BLANK_FIELDS);
  const returned = new URLSearchParams(location.search);
  const step = frameworkStepIn(location.pathname) ?? (returned.has("schema") && returned.has("draft") ? 1 : 0);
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
      return;
    }
    if (version?.framework_id === frameworkId) return;
    let current = true;
    frameworksApi.get(frameworkId).then((doc) => current && (adopt(doc), setLoadError(null)), (err) => current && setLoadError(message(err)));
    return () => { current = false; };
  }, [frameworkId]); // eslint-disable-line react-hooks/exhaustive-deps -- loads once per framework id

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
      navigate(frameworkPath(frameworkId, 1), { replace: true });
    });
  }, [version, location.search]); // eslint-disable-line react-hooks/exhaustive-deps -- runs when the version or the address changes

  // The criteria of a chosen template, created as proposals with the first save (spec design-studio-part2, slice 12).
  // Each one leaves the list when it is created, so a retry after an error adds only the rest.
  const pendingCriteria = useRef<ReturnType<typeof templateCriteria>>([]);
  const addTemplateCriteria = async (id: string) => {
    while (pendingCriteria.current.length) {
      await barriersApi.add(id, pendingCriteria.current[0]);
      pendingCriteria.current.shift();
    }
  };

  const save = async (): Promise<Framework | null> => {
    if (locked) return version;
    let doc = version;
    if (!doc) {
      doc = await frameworksApi.create(fields);
      adopt(doc);
      navigate(frameworkPath(doc.framework_id, step), { replace: true });
    } else if (!sameFields(fieldsOf(doc), fields)) {
      doc = await frameworksApi.save(doc, fields);
      adopt(doc);
    }
    await addTemplateCriteria(doc.framework_id);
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

  const goTo = (to: number) => run(async () => { const saved = await save(); navigate(frameworkPath(saved?.framework_id ?? frameworkId, to)); });

  // A step picked in the left pane's stepper is a plain link: when the step changes, save the draft's edits, or create the draft on `/new`.
  const shownStep = useRef(step);
  useEffect(() => {
    if (shownStep.current === step) return;
    shownStep.current = step;
    if (!locked && (version ? !sameFields(fieldsOf(version), fields) : !frameworkId)) void run(async () => { await save(); });
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps -- runs when the step changes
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
    <div className="page ti-page scr-page fw-page ds-page">
      <ScreenHead reportTitle
        crumbs={[["Frameworks", "#/transition/frameworks"], [name]]}
        title={name}
        lead="Turn a theme into an assessment: pick the theme, say what to read, what blocks it, how to score and what to watch."
      />
      {loadError && <p className="error-text" role="alert">The framework could not be loaded: {loadError}</p>}
      {!loadError && frameworkId && !version && <p className="muted" role="status">Loading the framework…</p>}
      {(version || !frameworkId) && (
        <div className="fw-builder">
          <div className="fw-step">
            {version && version.status !== "draft" && version.status !== "to_ratify" && me && me.role !== "viewer" && (
              <p className="fw-lock">
                {version.status === "live" ? "This version is live and cannot be edited." : "This version is retired."}{" "}
                <button type="button" className="secondary" disabled={busy} onClick={editAsNewVersion}>Edit as new version</button>
              </p>
            )}
            {step === 0 && <ThemeStep {...stepProps} onTemplate={(t) => { pendingCriteria.current = t ? templateCriteria(t) : []; }} />}
            {step === 1 && <SchemaStep {...stepProps} choices={choices} draftFrom={canEdit && version ? { frameworkId: version.framework_id, name: version.name } : undefined} />}
            {step === 2 && <BarriersStep frameworkId={version?.framework_id} fields={fields} set={set} locked={locked} />}
            {step === 3 && <ScoringStep {...stepProps} frameworkId={version?.framework_id} projectId={version?.project_id} />}
            {step === 4 && <RulesStep {...stepProps} />}
            {step === 5 && (
              <RatifyStep fields={fields} version={version} me={me} busy={busy} error={error} set={set} locked={locked}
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
