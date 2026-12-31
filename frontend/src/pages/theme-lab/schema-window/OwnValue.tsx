import { useState } from "react";

const TYPES = [["string", "Text"], ["number", "Number"], ["currency_amount", "Amount"], ["percentage", "Percentage"], ["boolean", "Yes or no"]] as const;
export type NewValue = { name: string; type: string; asks: string };

/** "Add your own value" in an open activity: a name, a type and what ARP should look for. */
export function OwnValue({ busy, onAdd }: { busy: boolean; onAdd: (value: NewValue) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [type, setType] = useState("string");
  const [asks, setAsks] = useState("");
  if (!open) return <button type="button" className="secondary" onClick={() => setOpen(true)}>Add your own value</button>;
  const ready = name.trim() !== "" && asks.trim() !== "";
  const add = () => { onAdd({ name: name.trim(), type, asks: asks.trim() }); setOpen(false); setName(""); setAsks(""); setType("string"); };
  return (
    <form className="sw-own" aria-label="Add your own value" onSubmit={(e) => { e.preventDefault(); if (ready) add(); }}>
      <label><span className="swb-label">Name</span><input value={name} onChange={(e) => setName(e.target.value)} autoFocus /></label>
      <label><span className="swb-label">Type</span>
        <select value={type} onChange={(e) => setType(e.target.value)}>{TYPES.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label>
      <label className="sw-own-asks"><span className="swb-label">What ARP should look for</span><textarea rows={3} value={asks} onChange={(e) => setAsks(e.target.value)} /></label>
      <div className="sw-own-actions">
        <button type="submit" disabled={!ready || busy} aria-busy={busy}>Add value</button>
        <button type="button" className="secondary" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}
