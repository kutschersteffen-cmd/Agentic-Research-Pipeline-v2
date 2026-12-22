import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { typedApi, unwrap } from "../api/typedClient";
import { InputPicker } from "./InputPicker";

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

/** The companies held in at least one portfolio, to tick and add together. Those already in the study are ticked and closed. */
function HeldCompanies({ busy, added, onAdd }: { busy: boolean; added: ReadonlySet<string>; onAdd: (ids: string[]) => Promise<boolean> }) {
  const list = useQuery({ queryKey: ["argus", "held-companies"], queryFn: async () => unwrap(await typedApi.GET("/api/argus/held-companies")), staleTime: 300_000 });
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const all = list.data ?? [];
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = all.filter((c) => {
    const text = `${c.name} ${c.sector ?? ""} ${c.country ?? ""}`.toLowerCase();
    return words.every((w) => text.includes(w));
  });
  const free = shown.filter((c) => !added.has(c.id));
  const allPicked = free.length > 0 && free.every((c) => picked.has(c.id));
  const toggle = (ids: string[], on: boolean) => {
    const next = new Set(picked);
    ids.forEach((id) => (on ? next.add(id) : next.delete(id)));
    setPicked(next);
  };
  return (
    <fieldset className="argus-held" aria-busy={list.isPending}>
      <legend>Companies in your portfolios</legend>
      <div className="argus-held-bar">
        <input type="search" aria-label="Find a company" placeholder="Name, sector or country" value={q} onChange={(e) => setQ(e.target.value)} />
        <label>
          <input type="checkbox" checked={allPicked} disabled={!free.length} onChange={() => toggle(free.map((c) => c.id), !allPicked)} />
          Select all {shown.length.toLocaleString("en")}
        </label>
        <button
          type="button"
          className="secondary"
          disabled={busy || !picked.size}
          onClick={async () => {
            if (await onAdd([...picked])) setPicked(new Set());
          }}
        >
          Add {picked.size === 1 ? "1 company" : `${picked.size.toLocaleString("en")} companies`}
        </button>
      </div>
      <ul className="argus-held-list" aria-label="Companies in your portfolios" tabIndex={0}>
        {shown.map((c) => (
          <li key={c.id}>
            <label>
              <input type="checkbox" checked={added.has(c.id) || picked.has(c.id)} disabled={added.has(c.id)} onChange={(e) => toggle([c.id], e.target.checked)} />
              <span>{c.name}</span>
              <span className="muted">{added.has(c.id) ? "Added" : [c.sector, c.country].filter(Boolean).join(" · ")}</span>
            </label>
          </li>
        ))}
        {!shown.length && (
          <li className="muted" role="status">
            {list.isPending ? "Loading companies…" : list.isError ? "The companies could not be loaded." : all.length ? "No company matches." : "No portfolio holds a company yet."}
          </li>
        )}
      </ul>
    </fieldset>
  );
}

/** The one way to bring companies into Argus (step 1): tick the ones held in a portfolio, upload a list, or pick a saved universe.
 * The caller decides what each choice does. */
export function CompanyPicker({
  busy,
  added,
  onUpload,
  onUniverse,
  onAddHeld,
}: {
  busy: boolean;
  added: ReadonlySet<string>; // central ids of the companies already in the study
  onUpload: (file: File) => void;
  onUniverse: (path: string, count: number | null) => void;
  onAddHeld: (ids: string[]) => Promise<boolean>; // false: it failed, so keep what was ticked
}) {
  const [saved, setSaved] = useState("");
  return (
    <section className="card argus-add" aria-label="Add companies">
      <HeldCompanies busy={busy} added={added} onAdd={onAddHeld} />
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
      <p className="help-text">CSV or JSON with name and any of lei, isin, cik, ticker, sector, country, company_id.</p>
      <InputPicker
        kind="universe"
        label="Or pick a saved universe"
        value={saved}
        onChange={(o) => {
          setSaved(o?.id ?? "");
          if (o) onUniverse(o.id, o.count ?? null);
        }}
      />
    </section>
  );
}
