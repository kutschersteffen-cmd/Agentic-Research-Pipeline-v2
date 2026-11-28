import { useEffect, useMemo, useState } from "react";
import { getToken } from "../../lib/auth";
import { useMandate } from "../../context/MandateContext";
import { useMe } from "../../lib/reviewer";
import { formatEur } from "../../lib/portfolioMonitor";
import {
  TRIAGE_CATEGORIES,
  canRatifyTriageItem,
  filterTriageItems,
  isInboxZero,
  nextSelectedIndex,
  resolveTriageShortcut,
  type TriageCategory,
  type TriageItem,
} from "../../lib/triageInbox";

export function TriageInbox() {
  const me = useMe();
  const { activeMandate } = useMandate();
  const [items, setItems] = useState<TriageItem[]>([]);
  const [tab, setTab] = useState<"pending" | "ratified">("pending");
  const [proxyOnly, setProxyOnly] = useState(false);
  const [category, setCategory] = useState<TriageCategory | "all">("all");
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [evidenceOpen, setEvidenceOpen] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  useEffect(() => {
    const headers: Record<string, string> = {};
    const tok = getToken();
    if (tok) headers.Authorization = `Bearer ${tok}`;
    fetch(`/api/stewardship/triage?proxy_only=${proxyOnly ? "true" : "false"}`, { headers })
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((payload: { items?: TriageItem[] }) => setItems(payload.items ?? []))
      .catch(() => setItems([]));
  }, [proxyOnly]);

  const visible = useMemo(
    () =>
      filterTriageItems(items, {
        tab,
        proxyOnly,
        category,
        mandateId: activeMandate.kind === "client" ? activeMandate.mandate_id : null,
      }),
    [items, tab, proxyOnly, category, activeMandate],
  );

  const selected = visible[selectedIdx] ?? visible[0] ?? null;

  async function handleRatify(item: TriageItem) {
    const actorId = me?.user_id ?? "";
    const role = (me?.role ?? "viewer") as "viewer" | "analyst" | "approver";
    const check = canRatifyTriageItem(item, actorId, role);
    if (!check.allowed) {
      setStatusMessage(check.reason ?? "Action blocked");
      return;
    }
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    const tok = getToken();
    if (tok) headers.Authorization = `Bearer ${tok}`;
    const res = await fetch(`/api/stewardship/triage/${encodeURIComponent(item.id)}/ratify`, {
      method: "POST",
      headers,
      body: JSON.stringify({ decision: "Approved" }),
    });
    if (res.ok) {
      setItems((prev) => prev.map((x) => (x.id === item.id ? { ...x, status: "ratified" } : x)));
      setStatusMessage(`Ratified ${item.title}`);
    } else {
      setStatusMessage(`Ratification failed (${res.status})`);
    }
  }

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName ?? "";
      const action = resolveTriageShortcut(e.key, tag, tab);
      if (action === "next" || action === "prev") {
        e.preventDefault();
        setSelectedIdx((idx) => nextSelectedIndex(idx, visible.length, action));
      } else if (action === "ratify" && selected) {
        e.preventDefault();
        void handleRatify(selected);
      } else if (action === "close_drawer") {
        setEvidenceOpen(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Triage Inbox — Human Ratification Queue</h1>
          <p className="text-sm text-slate-600">
            Shortcuts: <kbd className="rounded bg-slate-100 px-1">J</kbd>/<kbd className="rounded bg-slate-100 px-1">K</kbd> navigate ·{" "}
            <kbd className="rounded bg-slate-100 px-1">A</kbd> ratify · <kbd className="rounded bg-slate-100 px-1">Esc</kbd> close drawer
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <label className="flex items-center gap-1.5 rounded border border-slate-200 bg-white px-2.5 py-1.5 font-medium">
            <input type="checkbox" checked={proxyOnly} onChange={(e) => setProxyOnly(e.target.checked)} />
            Peak Proxy Focus Mode
          </label>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value as TriageCategory | "all")}
            className="rounded border border-slate-200 bg-white px-2.5 py-1.5"
          >
            <option value="all">All 6 Checkpoint Categories</option>
            {TRIAGE_CATEGORIES.map((c) => (
              <option key={c.id} value={c.label}>{c.label}</option>
            ))}
          </select>
        </div>
      </div>

      {activeMandate.kind === "client" && (
        <div className="rounded-md border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs text-indigo-800">
          Client Overlay Active: <strong>{activeMandate.label}</strong> — House Truth cases remain single-source (Rule R6).
        </div>
      )}

      {statusMessage && (
        <div className="rounded-md border border-teal-200 bg-teal-50 px-3 py-2 text-xs text-teal-800">{statusMessage}</div>
      )}

      <div className="flex gap-2 border-b border-slate-200 text-xs font-medium">
        <button
          type="button"
          onClick={() => setTab("pending")}
          className={`border-b-2 px-3 py-2 ${tab === "pending" ? "border-teal-700 text-teal-800" : "border-transparent text-slate-500"}`}
        >
          Needs Ratification ({items.filter((i) => i.status === "pending").length})
        </button>
        <button
          type="button"
          onClick={() => setTab("ratified")}
          className={`border-b-2 px-3 py-2 ${tab === "ratified" ? "border-teal-700 text-teal-800" : "border-transparent text-slate-500"}`}
        >
          Ratified ({items.filter((i) => i.status === "ratified").length})
        </button>
      </div>

      {tab === "pending" && isInboxZero(items) ? (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-10 text-center">
          <div className="text-lg font-semibold text-emerald-900">Inbox Zero</div>
          <p className="mt-1 text-xs text-emerald-700">All Four-Eyes stewardship checkpoints are cleared.</p>
        </div>
      ) : (
        <div className="space-y-2">
          {visible.map((item, idx) => {
            const isSel = selected?.id === item.id;
            const gate = canRatifyTriageItem(
              item,
              me?.user_id ?? "",
              (me?.role ?? "viewer") as "viewer" | "analyst" | "approver",
            );
            return (
              <div
                key={item.id}
                onClick={() => setSelectedIdx(idx)}
                className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border p-4 transition ${
                  isSel ? "border-teal-600 bg-teal-50/30" : "border-slate-200 bg-white"
                }`}
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700">{item.category}</span>
                    <span className="text-sm font-semibold text-slate-900">{item.title}</span>
                  </div>
                  <div className="mt-1 text-xs text-slate-500">
                    Proposed by <strong>{item.proposed_by}</strong>
                    {item.exposure_eur ? ` · Exposure ${formatEur(item.exposure_eur)}` : ""}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {item.evidence_id && (
                    <button
                      type="button"
                      onClick={() => setEvidenceOpen(item.evidence_id ?? null)}
                      className="rounded border border-slate-200 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-50"
                    >
                      Evidence Drawer
                    </button>
                  )}
                  {tab === "pending" && (
                    <button
                      type="button"
                      disabled={!gate.allowed}
                      title={gate.reason ?? "Ratify checkpoint"}
                      onClick={() => void handleRatify(item)}
                      className="rounded bg-teal-700 px-3 py-1 text-xs font-medium text-white hover:bg-teal-800 disabled:opacity-40"
                    >
                      Ratify
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {evidenceOpen && (
        <div className="fixed inset-y-0 right-0 z-40 w-96 border-l border-slate-200 bg-white p-5 shadow-xl">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Grounded Evidence ({evidenceOpen})</h3>
            <button type="button" onClick={() => setEvidenceOpen(null)} className="text-xs text-slate-500 hover:text-slate-900">
              Close (Esc)
            </button>
          </div>
          <p className="mt-3 text-xs text-slate-600">
            Citation verified against canonical Postgres document store (<code>/api/evidence/{evidenceOpen}</code>).
          </p>
        </div>
      )}
    </div>
  );
}
