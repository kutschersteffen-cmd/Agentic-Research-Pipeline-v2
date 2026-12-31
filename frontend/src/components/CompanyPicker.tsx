import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import { outputLabels } from "./InputPicker";
import { Select } from "./ui/Select";

export type OneCompany = { name: string; ticker?: string; isin?: string; lei?: string; cik?: string };

export type CompanyForm = Record<"name" | "ticker" | "isin" | "lei" | "cik", string>;

/** The five inputs of one company: Name (required), Ticker, ISIN, LEI, CIK. */
export function CompanyFields({ value, onChange }: { value: CompanyForm; onChange: (v: CompanyForm) => void }) {
  return (
    <>
      {(["name", "ticker", "isin", "lei", "cik"] as const).map((k) => (
        <label key={k} className="field-label">
          {k === "name" ? "Name" : k.toUpperCase().replace("TICKER", "Ticker")}
          <input value={value[k]} required={k === "name"} onChange={(e) => onChange({ ...value, [k]: e.target.value })} />
        </label>
      ))}
    </>
  );
}

/** Companies in the page at first; more load when the list is scrolled to its end (spec new-screens, Many companies). */
const PAGE = 200;

/** The companies held in at least one portfolio, to tick and add together. Those already in the study are ticked and closed. */
function HeldCompanies({ busy, added, onAdd }: { busy: boolean; added: ReadonlySet<string>; onAdd: (ids: string[]) => Promise<boolean> }) {
  const list = useQuery({ queryKey: ["argus", "held-companies"], queryFn: async () => unwrap(await typedApi.GET("/api/argus/held-companies")), staleTime: 300_000 });
  const [q, setQ] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const all = list.data ?? [];
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = all.filter((c) => {
    const text = `${c.name} ${c.sector ?? ""} ${c.country ?? ""}`.toLowerCase();
    return words.every((w) => text.includes(w));
  });
  // "RWE" finds NORWEGIAN CRUISE LINE too: names that start with what was typed come first, the rest keeps its order.
  const typed = words.join(" ");
  const starts = (c: { name: string }) => c.name.toLowerCase().startsWith(typed);
  if (typed) shown.sort((a, b) => Number(starts(b)) - Number(starts(a)));
  const free = shown.filter((c) => !added.has(c.id));
  const allPicked = free.length > 0 && free.every((c) => picked.has(c.id));
  const toggle = (ids: string[], on: boolean) => {
    const next = new Set(picked);
    ids.forEach((id) => (on ? next.add(id) : next.delete(id)));
    setPicked(next);
  };
  return (
    <fieldset className="argus-held" aria-busy={list.isPending}>
      <legend className="visually-hidden">Single companies</legend>
      <div className="argus-held-bar">
        <input type="search" aria-label="Find a company" placeholder="Company, sector or country" value={q} onChange={(e) => { setQ(e.target.value); setLimit(PAGE); }} />
        <span className="muted" role="status">{list.data ? (shown.length === all.length ? `${all.length.toLocaleString("en")} companies` : `${shown.length.toLocaleString("en")} shown of ${all.length.toLocaleString("en")}`) : ""}</span>
      </div>
      <div className="argus-held-bar">
        <label>
          <input type="checkbox" checked={allPicked} disabled={!free.length} onChange={() => toggle(free.map((c) => c.id), !allPicked)} />
          Select all {shown.length.toLocaleString("en")}
        </label>
        <button
          type="button"
          className="secondary"
          disabled={busy || !picked.size} aria-busy={busy}
          onClick={async () => {
            if (await onAdd([...picked])) setPicked(new Set());
          }}
        >
          Add {picked.size === 0 ? "companies" : picked.size === 1 ? "1 company" : `${picked.size.toLocaleString("en")} companies`}
        </button>
      </div>
      <div className="argus-held-cols" aria-hidden="true"><span>Company</span><span>Sector</span><span>Country</span></div>
      <ul
        className="argus-held-list" aria-label="Companies in your portfolios" tabIndex={0}
        onScroll={(e) => { const b = e.currentTarget; if (b.scrollTop + b.clientHeight >= b.scrollHeight - 80) setLimit((n) => (n < shown.length ? n + PAGE : n)); }}
      >
        {shown.slice(0, limit).map((c) => (
          <li key={c.id}>
            <label>
              <input type="checkbox" checked={added.has(c.id) || picked.has(c.id)} disabled={added.has(c.id)} onChange={(e) => toggle([c.id], e.target.checked)} />
              <span className="argus-held-name">{c.name}</span>
              <span className="muted">{c.sector}</span>
              <span className="muted">{added.has(c.id) ? "Added" : c.country}</span>
            </label>
          </li>
        ))}
        {!shown.length && (
          <li className={list.isPending ? "muted loading" : "muted"} role="status">
            {list.isPending ? "Loading companies…" : list.isError ? "The companies could not be loaded." : all.length ? "No company matches." : "No portfolio holds a company yet."}
          </li>
        )}
      </ul>
    </fieldset>
  );
}

