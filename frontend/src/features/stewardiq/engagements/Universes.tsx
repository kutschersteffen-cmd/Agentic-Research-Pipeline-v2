import { useState } from "react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { useListSearch } from "../../../lib/useListSearch";
import { useMe } from "../../../lib/reviewer";
import type { ProgrammeList } from "../../../types";
import { errorDetail } from "../proxybeacon/votes";
import { mergeUniverses, type MergeMode } from "../../../lib/engagements";
import { engagementKeys, universesApi } from "./api";
import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";
import { lastError } from "../../../lib/storing";

/** `#/engagements/universes`: the saved universes, the merged set of the ticked ones, and the form that defines one. */
export function Universes({ programmes }: { programmes: ProgrammeList["programmes"] }) {
  const [ticked, setTicked] = useState<string[]>([]);
  const [mode, setMode] = useState<MergeMode>("union");
  const [selected, setSelected] = useState<string | null>(null);
  const list = useListSearch(programmes, (p) => p.name, "Search universes");
  const tick = (id: string) => setTicked((t) => (t.includes(id) ? t.filter((x) => x !== id) : [...t, id]));

  return (
    <div className="eng-universes">
      <div>
        <section aria-labelledby="eng-saved">
          <h2 id="eng-saved">Saved universes ({programmes.length})</h2>
          {programmes.length === 0 && <p className="muted">None yet.</p>}
          {list.search}
          <ul className="eng-rows">
            {list.shown.map((p) => (
              <li key={p.programme_id} className="eng-programme">
                <input type="checkbox" aria-label={p.name} checked={ticked.includes(p.programme_id)} onChange={() => tick(p.programme_id)} />
                <button type="button" className="eng-pick" aria-current={selected === p.programme_id ? "true" : undefined} onClick={() => setSelected(p.programme_id)}>
                  <b>{p.name}</b>
                  <span>{p.confirmed} confirmed, {p.proposed} proposed</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="seg" role="group" aria-label="Combine">
            {(["union", "intersection"] as const).map((m) => (
              <button key={m} type="button" className="secondary" aria-pressed={mode === m} onClick={() => setMode(m)}>{m === "union" ? "Union" : "Intersection"}</button>
            ))}
          </div>
        </section>
        {ticked.length > 0 && <Merged programmes={programmes} ticked={ticked} mode={mode} />}
      </div>
      <Define programmes={programmes} selected={selected} onSelect={setSelected} />
    </div>
  );
}

function Merged({ programmes, ticked, mode }: { programmes: ProgrammeList["programmes"]; ticked: string[]; mode: MergeMode }) {
  const order = programmes.filter((p) => ticked.includes(p.programme_id));
  const details = useQueries({ queries: order.map((p) => ({ queryKey: engagementKeys.programme(p.programme_id), queryFn: () => universesApi.detail(p.programme_id) })) });
  const failed = details.find((d) => d.isError);
  const loaded = details.every((d) => d.data);
  const rows = loaded ? mergeUniverses(details.map((d) => d.data!), mode) : [];
  const list = useListSearch(rows, (r) => `${r.company} ${r.universes} ${r.status}`, "Search companies");
  return (
    <section aria-labelledby="eng-merged">
      <h2 id="eng-merged">Merged set ({rows.length})</h2>
      {failed && <LoadError what="The companies" error={failed.error} />}
      {loaded && rows.length === 0 && <p className="muted">None yet.</p>}
      {list.search}
      {rows.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Company</th><th>In universes</th><th>Status</th></tr></thead>
            <tbody>
              {list.shown.map((r) => (
                <tr key={r.issuer_id}><td>{r.company}</td><td>{r.universes}</td><td>{r.status}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Define({ programmes, selected, onSelect }: { programmes: ProgrammeList["programmes"]; selected: string | null; onSelect: (id: string) => void }) {
  const qc = useQueryClient();
  const canWrite = (useMe()?.role ?? "viewer") !== "viewer";
  const [name, setName] = useState("");
  const [add, setAdd] = useState<string[]>([]);
  const refresh = () => qc.invalidateQueries({ queryKey: engagementKeys.all });
  const create = useMutation({
    mutationFn: () => api.createProgramme(name.trim()),
    onSuccess: async (p) => {
      setName("");
      onSelect(p.programme_id);
      await refresh();
    },
  });
  const current = programmes.find((p) => p.programme_id === selected);
  const suggestions = useQuery({ queryKey: engagementKeys.suggestions(selected ?? ""), queryFn: () => universesApi.suggestions(selected!), enabled: !!current });
  const proposals = useListSearch(suggestions.data?.suggestions ?? [], (s) => `${s.company} ${s.issues.map((i) => i.fir_theme).join(" ")}`, "Search suggestions");
  const propose = useMutation({
    mutationFn: () => api.addProgrammeMembers(selected!, add),
    onSuccess: async () => {
      setAdd([]);
      await refresh();
    },
  });
  const confirm = useMutation({ mutationFn: () => universesApi.confirm(selected!), onSuccess: refresh });
  const refused = lastError(propose, confirm);

  return (
    <section aria-labelledby="eng-define">
      <h2 id="eng-define">Define a thematic universe</h2>
      {!canWrite && <p className="muted">Analysts and approvers define universes.</p>}
      {canWrite && (
        <form className="eng-form" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
          <label>Universe name<input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} /></label>
          <button type="submit" disabled={!name.trim() || create.isPending} aria-busy={create.isPending}><Icon name="Save" />Save</button>
          {create.isError && <p className="error-text" role="alert">{errorDetail(create.error)}</p>}
        </form>
      )}
      {current ? (
        <>
          <h3>{current.name}</h3>
          <h4>Suggestions</h4>
          {suggestions.isError && <LoadError what="The suggestions" error={suggestions.error} />}
          {suggestions.data?.suggestions.length === 0 && <p className="muted">None yet.</p>}
          {proposals.search}
          <ul className="eng-rows">
            {proposals.shown.map((s) => (
              <li key={s.issuer_id} className="eng-programme">
                <input type="checkbox" aria-label={s.company} checked={add.includes(s.issuer_id)} onChange={() => setAdd((a) => (a.includes(s.issuer_id) ? a.filter((x) => x !== s.issuer_id) : [...a, s.issuer_id]))} />
                <span><b>{s.company}</b><span>{s.issues.map((i) => i.fir_theme).join(", ")}</span></span>
              </li>
            ))}
          </ul>
          {canWrite && (
            <div className="eng-actions">
              <button type="button" disabled={add.length === 0 || propose.isPending} aria-busy={propose.isPending} onClick={() => propose.mutate()}>Propose</button>
              <button type="button" className="secondary" disabled={confirm.isPending} aria-busy={confirm.isPending} onClick={() => confirm.mutate()}><Icon name="Approve" />Confirm proposed</button>
            </div>
          )}
          {refused && <p className="error-text" role="alert">{errorDetail(refused)}</p>}
        </>
      ) : (
        <p className="muted">Select a universe to see its suggestions.</p>
      )}
    </section>
  );
}
