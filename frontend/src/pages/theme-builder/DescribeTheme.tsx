import { useIsMutating, useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { typedApi, unwrap } from "../../api/typedClient";
import { setLeaveGuard } from "../../lib/leaveGuard";
import { go, graphHref, stepHref } from "./address";
import { Failure, Field, FileDrop, Note, Pill, Section, SidePanel, StepPage, count, usePick, useRights } from "./parts";
import { aboutOf, refOf, saveDescription, useThemeAction, type Description, type ThemeState } from "./themeApi";
import { Icon } from "../../components/Icon";

type Source = ThemeState["sources"][number];
type Activity = { name: string; belongs: boolean };

const UPLOAD = ["theme-source-upload"];

export const activitiesOf = (t: ThemeState): Activity[] => [...t.activities.map((name) => ({ name, belongs: true })), ...t.not_in_theme.map((name) => ({ name, belongs: false }))];

/** The form a graph is built from: name, description, sources and what belongs to the theme. `theme` is a draft whose graph is built again. */
export function DescribeTheme({ theme, signal }: { theme: ThemeState | null; signal: { radar_id: string; label: string } | null }) {
  const { canEdit } = useRights();
  const [name, setName] = useState(theme?.name ?? signal?.label ?? "");
  const [description, setDescription] = useState(theme?.description ?? "");
  const [sources, setSources] = useState<Source[]>(theme?.sources ?? []);
  const [activities, setActivities] = useState<Activity[]>(theme ? activitiesOf(theme) : []);
  const [typed, setTyped] = useState<Activity>(NOTHING);
  // An activity that is typed but not added yet counts too: building the graph must not drop it.
  const all = isNew(typed, activities) ? [...activities, { ...typed, name: typed.name.trim() }] : activities;
  const upload = usePick<true>();
  const uploading = useIsMutating({ mutationKey: UPLOAD }) > 0; // a graph built now would miss the source
  const build = useThemeAction(
    (body: Description) => saveDescription(theme && refOf(theme), body),
    (t) => { setLeaveGuard(null); go(stepHref("graph", refOf(t))); },
  );
  const addSource = (s: Source) => setSources((all) => (all.some((x) => x.title === s.title && x.url === s.url) ? all : [...all, s]));
  const built = theme !== null && theme.boxes > 0;
  const waiting = theme?.status === "in_review";
  const form = JSON.stringify([name, description, sources, all]);
  const [opened] = useState(form);
  const changed = form !== opened;
  useEffect(() => {
    if (!changed) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    setLeaveGuard(() => window.confirm("Your changes are not saved yet: they are saved when you build the graph. Leave without them?"));
    return () => { window.removeEventListener("beforeunload", warn); setLeaveGuard(null); };
  }, [changed]);
  const ready = canEdit && !waiting && name.trim() && description.trim() && all.some((a) => a.belongs);
  return (
    <StepPage
      title="Theme Graph" theme={theme ?? undefined} name={name || undefined}
      intro="Every theme starts from a theme graph. Say what it is about and what does not belong. ARP builds the graph from this."
      actions={<>
        {!theme && <a className="button-link secondary" href={graphHref("choose", { signal: signal?.radar_id })}><Icon name="Back" />Back</a>}
        <button
          type="button" className={built && !changed ? "secondary" : undefined} disabled={!ready || uploading || build.isPending} aria-busy={uploading || build.isPending}
          onClick={() => build.mutate({ name: name.trim(), description: description.trim(), sources, activities: all, signal_id: theme?.signal_id ?? signal?.radar_id ?? null })}
        >
          {built ? "Build the graph again" : "Build the graph"}
        </button>
        {built && <a className="button-link" href={stepHref("activities", refOf(theme))}>Next: Activities</a>}
      </>}
    >
      <Failure of={build.error} />
      {theme?.build.state === "failed" && <Note tone="bad">The graph could not be built: {theme.build.error} Build the graph again.</Note>}
      {built && !waiting && theme.build.state !== "failed" && <Note tone="good">The graph is ready: {count(theme.boxes, "box", "boxes")}, {theme.boxes_open} to check. You see it under Activities.</Note>}
      {waiting && <Note tone="warn">This theme waits for approval. Take it back under Activities before you change it.</Note>}
      {signal && !theme && <Note>Started from the radar signal of the same name. The name is filled in, the rest is up to you.</Note>}
      <fieldset className="tb-form" disabled={!canEdit || waiting}>
        <Field label="Name"><input className="tb-short" value={name} onChange={(e) => setName(e.target.value)} placeholder="For example: Electrolyser makers" maxLength={200} /></Field>
        <Field label="What is this theme about?"><textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Two or three sentences in your own words" maxLength={4000} /></Field>
        <Sources name={name} sources={sources} onAdd={addSource} onRemove={(s) => setSources((all) => all.filter((x) => x !== s))} onUpload={() => upload.pick(true)} />
        <Section title="What belongs to it and what does not">
          {activities.length > 0 && <Activities rows={activities} onRemove={(a) => setActivities((all) => all.filter((x) => x !== a))} />}
          <AddActivity typed={typed} onType={setTyped} canAdd={isNew(typed, activities)} onAdd={() => { setActivities(all); setTyped(NOTHING); }} />
          {!all.some((a) => a.belongs) && <p className="muted">Add at least one activity that belongs to the theme to go on.</p>}
        </Section>
      </fieldset>
      {upload.picked && <UploadSource onAdd={(s) => { addSource(s); upload.close(); }} onClose={upload.close} />}
    </StepPage>
  );
}

function Sources({ name, sources, onAdd, onRemove, onUpload }: { name: string; sources: Source[]; onAdd: (s: Source) => void; onRemove: (s: Source) => void; onUpload: () => void }) {
  const find = useMutation({
    mutationFn: async () => unwrap(await typedApi.POST("/api/rd-lab/authority-sources/discover", { body: { theme_name: name.trim(), max_candidates: 8, rank: false } })).candidates,
  });
  const found = (find.data ?? []).filter((c) => !sources.some((s) => s.url === c.url));
  return (
    <Section title="Sources" actions={<>
      <button type="button" className="secondary" disabled={!name.trim() || find.isPending} aria-busy={find.isPending} onClick={() => find.mutate()}><Icon name="Search" />Find sources</button>
      <button type="button" className="secondary" onClick={onUpload}><Icon name="Upload" />Upload PDF</button>
    </>}>
      <Failure of={find.error} />
      {sources.length === 0 && <p className="muted">No sources yet. They are optional: ARP can find official documents for you, or you upload a PDF.</p>}
      {sources.length > 0 && <SourceTable label="Sources" rows={sources} action={(s) => <button type="button" className="secondary" aria-label={`Remove ${s.title}`} onClick={() => onRemove(s)}><Icon name="Remove" />Remove</button>} />}
      {find.data && (found.length > 0
        ? <>
            <SourceTable label="Documents found" rows={found.map((c) => ({ title: c.name, publisher: hostOf(c.url), url: c.url }))} action={(s) => <button type="button" className="secondary" aria-label={`Add ${s.title}`} onClick={() => onAdd(s)}><Icon name="Add" />Add</button>} />
            <p className="muted">ARP proposes, you decide. Only added documents are kept with the theme.</p>
          </>
        : <p className="muted">No other documents found.</p>)}
    </Section>
  );
}

function hostOf(url: string) {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; }
}

