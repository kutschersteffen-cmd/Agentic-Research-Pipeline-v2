import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { downloadFile } from "../../../api/client";
import { votingStatsApi, votingStatsKeys, type Filters, type ReportScope } from "./votingStats";

const KINDS = [
  { id: "all", label: "All funds" },
  { id: "legal_entity", label: "Legal entity" },
  { id: "fund", label: "Fund" },
  { id: "group", label: "Fund group" },
] as const;

/** The Excel votes report: a summary per proposal category and one line per agenda item, for all funds, a legal entity,
 * a fund or a saved fund group, within the filters of the screen. */
export function VotesReport({ filters, onError }: { filters: Filters; onError: (message: string) => void }) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<(typeof KINDS)[number]["id"]>("all");
  const [value, setValue] = useState("");
  const funds = useQuery({ queryKey: votingStatsKeys.funds(), queryFn: votingStatsApi.funds, enabled: open });
  const groups = useQuery({ queryKey: votingStatsKeys.fundGroups(), queryFn: votingStatsApi.fundGroups, enabled: open });

  const options: { value: string; label: string }[] =
    kind === "legal_entity"
      ? [...new Set((funds.data ?? []).map((f) => f.legal_entity).filter((e): e is string => !!e))].map((e) => ({ value: e, label: e }))
      : kind === "fund"
        ? (funds.data ?? []).map((f) => ({ value: f.fund_id, label: f.name }))
        : kind === "group"
          ? (groups.data ?? []).map((g) => ({ value: g.name, label: g.name }))
          : [];
  const scope: ReportScope = kind === "all" ? { kind } : { kind, value };
  const ready = kind === "all" || value !== "";
  const download = () =>
    downloadFile(votingStatsApi.reportUrl(filters, scope), "votes-report.xlsx").then(() => setOpen(false), (e: Error) => onError(e.message));

  if (!open) return <button type="button" className="secondary" onClick={() => setOpen(true)}>Excel report</button>;
  return (
    <div className="pb-bar2" role="group" aria-label="Excel report">
      <label className="pb-field">Report for
        <select value={kind} onChange={(e) => { setKind(e.target.value as typeof kind); setValue(""); }}>
          {KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
        </select>
      </label>
      {kind !== "all" && (
        <label className="pb-field">{KINDS.find((k) => k.id === kind)!.label}
          <select value={value} onChange={(e) => setValue(e.target.value)}>
            <option value="">{options.length ? "Choose…" : "None loaded"}</option>
            {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </label>
      )}
      <button type="button" disabled={!ready} onClick={download}>Download report</button>
      <button type="button" className="secondary" onClick={() => setOpen(false)}>Close</button>
    </div>
  );
}
