import "../../../styles/voting.css";
import { useMemo, useState } from "react";
import { ShowSwitch, WidgetFrame } from "../../../components/charts/widget/Widget";
import { paletteStyle } from "../../../components/charts/palettes";
import { Modal } from "../../../components/ui/Modal";
import { comparingOf } from "./benchmark";
import { CompanyHead } from "./CompanyBar";
import { DetailsPanel } from "./Details";
import { hasChart, subtitle, type Widget } from "./layouts";
import { FIRST_LOOK, type Look } from "./look";
import { DetailsContext, headingOf, type Detail } from "./openDetails";
import { Content } from "./PageWidget";
import { recordWidgets, useVoteRecords, type Records, type VoteRecord } from "./voteRecord";
import { WidgetSwitches } from "./WidgetSwitches";
import { useChartStyle } from "./useChartStyle";

/** Below an answer about votes: each company as the Proxy Desk shows it, with the same widgets, the timeline first. */
export function AnswerVotes({ companies }: { companies: string[] }) {
  const { data, failed } = useVoteRecords(companies);
  const [picked, setPicked] = useState(0);
  if (failed) return <p className="error-text" role="alert">The votes could not be loaded. Reload the page to try again.</p>;
  if (!data) return <p className="wg-note loading" role="status">Loading votes…</p>;
  const record = data.records[picked];
  if (!record) return null;
  return (
    <section className="va va-record" aria-label="Voting record by company">
      <p className="wg-note">Today’s data from the Proxy Desk. It is not part of the audit trail of this answer.</p>
      {data.records.length > 1 && (
        <div className="seg va-pages" role="group" aria-label="Company">
          {data.records.map((r, i) => <button key={r.company.key} type="button" aria-pressed={i === picked} onClick={() => setPicked(i)}>{r.company.name}</button>)}
        </div>
      )}
      <Record key={record.company.key} data={data} record={record} />
    </section>
  );
}

function Record({ data: { votes, names }, record: { company, selected } }: { data: Records; record: VoteRecord }) {
  const [widgets, setWidgets] = useState(recordWidgets);
  const [looks, setLooks] = useState<Record<string, Look>>({});
  const [detail, setDetail] = useState<Detail | null>(null);
  const [style] = useChartStyle();
  const comparing = useMemo(() => comparingOf(null, null, votes), [votes]);
  const onLook = (id: string, change: Partial<Look>) => setLooks((now) => ({ ...now, [id]: { ...(now[id] ?? FIRST_LOOK), ...change } }));
  const show = (w: Widget, table: boolean) => setWidgets((now) => now.map((x) => (x.id === w.id ? { ...x, table } : x)));
  return (
    <DetailsContext.Provider value={setDetail}>
      <div className="va-page" style={paletteStyle(style.palette)}>
        <CompanyHead votes={votes} selected={selected} company={company} year={undefined} names={names} brief />
        <div className="va-record-widgets">
          {widgets.map((w) => {
            const look = looks[w.id] ?? FIRST_LOOK;
            const controls = (
              <>
                <WidgetSwitches kind={w.kind} table={w.table} onTable={(table) => show(w, table)} look={look} onLook={(change) => onLook(w.id, change)} company={company} year={undefined} />
                {hasChart(w.kind) && w.kind !== "timeline" && <ShowSwitch show={w.table ? "table" : "chart"} onShow={(s) => show(w, s === "table")} />}
              </>
            );
            return (
              <div key={w.id} data-wide={w.size > 3 || undefined}>
                <WidgetFrame title={w.title} subtitle={subtitle(w, true)} controls={controls}>
                  <Content widget={w} votes={votes} selected={selected} filters={company.filters} names={names} values={style.values} company={company} look={look} onLook={onLook} comparing={comparing} onCompared={() => {}} />
                </WidgetFrame>
              </div>
            );
          })}
        </div>
        <p className="va-record-more"><a href={`#/proxybeacon/analytics?view=company&company=${encodeURIComponent(company.key)}`}>Open {company.name} in the Proxy Desk</a></p>
        {detail && (
          <Modal title={headingOf(detail)} onClose={() => setDetail(null)}>
            <DetailsPanel detail={detail} company={company} elsewhere={false} votes={votes} names={names} />
          </Modal>
        )}
      </div>
    </DetailsContext.Provider>
  );
}
