import { useContext, useMemo, useRef, useState, type DragEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { FilterButton } from "../../components/workbench/FilterButton";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../../lib/contextPanel";
import { AskPanelContext } from "../../lib/useAskChat";
import { alertsQuery, groupsQuery, portfoliosQuery } from "./portfolioQueries";
import {
  SCOPE_LABEL, applyFilters, clientOf, distinct, liveAlertCounts, matchName, scopeMembers, sections, strategyOf,
  type Filters, type GroupBy, type PortfolioRef, type Scope,
} from "./portfolioRows";

const GROUP_BY: [GroupBy, string][] = [["none", "None"], ["strategy", "Strategy"], ["client", "Client"], ["groups", "My groups"]];

/** The Portfolios list (spec research-workbench, slice 4): the head (scope, Filter, Group by), a search over the names, a
 * drop zone that turns picked portfolios into a saved group, and one table of portfolios. `group` is a saved group's id: only its members show. */
export function Portfolios({ group }: { group: string | null }) {
  const queryClient = useQueryClient();
  const showPanel = useContext(PanelShowContext);
  const ask = useContext(AskPanelContext);
  const askRef = useRef(ask);
  askRef.current = ask;
  const portfolios = useQuery(portfoliosQuery);
  const groups = useQuery(groupsQuery);
  const alerts = useQuery(alertsQuery);
  const [scope, setScope] = useState<Scope>("all");
  const [by, setBy] = useState<GroupBy>("none");
  const [filters, setFilters] = useState<Filters>({ strategy: null, client: null });
  const [search, setSearch] = useState("");
  const [picking, setPicking] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [name, setName] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const all = portfolios.data ?? [];
  const groupList = groups.data ?? [];
  const members = { mine: scopeMembers(groupList, "mine"), team: scopeMembers(groupList, "team") };
  const count = { mine: members.mine.length, team: members.team.length, all: all.length };
  const open = group ? groupList.find((g) => g.group_id === group) : undefined;
  const inScope = open ? new Set(open.members ?? []) : scope === "all" ? null : new Set(members[scope]);
  const scoped = all.filter((p) => !inScope || inScope.has(p.portfolio_id));
  const rows = matchName(applyFilters(scoped, filters), search);
  const matches = matchName(all, search);
  const live = useMemo(() => liveAlertCounts(alerts.data ?? []), [alerts.data]);
  const byId = new Map(all.map((p) => [p.portfolio_id, p]));
  const selected = selectedId ? byId.get(selectedId) ?? null : null;

  const panelSelection = useMemo<PanelSelection | null>(() => {
    if (!selected) return null;
    const pid = encodeURIComponent(selected.portfolio_id);
    const alertCount = live.get(selected.portfolio_id) ?? 0;
    return {
      title: selected.name,
      detail: [strategyOf(selected), clientOf(selected)].filter(Boolean).join(" · ") || selected.portfolio_id,
      clearOnEscape: () => setSelectedId(null),
      actions: (
        <>
          <a className="btn-primary" href={`#/portfolios/${pid}`}>Open portfolio</a>
          <button
            type="button"
            className="secondary"
            onClick={() => askRef.current.about(
              { workspace: "stewardiq" },
              `Which companies in portfolio "${selected.name}" (${selected.portfolio_id}) have we engaged, on what themes, and what VOICE progress did they make?`,
              { skill: "voice-portfolio-stewardship", format: "portfolio_table" },
            )}
          >
            Ask Stewardship
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => askRef.current.about(
              { workspace: "data_hub" },
              `Run PCAF financed emissions and climate attribution for portfolio "${selected.name}" (${selected.portfolio_id}).`,
              { skill: "pcaf-climate-attribution", format: "portfolio_table", maxTurns: 3 },
            )}
          >
            Ask PCAF Climate
          </button>
        </>
      ),
      tabs: {},
      panes: [{
        id: "overview",
        label: "Summary",
        content: (
          <div className="run-tab">
            <dl className="run-facts">
              <dt>Strategy</dt><dd>{strategyOf(selected) || "—"}</dd>
              <dt>Client</dt><dd>{clientOf(selected) || "—"}</dd>
              <dt>Live alerts</dt><dd className="mono">{alertCount}</dd>
            </dl>
            <div className="run-links">
              <a href={`#/portfolios/${pid}/holdings`}>Holdings</a>
              <a href={`#/portfolios/${pid}/climate`}>Climate &amp; PCAF</a>
              <a href="#/portfolio-monitoring/monitoring">Alerts &amp; Rules</a>
              <a href="#/portfolio-monitoring/ask">Ask Portfolio</a>
            </div>
          </div>
        ),
      }],
    };
  }, [selected, live]);
  useContextSelection(panelSelection);

  const add = (id: string) => setPicked((cur) => (cur.includes(id) ? cur : [...cur, id]));
  const save = useMutation({
    mutationFn: () => api.createPortfolioGroup({ name: name.trim(), kind: "portfolios", members: picked }),
    onSuccess: () => {
      setPicked([]);
      setName("");
      void queryClient.invalidateQueries({ queryKey: groupsQuery.queryKey });
    },
  });
  const drag = (id: string) => (e: DragEvent) => e.dataTransfer.setData("text/plain", id);
  const drop = (e: DragEvent) => {
    e.preventDefault();
    const id = e.dataTransfer.getData("text/plain");
    if (byId.has(id)) add(id);
  };

  return (
    <div className="page wb-page" data-testid="portfolios">
      <header className="wb-head">
        <h1>Portfolios</h1>
        {/* The three scope radios sit straight in the head; the shared name groups them. */}
        {(["mine", "team", "all"] as Scope[]).map((s) => (
          <label key={s} className={!open && scope === s ? "wb-scope on" : "wb-scope"}>
            <input type="radio" name="scope" checked={!open && scope === s} onChange={() => { setScope(s); if (open) window.location.hash = "#/portfolios"; }} />
            {SCOPE_LABEL[s]} · {count[s]}
          </label>
        ))}
        <FilterButton groups={[
          { name: "Strategy", options: distinct(all.map(strategyOf)).map((v) => ({ value: v, label: v })), value: filters.strategy, onChange: (strategy) => setFilters((f) => ({ ...f, strategy })) },
          { name: "Client", options: distinct(all.map(clientOf)).map((v) => ({ value: v, label: v })), value: filters.client, onChange: (client) => setFilters((f) => ({ ...f, client })) },
        ]} />
        <label className="wb-groupby">
          Group by
          <select value={by} onChange={(e) => setBy(e.target.value as GroupBy)}>
            {GROUP_BY.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
      </header>
      <nav className="co-tabs" aria-label="Portfolio tools">
        <a href="#/portfolios" aria-selected="true">All portfolios</a>
        <a href="#/portfolio-monitoring/holdings" aria-selected="false">Holdings Intake</a>
        <a href="#/portfolio-monitoring/analytics" aria-selected="false">Analytics</a>
        <a href="#/portfolio-monitoring/emissions" aria-selected="false">Financed Emissions</a>
        <a href="#/portfolio-monitoring/profiles" aria-selected="false">Company Profiles</a>
        <a href="#/portfolio-monitoring/monitoring" aria-selected="false">Alerts &amp; Rules</a>
        <a href="#/portfolio-monitoring/ask" aria-selected="false">Ask Portfolio</a>
      </nav>
      {open && <p className="muted">Group {open.name}: {open.members?.length ?? 0} portfolios. <a href="#/portfolios">All portfolios</a></p>}

      <div className="wb-find">
        <input type="search" aria-label="Search portfolios" placeholder="Search portfolios by name" value={search} onChange={(e) => setSearch(e.target.value)} />
        <button type="button" aria-label="Show portfolios" aria-expanded={picking} onClick={() => setPicking(!picking)}>▾</button>
      </div>
      {picking && (
        <ul className="wb-pick" aria-label="Matching portfolios">
          {matches.map((p) => (
            <li key={p.portfolio_id} draggable onDragStart={drag(p.portfolio_id)}>
              <span>{p.name}</span>
              {picked.includes(p.portfolio_id) ? <span className="muted">added</span> : <button type="button" onClick={() => add(p.portfolio_id)}>Add</button>}
            </li>
          ))}
          {matches.length === 0 && <li className="muted">No portfolio matches.</li>}
        </ul>
      )}

      <section aria-label="New group" className="wb-newgroup" onDragOver={(e) => e.preventDefault()} onDrop={drop}>
        {picked.length === 0 ? <span className="muted">Drag portfolios here from the list or the table, or press Add.</span> : (
          <ul>
            {picked.map((id) => (
              <li key={id}>
                {byId.get(id)?.name ?? id}
                <button type="button" aria-label={`Remove ${byId.get(id)?.name ?? id}`} onClick={() => setPicked((cur) => cur.filter((x) => x !== id))}>×</button>
              </li>
            ))}
          </ul>
        )}
        <div className="wb-newgroup-save">
          <input aria-label="Group name" placeholder="Group name" value={name} onChange={(e) => setName(e.target.value)} />
          <button type="button" disabled={!name.trim() || picked.length === 0 || save.isPending} onClick={() => save.mutate()}>Save group</button>
        </div>
        {save.isError && <p className="error-text" role="alert">{(save.error as Error).message}</p>}
      </section>

      {portfolios.isError && <p className="error-text" role="alert">{(portfolios.error as Error).message}</p>}
      {portfolios.isPending && <p className="muted" role="status">Loading…</p>}
      {portfolios.data && rows.length === 0 && <p className="muted" role="status">No portfolios match.</p>}
      {rows.length > 0 && (
        <div className="table-wrap">
          <table className="data-table pf-table">
            <thead><tr><th>Portfolio</th><th>Strategy</th><th>Client</th><th className="r">Alerts</th></tr></thead>
            <tbody>
              {sections(rows, by, groupList).flatMap((s) => [
                ...(by === "none" ? [] : [<tr key={`g:${s.label}`} className="pf-grouprow"><th colSpan={4} scope="colgroup">{s.label} <span className="muted">· {s.rows.length}</span></th></tr>]),
                ...s.rows.map((p) => (
                  <Row
                    key={`${s.label}:${p.portfolio_id}`}
                    p={p}
                    alerts={live.get(p.portfolio_id) ?? 0}
                    selected={selectedId === p.portfolio_id}
                    onDrag={drag(p.portfolio_id)}
                    onSelect={() => { setSelectedId(p.portfolio_id); showPanel(); }}
                  />
                )),
              ])}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Row({ p, alerts, selected, onDrag, onSelect }: { p: PortfolioRef; alerts: number; selected: boolean; onDrag: (e: DragEvent) => void; onSelect: () => void }) {
  return (
    <tr draggable aria-selected={selected} onDragStart={onDrag} onClick={onSelect}>
      <td><a href={`#/portfolios/${encodeURIComponent(p.portfolio_id)}`} onClick={(e) => e.stopPropagation()}>{p.name}</a></td>
      <td>{strategyOf(p) || "—"}</td>
      <td>{clientOf(p) || "—"}</td>
      <td className="r">{alerts || "—"}</td>
    </tr>
  );
}
