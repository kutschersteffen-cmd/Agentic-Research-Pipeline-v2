import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { useListSearch } from "../../../../lib/useListSearch";
import type { ResearchedMeeting } from "../reviews";
import { dateText, errorDetail, voteKeys, votesApi, type MeetingDetail } from "../votes";
import { engineApi, engineKeys } from "./api";
import { CRITERION_GROUPS, OP_SIGNS, criterionName, type CriterionRow } from "./labels";
import { Choice, IconButton } from "./ui";

// "Criteria": every fact a rule can read, by group, with where its value comes from, how many rules read it, and the values
// an analyst enters per researched meeting.

/** Criteria whose value a person enters: their own, and the two severities. Not the calculated ones, and not those a filing gives. */
const SOURCE_ICON: Record<string, "Edit" | "Document" | "Criterion"> = { analyst: "Edit", filing: "Document", calculated: "Criterion" };
const enterable = (r: CriterionRow): boolean => r.source !== "calculated" && (r.own || r.key === "environmental_severity" || r.key === "social_severity");

type Props = { rows: CriterionRow[]; meetings: ResearchedMeeting[]; canWrite: boolean; onNew: () => void };

export function Criteria({ rows, meetings, canWrite, onNew }: Props) {
  const qc = useQueryClient();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState("");
  const shown = useMemo(() => rows.filter((r) => criterionName(r.key, r).toLowerCase().includes(query.trim().toLowerCase())), [rows, query]);
  const groups = CRITERION_GROUPS.map((g) => [g, shown.filter((r) => r.group === g)] as const).filter(([, l]) => l.length > 0);
  const remove = useMutation({
    mutationFn: (key: string) => engineApi.deleteCriterion(key),
    onMutate: () => setError(""),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: engineKeys.criteria }); },
    onError: (e) => setError(errorDetail(e)),
  });
  return (
    <div className="pe-criteria">
      <div className="pe-search"><input type="search" aria-label="Search criteria" placeholder="Search criteria" value={query} onChange={(e) => setQuery(e.target.value)} /></div>
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="pe-list scroll-box" tabIndex={0} role="region" aria-label="Criteria">
        {groups.map(([g, list]) => (
          <section key={g} className="pe-group" aria-label={g}>
            <h3>{g}<span className="pd-quiet">{list.length}</span></h3>
            {list.map((r) => (
              <div key={r.key} className="pe-crit">
                <div className="pe-crit-row">
                  <span className="pe-crit-name">{criterionName(r.key, r)}</span>
                  <span className="pe-crit-source"><Icon name={SOURCE_ICON[r.source] ?? "Source"} />{r.source_label ?? (r.definition?.source === "filing" ? `Read from a ${r.definition.form ?? "filing"}` : r.definition?.source === "calculated" ? "Calculated" : "Entered by an analyst")}</span>
                  <span className="pd-quiet pe-crit-used">{r.used_by ? `${r.used_by} ${r.used_by === 1 ? "rule" : "rules"}` : "Not used"}</span>
                  <span className="pe-crit-actions">
                    {canWrite && enterable(r) && <IconButton icon="Edit" label={`Enter values: ${criterionName(r.key, r)}`} onClick={() => setOpen(open === r.key ? null : r.key)} />}
                    {canWrite && r.own && <IconButton icon="Remove" danger label={r.used_by ? `${criterionName(r.key, r)} is used in a rule and cannot be deleted` : `Delete criterion ${criterionName(r.key, r)}`} disabled={r.used_by > 0} onClick={() => remove.mutate(r.key)} />}
                  </span>
                </div>
                {r.definition?.question && <p className="pd-quiet pe-crit-note">{r.definition.question}</p>}
                {r.definition?.source === "calculated" && <p className="pd-quiet pe-crit-note">{criterionName(r.definition.a ?? "", rows.find((x) => x.key === r.definition?.a))} {OP_SIGNS[r.definition.op ?? ""] ?? r.definition.op} {criterionName(r.definition.b ?? "", rows.find((x) => x.key === r.definition?.b))}</p>}
                {open === r.key && <Values row={r} meetings={meetings} />}
              </div>
            ))}
          </section>
        ))}
        {groups.length === 0 && <p className="pd-quiet">No criterion found. {canWrite && <button type="button" className="link-button" onClick={onNew}>Create it</button>}</p>}
      </div>
    </div>
  );
}

/** The values of one criterion for the researched meetings: ten lines, then a search. */
function Values({ row, meetings }: { row: CriterionRow; meetings: ResearchedMeeting[] }) {
  const { shown, search } = useListSearch(meetings, (m) => m.company_name ?? m.meeting_id, "Search meetings");
  return (
    <div className="pe-values">
      {search}
      {meetings.length === 0 && <p className="pd-quiet">No meeting has finished research yet.</p>}
      {shown.slice(0, 10).map((m) => <MeetingValue key={m.meeting_id} row={row} meeting={m} />)}
    </div>
  );
}

function MeetingValue({ row, meeting }: { row: CriterionRow; meeting: ResearchedMeeting }) {
  const detail = useQuery({ queryKey: voteKeys.meeting(meeting.meeting_id), queryFn: () => votesApi.meeting(meeting.meeting_id) });
  const directors = row.level === "director" ? [...new Set((detail.data?.items ?? []).map((i) => i.director_name).filter((n): n is string => !!n))] : [null];
  return (
    <div className="pe-value-meeting">
      <strong>{meeting.company_name ?? meeting.meeting_id}{meeting.meeting_date ? <span className="pd-quiet">, {dateText(meeting.meeting_date)}</span> : null}</strong>
      {detail.isPending && <span className="pd-quiet loading">Loading…</span>}
      {detail.data && directors.map((d) => <ValueInput key={d ?? "company"} row={row} detail={detail.data} director={d} />)}
    </div>
  );
}

function ValueInput({ row, detail, director }: { row: CriterionRow; detail: MeetingDetail; director: string | null }) {
  const qc = useQueryClient();
  const stored = detail.facts.find((f) => f.fact_key === row.key && (f.director_name ?? null) === director && f.source === "analyst");
  const current = row.type === "bool" ? stored?.value_bool ?? null : stored?.value_num ?? null;
  const [text, setText] = useState(current === null ? "" : String(current));
  const [error, setError] = useState("");
  const name = `${criterionName(row.key, row)}: ${detail.company_name ?? detail.meeting_id}${director ? `, ${director}` : ""}`;
  const save = useMutation({
    mutationFn: (value: number | boolean | null) => engineApi.putValue(detail.meeting_id, row.key, value, director ?? undefined),
    onMutate: () => setError(""),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: voteKeys.meeting(detail.meeting_id) }); void qc.invalidateQueries({ queryKey: voteKeys.meetings }); },
    onError: (e) => setError(errorDetail(e)),
  });
  return (
    <div className="pe-value">
      {director && <span>{director}</span>}
      {row.type === "bool"
        ? <Choice label={name} value={current as boolean} options={[[true, "Yes"], [false, "No"]]} disabled={save.isPending} onChange={(v) => save.mutate(current === v ? null : v)} />
        : <input type="number" aria-label={name} placeholder="Not entered" value={text} step="any" disabled={save.isPending}
            onChange={(e) => setText(e.target.value)} onBlur={() => { const n = text.trim() === "" ? null : Number(text); if (n !== current && (n === null || Number.isFinite(n))) save.mutate(n); }} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />}
      {row.unit && row.type === "number" && <span className="pd-quiet">{row.unit}</span>}
      {error && <span className="error-text" role="alert"><Icon name="Failed" />{error}</span>}
    </div>
  );
}
