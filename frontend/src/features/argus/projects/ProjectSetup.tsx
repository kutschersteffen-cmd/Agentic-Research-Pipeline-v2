import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { DOC_KINDS, missingCompanies, missingSchema, projectHref } from "../../../lib/argusProjects";
import { ReadinessSection, ReviewSection, SchemaChecks } from "../../../pages/ArgusProjectRules";
import { SettingsTable } from "../../../pages/ArgusProjectSettings";
import { companyListsQuery } from "../../../lib/sharedQueries";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import type { Project, ProjectSource } from "../../../types";
import { AddCompanies } from "./AddCompanies";
import { SchemaCompare } from "./SchemaCompare";
import { SchemaSection } from "./SchemaSection";
import { SearchList } from "./SearchList";
import type { ProjectParts } from "./projectParts";
import { MAIN, sourceKey, useSetupDraft, type SetupDraft, type SetupSection } from "./setupDraft";
import { useCanEdit } from "./useCanEdit";
import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";

function Section({ id, title, what, error, children }: { id: string; title: string; what: string; error?: string; children: ReactNode }) {
  return (
    <section className="aprj-set" aria-labelledby={`aprj-set-${id}`}>
      <div><h2 id={`aprj-set-${id}`}>{title}</h2><p className="muted">{what}</p></div>
      <div className="aprj-set-body">
        {error && <p className="error-text" role="alert">{error}</p>}
        {children}
      </div>
    </section>
  );
}

