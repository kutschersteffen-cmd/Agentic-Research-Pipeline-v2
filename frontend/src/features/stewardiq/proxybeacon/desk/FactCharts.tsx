import "../../../../styles/voting.css";
import { useState, type ReactNode } from "react";
import { saveBlob } from "../../../../api/client";
import { paletteStyle } from "../../../../components/charts/palettes";
import { ChartTypes } from "../../../../components/charts/widget/EditWidgetPanel";
import type { Figure, WidgetChartType } from "../../../../components/charts/widget/figure";
import { Svg, Value } from "../../../../components/charts/widget/marks";
import { textWidth } from "../../../../components/charts/widget/text";
import { Widget, WidgetFrame, ShowSwitch, type WidgetShow } from "../../../../components/charts/widget/Widget";
import { ChartPlace } from "../../../../components/charts/widget/WidgetChart";
import { Modal } from "../../../../components/ui/Modal";
import { reviewHref } from "../../../../lib/argusFlow";
import { toCsv } from "../../../../lib/board";
import { useChartStyle } from "../../voting/useChartStyle";
import type { MeetingProfile } from "../deskApi";
import type { MeetingFact, TraceEntry } from "../votes";
import { measured } from "./BallotTable";
import { Filings } from "./Filings";
import { billions, millions, pct, signedPct, years } from "./format";

// The figures of the filings as on the dashboards: key figures in a row, below them free-standing charts from the shared widget set.

type Limit = { value: number; words: string };
type Row = { label: string; value: number | null; unit: "%" | " years"; max: number; limit: Limit | null };

/** The limit the engine compared a fact with, from its reason. None is drawn when no check used the fact. */
function limitOf(traces: TraceEntry[], fact: string): Limit | null {
  const m = traces.filter((t) => t.reason.startsWith(`${fact} `)).map((t) => measured(t).asked.match(/^(\w+ \w+) (-?[\d.]+)/)).find(Boolean);
  return m ? { words: m[1], value: parseFloat(m[2]) } : null;
}
const FROM_100: Record<string, string> = { "at most": "at least", "at least": "at most", "less than": "more than", "more than": "less than" };

function governanceRows({ key_figures: k }: MeetingProfile, traces: TraceEntry[]): Row[] {
  const dissent = limitOf(traces, "prior_say_on_pay_dissent_pct");
  return [
    { label: "Independent directors", value: k.independence_pct, unit: "%", max: 100, limit: limitOf(traces, "board_independence_pct") },
    { label: "Women on the board", value: k.women_pct, unit: "%", max: 100, limit: limitOf(traces, "women_on_board_pct") },
    // the policy limits the votes against; the row shows the votes for
    { label: "Say-on-pay last year", value: k.prior_say_on_pay_support_pct, unit: "%", max: 100, limit: dissent && { value: 100 - dissent.value, words: FROM_100[dissent.words] } },
    { label: "Other fees to audit fees", value: k.non_audit_fee_pct, unit: "%", max: Math.max(100, k.non_audit_fee_pct ?? 0), limit: null },
    { label: "Auditor in office", value: k.auditor_tenure_years, unit: " years", max: Math.max(40, k.auditor_tenure_years ?? 0), limit: limitOf(traces, "auditor_tenure_years") },
  ];
}

const shown = (r: Row) => (r.value === null ? "Not found" : r.unit === "%" ? pct(r.value) : years(r.value));
const asks = ({ limit, unit }: Row) => (limit ? `${limit.words} ${limit.value}${unit}` : "–");
const KEPT: Record<string, (value: number, limit: number) => boolean> = { "at most": (v, l) => v <= l, "at least": (v, l) => v >= l, "less than": (v, l) => v < l, "more than": (v, l) => v > l };
const broken = ({ value, limit }: Row) => value !== null && limit !== null && !KEPT[limit.words](value, limit.value);

const ROW = 56;
/** One line per fact, each on its own scale: the bar, and the policy's limit as a mark across it. */
function Governance({ rows, width, dots }: { rows: Row[]; width: number; dots: boolean }) {
  return (
    <Svg title="Governance" width={width} height={rows.length * ROW}>
      {rows.map((r, i) => {
        const y = i * ROW;
        const at = (v: number) => (v / r.max) * width;
        const color = broken(r) ? "var(--arp-red)" : "var(--c0)";
        const tip = `${r.label}\n${shown(r)}${r.limit ? `, the policy asks for ${asks(r)}` : ""}`;
        const note = r.limit ? asks(r) : "";
        const half = textWidth(note) / 2;
        return (
          <g key={r.label}>
            <text x={0} y={y + 13}>{r.label}</text>
            {r.value === null ? <text x={width} y={y + 13} textAnchor="end">Not found</text> : <Value x={width} y={y + 13} anchor="end">{shown(r)}</Value>}
            <rect x={0} y={y + 21} width={width} height={10} rx={2} fill="var(--arp-line)" opacity={0.6} data-tip={tip} />
            {r.value !== null && (dots
              ? <><line x1={0} x2={at(r.value)} y1={y + 26} y2={y + 26} stroke={color} strokeWidth={2} /><circle cx={at(r.value)} cy={y + 26} r={6} fill={color} data-tip={tip} /></>
              : <rect x={0} y={y + 21} width={Math.max(2, at(r.value))} height={10} rx={2} fill={color} data-tip={tip} />)}
            {r.limit && <><line x1={at(r.limit.value)} x2={at(r.limit.value)} y1={y + 18} y2={y + 34} stroke="var(--arp-ink)" strokeWidth={2} /><text className="fc-limit" x={Math.min(Math.max(at(r.limit.value), half), width - half)} y={y + 46} textAnchor="middle">{note}</text></>}
          </g>
        );
      })}
    </Svg>
  );
}