export function SourceTable({ label, rows, action }: { label: string; rows: Source[]; action?: (s: Source) => React.ReactNode }) {
  return (
    <div className="tb-table-wrap">
      <table className="tb-table" aria-label={label}>
        <thead><tr><th>Document</th><th className="tb-w-status">Publisher</th>{action && <th className="tb-w-action"><span className="visually-hidden">Action</span></th>}</tr></thead>
        <tbody>
          {rows.map((s) => (
            <tr key={`${s.title} ${s.url ?? s.file ?? ""}`}>
              <td>{s.url ? <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a> : s.title}</td>
              <td>{s.publisher}</td>
              {action && <td>{action(s)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Activities({ rows, onRemove }: { rows: Activity[]; onRemove?: (a: Activity) => void }) {
  return (
    <div className="tb-table-wrap">
      <table className="tb-table" aria-label="What belongs to the theme">
        <thead><tr><th>Activity</th><th className="tb-w-status">Belongs to the theme</th>{onRemove && <th className="tb-w-action"><span className="visually-hidden">Action</span></th>}</tr></thead>
        <tbody>
          {rows.map((a) => (
            <tr key={a.name}>
              <td>{a.name}</td>
              <td>{a.belongs ? <Pill tone="good">Yes</Pill> : <Pill>No</Pill>}</td>
              {onRemove && <td><button type="button" className="secondary" aria-label={`Remove ${a.name}`} onClick={() => onRemove(a)}><Icon name="Remove" />Remove</button></td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const NOTHING: Activity = { name: "", belongs: true };
const isNew = ({ name }: Activity, taken: Activity[]) => name.trim() !== "" && !taken.some((a) => a.name.toLowerCase() === name.trim().toLowerCase());

function AddActivity({ typed, onType, canAdd, onAdd }: { typed: Activity; onType: (a: Activity) => void; canAdd: boolean; onAdd: () => void }) {
  return (
    <div className="tb-fields">
      <Field label="Activity"><input value={typed.name} onChange={(e) => onType({ ...typed, name: e.target.value })} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (canAdd) onAdd(); } }} placeholder="For example: makes electrolysers" maxLength={200} /></Field>
      <Field label="Belongs to the theme"><select value={typed.belongs ? "yes" : "no"} onChange={(e) => onType({ ...typed, belongs: e.target.value === "yes" })}><option value="yes">Yes</option><option value="no">No</option></select></Field>
      <button type="button" className="secondary" disabled={!canAdd} onClick={onAdd}><Icon name="Add" />Add activity</button>
    </div>
  );
}

function UploadSource({ onAdd, onClose }: { onAdd: (s: Source) => void; onClose: () => void }) {
  const [publisher, setPublisher] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const send = useMutation({
    mutationKey: UPLOAD,
    mutationFn: async (f: File) => (await api.uploadAuthorityDocument(f)).path,
    onSuccess: (path, f) => onAdd({ title: f.name.replace(/\.pdf$/i, ""), publisher: publisher.trim(), url: null, file: path }),
  });
  return (
    <SidePanel title="Upload a source" onClose={onClose}>
      <p>ARP uses it when it proposes the graph.</p>
      <FileDrop label={file ? file.name : "Choose a PDF or drop it here"} busy={send.isPending} onFile={setFile} />
      <Field label="Publisher"><input value={publisher} onChange={(e) => setPublisher(e.target.value)} placeholder="For example: IEA" maxLength={200} /></Field>
      <Failure of={send.error} />
      <div className="tb-actions">
        <button type="button" disabled={!file || send.isPending} aria-busy={send.isPending} onClick={() => file && send.mutate(file)}><Icon name="Add" />Add source</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </SidePanel>
  );
}

/** What an approved theme's graph was built from. */
export function DescriptionView({ theme }: { theme: ThemeState }) {
  return (
    <>
      {aboutOf(theme) && <Section title="What is this theme about?"><p>{aboutOf(theme)}</p></Section>}
      <Section title="Sources">{theme.sources.length > 0 ? <SourceTable label="Sources" rows={theme.sources} /> : <p className="muted">No sources were added.</p>}</Section>
      <Section title="What belongs to it and what does not"><Activities rows={activitiesOf(theme)} /></Section>
    </>
  );
}