function CompaniesPart({ draft, disabled }: { draft: SetupDraft; disabled: boolean }) {
  const { project, now, edit } = draft;
  const lists = useQuery(companyListsQuery);
  const waits = (s: ProjectSource) => project.project_id === "themes" && s.kind === "theme" && !project.setup.themes_taken.includes(s.id ?? "");
  const count = (s: ProjectSource) => (s.kind === "list" ? lists.data?.find((l) => l.id === s.id)?.companies : s.company_ids.length);
  return (
    <>
      {now.sources.length === 0 && draft.own.bonds.length === 0 && <p className="aprj-need">Choose companies first.</p>}
      {now.sources.length > 0 && (
        <SearchList label="Sources of companies" items={now.sources} text={(s) => s.label}>
          {(shown) => (
            <table className="plain-table">
              <thead><tr><th scope="col">Source</th><th scope="col">Companies</th><th scope="col"><span className="visually-hidden">Remove</span></th></tr></thead>
              <tbody>
                {shown.map((s) => (
                  <tr key={sourceKey(s)}>
                    <td>{s.label} <small className="muted">{{ list: "Portfolio or index", theme: "Theme", companies: "Single companies" }[s.kind]}</small>{waits(s) && <> <small className="aprj-need">New, not taken yet</small></>}</td>
                    <td className="mono">{count(s) ?? ""}</td>
                    <td>{!disabled && <button type="button" className="btn-ghost" aria-label={`Remove ${s.label}`} onClick={() => edit({ sources: now.sources.filter((x) => x !== s) })}><Icon name="Remove" />Remove</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </SearchList>
      )}
      {!disabled && <p><a href={projectHref(project.project_id, "setup/companies")}>Add companies</a></p>}
    </>
  );
}

function DocumentsPart({ draft, disabled }: { draft: SetupDraft; disabled: boolean }) {
  const { now, edit } = draft;
  const label = (kind: string) => DOC_KINDS.find(([v]) => v === kind)?.[1] ?? kind;
  const free = DOC_KINDS.filter(([v]) => !now.kinds.includes(v));
  return (
    <>
      <table className="plain-table">
        <thead><tr><th scope="col">Kind</th><th scope="col"><span className="visually-hidden">Remove</span></th></tr></thead>
        <tbody>
          {now.kinds.map((k) => (
            <tr key={k}>
              <td>{label(k)}</td>
              <td>{!disabled && <button type="button" className="btn-ghost" aria-label={`Remove ${label(k)}`} onClick={() => edit({ kinds: now.kinds.filter((x) => x !== k) })}><Icon name="Remove" />Remove</button>}</td>
            </tr>
          ))}
          {now.kinds.length === 0 && <tr><td colSpan={2}>Every kind of document ARP has</td></tr>}
        </tbody>
      </table>
      {!disabled && free.length > 0 && (
        <label className="field-label aprj-add-kind">
          Add a document kind
          <select value="" onChange={(e) => edit({ kinds: [...now.kinds, e.target.value as Project["document_kinds"][number]] })}>
            <option value="">Choose a kind</option>
            {free.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
      )}
      <fieldset className="aprj-choice" disabled={disabled}>
        <legend>Start a run</legend>
        <label><input type="radio" name="auto-run" checked={!now.autoRun} onChange={() => edit({ autoRun: false })} />By hand</label>
        <label><input type="radio" name="auto-run" checked={now.autoRun} onChange={() => edit({ autoRun: true })} />When a new report arrives</label>
      </fieldset>
    </>
  );
}

function ChecksPart({ draft, disabled }: { draft: SetupDraft; disabled: boolean }) {
  const { project, schemas, editSchema, schemaError } = draft;
  if (!project.schema_ref) return <p className="muted">The checks come with the schema.</p>;
  if (schemaError) return <LoadError what="The project's schema" error={schemaError} />;
  if (!schemas[MAIN]) return <p className="muted loading" role="status">Loading…</p>;
  return (
    <>
      <SchemaChecks schema={schemas[MAIN]} disabled={disabled} onChange={(next) => editSchema(MAIN, next)} />
      {project.addons.map((a) => schemas[a.addon_id] && <SchemaChecks key={a.addon_id} label={a.label} schema={schemas[a.addon_id]} disabled={disabled} onChange={(next) => editSchema(a.addon_id, next)} />)}
    </>
  );
}

function SaveBar({ draft }: { draft: SetupDraft }) {
  const { dirty, saving, saved, save, discard } = draft;
  return (
    <div className="page-sub">
      <p className="page-what">Changes apply to new runs only.{saved && !dirty && <span role="status"> Saved.</span>}</p>
      <div className="scr-actions">
        <button type="button" className="btn-ghost" disabled={!dirty || saving} onClick={discard}>Discard</button>
        <button type="button" className="primary-button" disabled={!dirty || saving} aria-busy={saving} onClick={save}><Icon name="Save" />Save</button>
      </div>
    </div>
  );
}

function SetupSections({ draft, disabled, own = [] }: { draft: SetupDraft; disabled: boolean; own: ProjectParts["setup"] }) {
  const { project, now, edit, errors, schemas } = draft;
  const error = (s: SetupSection) => errors[s];
  return (
    <div className="aprj-setup">
      {!disabled && <SaveBar draft={draft} />}
      {(missingCompanies(project) || missingSchema(project)) && <p className="aprj-need">A run cannot start yet.</p>}
      <Section id="companies" title="Companies" what="Whose reports to read" error={error("companies")}><CompaniesPart draft={draft} disabled={disabled} /></Section>
      <Section id="documents" title="Documents" what="What to read, and when" error={error("documents")}><DocumentsPart draft={draft} disabled={disabled} /></Section>
      <Section id="schema" title="Schema" what="Which fields to extract"><SchemaSection draft={draft} disabled={disabled} /></Section>
      {own.map(({ title, what, Part }, i) => (
        <Section key={title} id={`own-${i}`} title={title} what={what} error={i === 0 ? error("own") : undefined}><Part draft={draft} disabled={disabled} /></Section>
      ))}
      <Section id="checks" title="Checks" what="Applied to each value" error={error("checks")}><ChecksPart draft={draft} disabled={disabled} /></Section>
      <Section id="review" title="Review" what="What a person must see" error={error("review")}>
        {schemas[MAIN] ? (
          <>
            <ReviewSection fields={schemas[MAIN].fields} review={now.review} disabled={disabled} onChange={(review) => edit({ review })} />
            <ReadinessSection project={project} review={now.review} disabled={disabled} onChange={(review) => edit({ review })} />
          </>
        ) : <p className="muted">The review rules come with the schema.</p>}
      </Section>
      <Section id="settings" title="Settings" what="How the run works" error={error("settings")}><SettingsTable settings={now.settings} disabled={disabled} onChange={(settings) => edit({ settings })} /></Section>
    </div>
  );
}

/** `#/argus/projects/<id>/setup[/companies|schema]`: everything a run of the project depends on, on one page. */
export function ProjectSetup({ project, page, own }: { project: Project; page: string | undefined; own: ProjectParts["setup"] }) {
  const disabled = !useCanEdit();
  const draft = useSetupDraft(project);
  const setup = projectHref(project.project_id, "setup").slice(1);
  const { question } = useLeaveQuestion(draft.dirty, draft.discard, (path) => path === setup || path.startsWith(`${setup}/`));
  const shown = () => {
    if (page === "companies" && !disabled) return <AddCompanies draft={draft} />;
    if (page === "schema") return <SchemaCompare draft={draft} disabled={disabled} />;
    return <SetupSections draft={draft} disabled={disabled} own={own} />;
  };
  return <>{question}{shown()}</>;
}
