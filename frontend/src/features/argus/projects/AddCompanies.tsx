import { useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { errorDetail } from "../../../lib/barrier";
import { projectApi, projectHref, projectKeys, projectQuery, projectResultsQuery } from "../../../lib/argusProjects";
import { companyListsQuery } from "../../../lib/sharedQueries";
import { useDebounced } from "../../../lib/useDebounced";
import type { ProjectSource, ResolvedCompanies } from "../../../types";
import { SearchList } from "./SearchList";
import type { SetupDraft } from "./setupDraft";
import { LoadError } from "../../../components/LoadError";

const THEMES = "themes"; // the project Theme Lab hands its themes to
type Named = { id: string; name: string };
type Choice = { key: string; name: string; count: number; source: ProjectSource };

const keyOf = (s: ProjectSource) => `${s.kind}/${s.id ?? ""}`;
const companies = (n: number) => `${n.toLocaleString("en")} ${n === 1 ? "company" : "companies"}`;

/** Lists or themes to tick, each with its number of companies. */
function SourceTable({ choices, chosen, onToggle }: { choices: Choice[]; chosen: ReadonlySet<string>; onToggle: (s: ProjectSource) => void }) {
  return (
    <table className="plain-table aprj-ticks">
      <tbody>
        {choices.map((c) => (
          <tr key={c.key}>
            <td><label><input type="checkbox" checked={chosen.has(c.key)} onChange={() => onToggle(c.source)} /> {c.name}</label></td>
            <td className="mono">{c.count.toLocaleString("en")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The single companies: the chosen ones first, then those of the portfolios; two letters search the whole register. */
function SingleCompanies({ ids, names, onToggle }: { ids: string[]; names: Map<string, string>; onToggle: (c: Named) => void }) {
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 250);
  const held = useQuery({ queryKey: ["argus", "held-companies"], queryFn: async () => unwrap(await typedApi.GET("/api/argus/held-companies")), staleTime: 300_000 });
  const hits = useQuery({ queryKey: ["companies", "search", q], queryFn: () => api.searchCompanies(q), enabled: q.length >= 2, placeholderData: keepPreviousData });
  const searching = typed.trim().length >= 2 && (typed.trim() !== q || hits.isFetching);
  const chosen = new Set(ids);
  const known = useMemo(() => {
    const own = ids.map((id) => ({ id, name: names.get(id) ?? held.data?.find((c) => c.id === id)?.name ?? id }));
    return [...own, ...(held.data ?? []).filter((c) => !ids.includes(c.id))];
  }, [ids, names, held.data]);
  const list: Named[] = q.length >= 2 ? (hits.data ?? known) : known; // what stood there stays until the answer is in
  const error = held.error ?? hits.error;
  return (
    <>
      {error && <LoadError what="The companies" error={error} />}
      <SearchList label="Companies" placeholder="Name, ticker or ISIN" items={list} text={(c) => c.name} onSearch={setTyped} searching={searching}>
        {(shown) => (
          <table className="plain-table aprj-ticks">
            <tbody>
              {shown.map((c) => <tr key={c.id}><td><label><input type="checkbox" checked={chosen.has(c.id)} onChange={() => onToggle({ id: c.id, name: c.name })} /> {c.name}</label></td></tr>)}
            </tbody>
          </table>
        )}
      </SearchList>
    </>
  );
}

function FileAnswer({ answer }: { answer: ResolvedCompanies }) {
  const lines = [...answer.not_found.map((l) => [l, "not found"]), ...answer.unclear.map((l) => [l, "more than one company"])];
  return (
    <div role="status">
      <p>{companies(answer.found.length)} from the file added to the choice.</p>
      {lines.length > 0 && (
        <ul className="wb-scroll aprj-lines" aria-label="Lines without a company" tabIndex={0}>
          {lines.map(([line, why], i) => <li key={i}>{line} <span className="aprj-need">{why}</span></li>)}
        </ul>
      )}
    </div>
  );
}

/** `#/argus/projects/<id>/setup/companies`: whole lists, themes and single companies to tick. It changes the draft of Setup; `Save` there stores it. */
export function AddCompanies({ draft }: { draft: SetupDraft }) {
  const { project } = draft;
  const id = project.project_id;
  const [sources, setSources] = useState(draft.now.sources);
  const [added, setAdded] = useState<Named[]>([]);
  const [hadSource] = useState(draft.now.sources.length > 0);
  const lists = useQuery(companyListsQuery);
  const themes = useQuery({ ...projectQuery(THEMES), enabled: id !== THEMES });
  const stored = useQuery(projectResultsQuery(id));
  const asked = useDebounced(sources, 250);
  const preview = useQuery({ queryKey: [...projectKeys.one(id), "preview", asked], queryFn: () => projectApi.previewSetup(id, asked), placeholderData: (p) => p });

  const names = useMemo(() => new Map([...(stored.data?.rows ?? []).map((c) => [c.company_id, c.name] as const), ...added.map((c) => [c.id, c.name] as const)]), [stored.data, added]);
  const chosen = new Set(sources.map(keyOf));
  const own = sources.find((s) => s.kind === "companies");
  const toggle = (s: ProjectSource) => setSources((all) => (all.some((x) => keyOf(x) === keyOf(s)) ? all.filter((x) => keyOf(x) !== keyOf(s)) : [...all, s]));
  const setSingle = (ids: string[]) => setSources((all) => {
    const others = all.filter((s) => s.kind !== "companies");
    return ids.length ? [...others, { kind: "companies", id: null, label: own?.label ?? "Own list", company_ids: ids, ratings: [] }] : others;
  });
  const single = own?.company_ids ?? [];

  const upload = useMutation({
    mutationFn: (file: File) => projectApi.resolveFile(id, file),
    onSuccess: (answer) => {
      setAdded((a) => [...a, ...answer.found.map((c) => ({ id: c.company_id, name: c.name }))]);
      setSingle([...new Set([...single, ...answer.found.map((c) => c.company_id)])]);
    },
  });
  const listChoices: Choice[] = (lists.data ?? []).map((l) => ({ key: `list/${l.id}`, name: l.name, count: l.companies, source: { kind: "list", id: l.id, label: l.name, company_ids: [], ratings: [] } }));
  const setup = themes.data?.setup;
  const themeChoices: Choice[] = (setup?.sources ?? []).filter((s) => s.kind === "theme" && setup!.themes_taken.includes(s.id ?? ""))
    .map((s) => ({ key: keyOf(s), name: s.label, count: s.company_ids.length, source: s }));
  const settled = asked === sources && !preview.isPlaceholderData;
  const count = preview.data?.companies ?? 0;
  const removing = hadSource && sources.length === 0; // everything unticked: the button empties the choice
  const error = lists.error ?? themes.error ?? preview.error;

  return (
    <div className="aprj-body">
      <p className="aprj-back"><a href={projectHref(id, "setup")}>← Setup</a> <strong>Add companies</strong></p>
      {error && <p className="error-text" role="alert">{errorDetail(error)}</p>}
      <div className="aprj-three">
        <section aria-labelledby="aprj-from-list">
          <h2 id="aprj-from-list" className="aprj-sub">From a portfolio or index</h2>
          <SearchList label="Portfolios and indices" alwaysSearch items={listChoices} text={(c) => c.name}>{(shown) => <SourceTable choices={shown} chosen={chosen} onToggle={toggle} />}</SearchList>
        </section>
        <section aria-labelledby="aprj-from-theme">
          <h2 id="aprj-from-theme" className="aprj-sub">From a theme</h2>
          <SearchList label="Themes" alwaysSearch items={themeChoices} text={(c) => c.name}>{(shown) => <SourceTable choices={shown} chosen={chosen} onToggle={toggle} />}</SearchList>
          <p className="muted">{id === THEMES ? "Theme Lab sends its themes here; take them on the overview." : themeChoices.length ? "Themes the project Themes has taken." : "The project Themes has taken no theme yet."}</p>
        </section>
        <section aria-labelledby="aprj-single">
          <h2 id="aprj-single" className="aprj-sub">Single companies</h2>
          <SingleCompanies ids={single} names={names} onToggle={(c) => { setAdded((a) => [...a, c]); setSingle(single.includes(c.id) ? single.filter((x) => x !== c.id) : [...single, c.id]); }} />
          <label className="field-label aprj-upload">
            Upload a list
            <input type="file" accept=".csv,.txt" disabled={upload.isPending} onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) upload.mutate(file); }} />
          </label>
          <p className="muted">CSV or text, one name, ticker, ISIN or registry id per line.</p>
          {upload.isPending && <p className="muted loading" role="status">Reading the file…</p>}
          {upload.isError && <p className="error-text" role="alert">{errorDetail(upload.error)}</p>}
          {upload.data && <FileAnswer answer={upload.data} />}
        </section>
      </div>
      <div className="page-sub aprj-foot">
        <p className="page-what">
          {preview.data ? <><strong>{companies(count)}</strong>{preview.data.duplicates > 0 && ` after removing ${preview.data.duplicates} ${preview.data.duplicates === 1 ? "duplicate" : "duplicates"}`}. {preview.data.without_report} without a report in ARP.</> : "Counting…"}
        </p>
        <div className="scr-actions">
          <a className="btn-ghost" href={projectHref(id, "setup")}>Cancel</a>
          <button type="button" className="primary-button" disabled={upload.isPending || (!removing && (!settled || !preview.data || count === 0))} onClick={() => { draft.edit({ sources }); window.location.hash = projectHref(id, "setup"); }}>{removing ? "Remove all companies" : count > 0 && settled ? `Add ${companies(count)}` : "Add companies"}</button>
        </div>
      </div>
    </div>
  );
}