/** A whole index, portfolio or saved universe, chosen in one list and added together. */
function CompanyLists({ busy, onAddList, onUniverse }: { busy: boolean; onAddList: (id: string) => Promise<boolean>; onUniverse: (path: string) => Promise<boolean> }) {
  const lists = useQuery({ queryKey: ["argus", "company-lists"], queryFn: async () => unwrap(await typedApi.GET("/api/argus/company-lists")), staleTime: 300_000 });
  const saved = useQuery({ queryKey: ["outputs", "universe"], queryFn: () => api.listOutputs("universe").then((r) => r.outputs) });
  const [pick, setPick] = useState("");
  const universes = saved.data ?? [];
  const names = outputLabels(universes);
  const groups = [
    { label: "Indices", items: (lists.data ?? []).filter((x) => x.kind === "index").map((x) => ({ value: `list:${x.id}`, name: x.name, count: x.companies as number | null })) },
    { label: "Portfolios", items: (lists.data ?? []).filter((x) => x.kind === "portfolio").map((x) => ({ value: `list:${x.id}`, name: x.name, count: x.companies as number | null })) },
    { label: "Saved universes", items: universes.map((o, i) => ({ value: `universe:${o.id}`, name: names[i], count: o.count ?? null })) },
  ];
  const chosen = groups.flatMap((g) => g.items).find((x) => x.value === pick);
  const counted = (n: number) => `${n.toLocaleString("en")} ${n === 1 ? "company" : "companies"}`;
  const loading = lists.isPending || saved.isPending;
  return (
    <div className="argus-lists">
      <label className="field-label" htmlFor="argus-company-list">Index, portfolio or saved universe</label>
      <div className="argus-held-bar">
        <Select id="argus-company-list" value={pick} disabled={busy} onChange={setPick} options={[
          { value: "", label: loading ? "Loading…" : "Choose one…" },
          ...groups.flatMap(({ label: group, items }) => (items.length || loading
            ? items.map((x) => ({ value: x.value, label: `${x.name}${x.count !== null && !x.name.includes("compan") ? ` · ${counted(x.count)}` : ""}`, group }))
            : [{ value: `none:${group}`, label: "None yet", disabled: true, group }])),
        ]} />
        <button
          type="button"
          className="secondary"
          disabled={busy || !chosen || chosen.count === 0} aria-busy={busy}
          onClick={async () => {
            if (await (pick.startsWith("list:") ? onAddList(pick.slice(5)) : onUniverse(pick.slice(9)))) setPick("");
          }}
        >
          Add {chosen?.count ? counted(chosen.count) : "companies"}
        </button>
      </div>
      {(lists.isError || saved.isError) && <p className="error-text" role="alert">{lists.isError ? "The indices and portfolios" : "The saved universes"} could not be loaded.</p>}
    </div>
  );
}

type Way = "search" | "list" | "upload" | "earlier";

/** The one way to bring companies into Argus (step 1): one way at a time, chosen on a switch. Search ticks single companies held in a
 * portfolio, Portfolio or index adds a whole list, Upload takes a file, Earlier extraction (`earlier`, only when there is one) loads a
 * study that was run before. The caller decides what each choice does. */
export function CompanyPicker({
  busy,
  added,
  onUpload,
  onUniverse,
  onAddList,
  onAddHeld,
  earlier,
}: {
  busy: boolean;
  added: ReadonlySet<string>; // central ids of the companies already in the study
  onUpload: (file: File) => void;
  onUniverse: (path: string) => Promise<boolean>; // false: it failed, so keep what was chosen
  onAddList: (id: string) => Promise<boolean>;
  onAddHeld: (ids: string[]) => Promise<boolean>;
  earlier?: ReactNode;
}) {
  const [chosen, setWay] = useState<Way>("search");
  const way = chosen === "earlier" && !earlier ? "search" : chosen;
  const ways: [Way, string][] = [["search", "Search"], ["list", "Portfolio or index"], ["upload", "Upload"], ...(earlier ? [["earlier", "Earlier extraction"] as [Way, string]] : [])];
  return (
    <section className="argus-add" aria-label="Add companies">
      <div className="seg" role="group" aria-label="Way to add companies">
        {ways.map(([w, label]) => <button key={w} type="button" aria-pressed={way === w} onClick={() => setWay(w)}>{label}</button>)}
      </div>
      {way === "search" && <HeldCompanies busy={busy} added={added} onAdd={onAddHeld} />}
      {way === "list" && <CompanyLists busy={busy} onAddList={onAddList} onUniverse={onUniverse} />}
      {way === "upload" && (
        <div className="argus-upload">
          <label className="field-label">
            Upload a list
            <input
              type="file"
              accept=".csv,.json"
              disabled={busy}
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) onUpload(file);
              }}
            />
          </label>
          <p className="help-text">CSV or JSON with the company name. ISIN, LEI or ticker help to match it.</p>
        </div>
      )}
      {way === "earlier" && earlier}
    </section>
  );
}