const dollars = (v: number) => (v !== 0 && v < 1e5 ? `$${v.toLocaleString("en-US")}` : millions(v));

function Table({ columns, rows }: { columns: string[]; rows: string[][] }) {
  return (
    <table className="fc-table">
      <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
      <tbody>{rows.map((r) => <tr key={r[0]}>{r.map((c, i) => <td key={i}>{c}</td>)}</tr>)}</tbody>
    </table>
  );
}

type Id = "governance" | "pay" | "return";
const TYPES: Record<Id, WidgetChartType[]> = { governance: ["ranking", "lollipop"], pay: ["bar", "line"], return: ["bar", "line"] };

/** The CEO's pay as Argus read it: a link to the value in Argus Review; its amount only once somebody has checked it. */
function ArgusPay({ pay }: { pay: NonNullable<MeetingProfile["key_figures"]["ceo_pay_argus"]> }) {
  const href = reviewHref(pay.run_id, pay.item_key);
  return pay.value === null
    ? <Key label="CEO pay" value={<a href={href}>In review</a>} hint="Read, not checked yet" />
    : <Key label="CEO pay" value={millions(pay.value)} hint={<a href={href}>Checked in Argus</a>} />;
}

export function FactCharts({ profile, meetingId, canWrite, traces, chairFact, onOpenFact }: {
  profile: MeetingProfile; meetingId: string; canWrite: boolean; traces: TraceEntry[]; chairFact: MeetingFact | null; onOpenFact: (fact: MeetingFact) => void;
}) {
  const [style] = useChartStyle();
  const [show, setShow] = useState<Record<Id, WidgetShow>>({ governance: "chart", pay: "chart", return: "chart" });
  const [type, setType] = useState<Record<Id, WidgetChartType>>({ governance: "ranking", pay: "bar", return: "bar" });
  const [editing, setEditing] = useState<Id | null>(null);
  const k = profile.key_figures;
  const f = profile.figures;
  const series = f?.series ?? [];
  const governance = governanceRows(profile, traces);
  const newest = series.at(-1);
  const argus = k.ceo_pay === null ? k.ceo_pay_argus : null;
  const missing = (value: (s: (typeof series)[number]) => number | null) => {
    const gone = series.filter((s) => value(s) === null).map((s) => s.year);
    return gone.length ? `Not found for ${gone.join(", ")}.` : undefined;
  };
  const payNote = argus
    ? argus.value === null
      ? <><a href={reviewHref(argus.run_id, argus.item_key)}>In review</a>: read, not checked yet.</>
      : <>{millions(argus.value)}, <a href={reviewHref(argus.run_id, argus.item_key)}>checked in Argus</a>.</>
    : missing((s) => s.ceo_pay);
  const pay: Figure = { title: "CEO pay", overTime: true, rows: series.map((s) => ({ key: `${s.year}`, label: `${s.year}`, values: [s.ceo_pay] })), series: [{ name: "CEO pay", color: 0 }], format: dollars };
  const returns: Figure = {
    title: "Shareholder return", overTime: true, rows: series.map((s) => ({ key: `${s.year}`, label: `${s.year}`, values: [s.tsr_pct, s.peer_tsr_pct] })),
    series: [{ name: profile.company ?? "Company", color: 0 }, { name: "Peer group", color: 5 }], format: pct,
  };
  const tables: Record<Id, { title: string; columns: string[]; rows: string[][] }> = {
    governance: { title: "Governance", columns: ["Fact", "Value", "Policy asks"], rows: governance.map((r) => [r.label, shown(r), asks(r)]) },
    pay: { title: "CEO pay", columns: ["Year", "CEO pay"], rows: series.map((s) => [`${s.year}`, s.ceo_pay === null ? "Not found" : dollars(s.ceo_pay)]) },
    return: { title: "Shareholder return per year", columns: ["Year", "Company", "Peer group"], rows: series.map((s) => [`${s.year}`, pct(s.tsr_pct), pct(s.peer_tsr_pct)]) },
  };
  const controls = (id: Id) => ({
    title: tables[id].title, show: show[id], onShow: (s: WidgetShow) => setShow({ ...show, [id]: s }), editing: editing === id, onEdit: () => setEditing(id),
    onExport: () => saveBlob(new Blob([toCsv(tables[id].columns, tables[id].rows)], { type: "text/csv;charset=utf-8" }), `${tables[id].title.toLowerCase().replaceAll(" ", "-")}.csv`),
    table: <Table {...tables[id]} />,
  });
  const g = controls("governance");
  return (
    <div className="fc" style={paletteStyle(style.palette)}>
      <dl className="va-figures">
        {series.length === 0 && (argus ? <ArgusPay pay={argus} /> : <Key label="CEO pay" value={k.ceo_pay != null ? millions(k.ceo_pay) : null} hint={k.ceo_pay_change_pct != null ? signedPct(k.ceo_pay_change_pct) : null} />)}
        <Key label="Chair and CEO" value={k.chair_ceo_combined == null ? null : k.chair_ceo_combined ? "Combined" : "Separate"} hint={chairFact && <button type="button" className="link-button" onClick={() => onOpenFact(chairFact)}>{sourceOf(chairFact, profile)}</button>} />
        <Key label="CEO pay to median employee" value={k.ceo_pay_ratio != null ? `${k.ceo_pay_ratio}:1` : null} />
        {f && <Key label={`Revenue ${f.fiscal_year ?? ""}`} value={f.revenue != null ? billions(f.revenue) : null} hint={f.revenue_change_pct != null ? `${signedPct(f.revenue_change_pct)} on the year` : null} />}
        {f && <Key label="Operating income" value={f.operating_income != null ? billions(f.operating_income) : null} />}
        {f && <Key label="Net income" value={f.net_income != null ? billions(f.net_income) : null} />}
        {f && series.length === 0 && <Key label="Shareholder return, 1 year" value={f.tsr_pct != null ? pct(f.tsr_pct) : null} hint={f.peer_tsr_pct != null ? `peer group ${pct(f.peer_tsr_pct)}` : null} />}
      </dl>
      <div className="fc-charts">
        <WidgetFrame title={g.title} subtitle={k.auditor ? `Auditor: ${k.auditor.replace(/ LLP$/, "")}` : "Against the voting policy"} editing={g.editing} controls={<Buttons {...g} />}>
          {show.governance === "table" ? g.table : <ChartPlace>{(width) => <Governance rows={governance} width={width} dots={type.governance === "lollipop"} />}</ChartPlace>}
        </WidgetFrame>
        {series.length > 0 && <Widget {...controls("pay")} subtitle={newest && newest.ceo_pay !== null ? `${newest.year}: ${dollars(newest.ceo_pay)}${k.ceo_pay_change_pct != null ? `, ${signedPct(k.ceo_pay_change_pct)}` : ""}` : undefined} chart={type.pay} figure={pay} note={payNote} />}
        {series.length > 0 && <Widget {...controls("return")} subtitle={newest && newest.tsr_pct !== null ? `${newest.year}: ${pct(newest.tsr_pct)}, peer group ${pct(newest.peer_tsr_pct)}` : undefined} chart={type.return} figure={returns} values={type.return === "bar"} note={missing((s) => s.tsr_pct)} />}
      </div>
      <div className="fc-filings"><Filings profile={profile} meetingId={meetingId} canWrite={canWrite} /></div>
      {editing && (
        <Modal title={`Edit ${tables[editing].title}`} onClose={() => setEditing(null)} compact>
          <div className="wg-edit fc-edit">
            <ChartTypes chosen={type[editing]} whyNot={(t) => (TYPES[editing].includes(t) ? null : "Not for this figure")} onPick={(t) => { setType({ ...type, [editing]: t }); setShow({ ...show, [editing]: "chart" }); }} />
            <button type="button" className="wg-done" onClick={() => setEditing(null)}>Done</button>
          </div>
        </Modal>
      )}
    </div>
  );
}

function Buttons({ show, onShow, onExport, onEdit, editing }: { show: WidgetShow; onShow: (s: WidgetShow) => void; onExport: () => void; onEdit: () => void; editing: boolean }): ReactNode {
  return (
    <>
      <ShowSwitch show={show} onShow={onShow} />
      <span className="wg-group">
        <button type="button" className="wg-button" onClick={onExport}>Export</button>
        <button type="button" className="wg-button" aria-pressed={editing} onClick={onEdit}>Edit</button>
      </span>
    </>
  );
}

/** Where a derived value was read: the document and the page of its quote. */
function sourceOf(fact: MeetingFact, { filings }: MeetingProfile): string {
  const form = filings.find((f) => f.document_id === fact.document_id)?.form;
  return `${form === undefined || form === "DEF 14A" ? "Proxy statement" : "Filing"}${fact.page != null ? `, p. ${fact.page}` : ""}`;
}

function Key({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return <div><dt>{label}</dt><dd data-missing={value === null || undefined}>{value ?? "Not found"}</dd>{hint && <dd className="va-hint">{hint}</dd>}</div>;
}
