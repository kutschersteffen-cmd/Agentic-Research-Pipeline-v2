import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Modal } from "../../../components/Modal";
import { votingApi, votingKeys } from "./api";
import { FILED, showsFiled, type Votes } from "./cube";
import { FILTER_KEYS, type FilterKey, type Filters } from "./filters";
import { Caret, Menu, MenuItem } from "./Menu";
import { INDEX_FUND, type NameOf } from "./names";

export type Change = (filters: Filters) => void;
const same = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));

/** Whose votes are shown: our funds, some of them, a saved group, a legal entity, or the filed votes of the index fund. */
export function FundMenu({ votes, filters, onChange, onSay }: { votes: Votes; filters: Filters; onChange: Change; onSay: (text: string) => void }) {
  const client = useQueryClient();
  const groups = useQuery({ queryKey: votingKeys.fundGroups, queryFn: votingApi.fundGroups }).data ?? [];
  const [naming, setNaming] = useState(false);
  const filed = showsFiled(votes, filters);
  const chosen = filed ? [] : (filters.fund ?? []);
  const entity = filters.legal_entity?.[0];
  const entities = [...new Set(votes.funds.map((f) => f.legal_entity).filter((e): e is string => !!e))].sort();
  const nameOf = (id: string) => votes.funds.find((f) => f.fund_id === id)?.name ?? id;
  const choose = (change: Pick<Filters, "fund" | "legal_entity" | "source">) => onChange({ ...filters, fund: undefined, legal_entity: undefined, source: undefined, ...change });
  const group = groups.find((g) => same(g.fund_ids, chosen));
  const label = filed ? INDEX_FUND : entity ? entity : !chosen.length ? "All own funds" : group ? group.name : chosen.length === 1 ? nameOf(chosen[0]) : `${chosen.length} funds`;
  return (
    <>
      <Menu className="va-button va-wide" name={`Votes of: ${label}`} label={<><b>{label}</b><Caret /></>}>
        {(close) => (
          <>
            <p>Votes of</p>
            {votes.hasOwn && <MenuItem on={!filed && !chosen.length && !entity} onClick={() => { close(); choose({}); }}>All own funds</MenuItem>}
            {votes.hasOwn && groups.map((g) => <MenuItem key={g.name} on={!filed && group === g} hint={`own group, ${g.fund_ids.length} funds`} onClick={() => { close(); choose({ fund: g.fund_ids }); }}>{g.name}</MenuItem>)}
            {entities.length > 1 && entities.map((e) => <MenuItem key={e} on={entity === e} hint="legal entity" onClick={() => { close(); choose({ legal_entity: [e] }); }}>{e}</MenuItem>)}
            {votes.hasFiled && <MenuItem on={filed} hint="N-PX filing" onClick={() => { close(); choose(votes.hasOwn ? { source: [FILED] } : {}); }}>{INDEX_FUND}</MenuItem>}
            {votes.hasOwn && votes.funds.length > 0 && (
              <>
                <hr />
                <p>Choose funds</p>
                {votes.funds.map((f) => (
                  <label key={f.fund_id} className="va-check">
                    <input type="checkbox" checked={chosen.includes(f.fund_id)} onChange={(e) => choose({ fund: e.target.checked ? [...chosen, f.fund_id] : chosen.filter((id) => id !== f.fund_id) })} />
                    {f.name}
                  </label>
                ))}
                <hr />
                <MenuItem disabled={!chosen.length} onClick={() => { close(); setNaming(true); }}>Save the selection as fund group</MenuItem>
              </>
            )}
          </>
        )}
      </Menu>
      {naming && (
        <GroupForm funds={chosen.map(nameOf)} taken={groups.map((g) => g.name)} onClose={() => setNaming(false)}
          onSave={async (name) => {
            client.setQueryData(votingKeys.fundGroups, await votingApi.saveFundGroup({ name, fund_ids: chosen }));
            onSay("Fund group saved. It is now in the fund menu.");
          }} />
      )}
    </>
  );
}

function GroupForm({ funds, taken, onSave, onClose }: { funds: string[]; taken: string[]; onSave: (name: string) => Promise<void>; onClose: () => void }) {
  const [name, setName] = useState("My fund group");
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    const wanted = name.trim();
    if (!wanted) return setError("The group needs a name.");
    if (taken.includes(wanted)) return setError("A fund group with this name exists.");
    try {
      await onSave(wanted);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <Modal title="Save fund group" compact noClose onClose={onClose}>
      <form className="va-form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <p>{funds.join(", ")}</p>
        <label className="va-field">Name of the group<input type="text" value={name} autoFocus onFocus={(e) => e.target.select()} onChange={(e) => { setName(e.target.value); setError(null); }} /></label>
        {error && <p className="error-text" role="alert">{error}</p>}
        <div className="va-actions">
          <button type="submit" className="va-button va-main">Save group</button>
          <button type="button" className="va-button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  );
}

export function YearSwitch({ years, filters, onChange }: { years: string[]; filters: Filters; onChange: Change }) {
  const chosen = filters.year ?? [];
  return (
    <span className="wg-switch" role="group" aria-label="Year">
      <button type="button" aria-pressed={!chosen.length} onClick={() => onChange({ ...filters, year: undefined })}>All years</button>
      {years.map((y) => <button key={y} type="button" aria-pressed={chosen.includes(y)} onClick={() => onChange({ ...filters, year: [y] })}>{y}</button>)}
    </span>
  );
}

/** What has a control of its own beside the chips. */
const SHOWN_ELSEWHERE: FilterKey[] = ["year", "fund", "legal_entity"];

/** Every other filter as a chip; a click removes it. `withBox`: `Against management only` has a tick box beside the chips. */
export function Chips({ filters, names, onChange, withBox = false }: { filters: Filters; names: NameOf; onChange: Change; withBox?: boolean }) {
  const chips = FILTER_KEYS.filter((key) => !SHOWN_ELSEWHERE.includes(key)).flatMap((key) =>
    (filters[key] ?? []).map((value) => ({ id: `${key} ${value}`, label: names(key, value), without: { ...filters, [key]: filters[key]!.filter((v) => v !== value) } as Filters })));
  if (filters.against_only && !withBox) chips.push({ id: "against", label: "Against management only", without: { ...filters, against_only: undefined } });
  if (!chips.length) return null;
  const { year, fund, legal_entity, source } = filters;
  return (
    <span className="va-chips">
      {chips.map((c) => <button key={c.id} type="button" className="va-chip" aria-label={`Remove filter ${c.label}`} onClick={() => onChange(c.without)}>{c.label}<span aria-hidden="true">×</span></button>)}
      <button type="button" className="va-link" onClick={() => onChange({ year, fund, legal_entity, source })}>Clear filters</button>
    </span>
  );
}
