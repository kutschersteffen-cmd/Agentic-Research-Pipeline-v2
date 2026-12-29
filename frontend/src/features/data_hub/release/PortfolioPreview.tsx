import { PeekButton } from "../../../components/ui/PeekButton";
import { positionsQuery } from "../portfolios/queries";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { formatCount, formatVolume } from "../portfolios/format";
import { compareQuery, previewQuery, type HubState } from "./api";
import { dayText, percent, RELEASE } from "./format";
import { HubPage, NotRead, Section } from "./parts";
import { useShownState } from "./useShownState";

/** `#/release/preview/<portfolio>?state=<id>`: a portfolio as it will look once the state is released. */
export function PortfolioPreview({ portfolio, stateId }: { portfolio: string; stateId: string | null }) {
  const { state, read } = useShownState(stateId);
  const preview = useQuery({ ...previewQuery(state?.state_id ?? "", portfolio), enabled: !!state });
  return (
    <HubPage title={preview.data?.name ?? "Preview"} above={[RELEASE]}>
      {state ? <Preview state={state} preview={preview} /> : read.data !== undefined ? <p className="muted">There is no new state.</p> : <NotRead read={read} failed="The preview could not be loaded. The data in use has not changed." />}
    </HubPage>
  );
}

type Held = { weight_pct: number; value_eur: number };

function Preview({ state, preview }: { state: HubState; preview: ReturnType<typeof useQuery<Awaited<ReturnType<ReturnType<typeof previewQuery>["queryFn"]>>>> }) {
  const comparison = useQuery(compareQuery(state.state_id)).data;
  const portfolio = preview.data?.portfolio_id ?? "";
  const inUse = useQuery({ ...positionsQuery(portfolio), enabled: portfolio !== "" && state.status !== "in_use", retry: false }); // without access to holdings there is nothing to compare
  const total = inUse.data?.positions.reduce((sum, p) => sum + p.market_value_eur, 0) ?? 0;
  const [peeking, setPeeking] = useState(false);
  if (!preview.data) return <NotRead read={preview} failed="The preview could not be loaded. The data in use has not changed." />;
  const { portfolio_id, value_eur, positions, as_of, largest } = preview.data;
  const row = comparison?.portfolios.find((p) => p.id === portfolio_id);
  const seen = row?.as_of_before;
  // What is in use now, per company: only while this state is not, else both would be the same.
  const before = state.status === "in_use" || !inUse.data ? null : new Map<string, Held>();
  for (const p of before ? inUse.data!.positions : []) {
    const value_eur = (before!.get(p.name)?.value_eur ?? 0) + p.market_value_eur; // two of one name are one line in the preview too
    before!.set(p.name, { value_eur, weight_pct: total ? (value_eur / total) * 100 : 0 });
  }
  // The two lists meet by the company's name. Where most names have no partner they are written differently: then nothing is compared, else every row would read as new.
  const comparable = before !== null && largest.filter((l) => before.has(l.company)).length * 2 >= Math.max(1, largest.length);
  const everyoneElse = !comparison ? "" : seen ? ` Everyone else sees ${dayText(seen)}.` : " Nobody else sees this portfolio yet.";
  return (
    <>
      <p className="dr-preview">{state.status === "in_use" ? "This state is in use now." : `Preview.${everyoneElse}`}</p>
      {comparable && seen && <p><PeekButton peeking={peeking} onPeek={setPeeking}>{`Hold for ${dayText(seen)}`}</PeekButton> <span className="muted" role="status">{peeking ? `In use now, ${dayText(seen)}` : "The values that change are blue."}</span></p>}
      {/* the number of positions in use is not known here: what is in use is read per company, not per security */}
      <KeyFigures figures={[{ label: "Value", value: formatVolume(peeking ? row?.value_before ?? null : value_eur) }, { label: "Positions", value: peeking ? "–" : formatCount(positions) }, { label: "Data as of", value: dayText(peeking ? seen : as_of) }]} />
      <Section title="Largest holdings">
        <div className="table-wrap">
          <table className="data-table pf-table pf-figures">
            <thead><tr><th>Company</th><th className="r">Weight</th><th className="r">Value</th></tr></thead>
            <tbody>{largest.map((now, i) => {
              const was = before?.get(now.company);
              const shown = peeking ? was : now;
              const cell = (text: (v: Held) => string) => <td className="r" data-changed={(comparable && (!was || text(was) !== text(now))) || undefined}>{shown ? text(shown) : "–"}</td>;
              return <tr key={i}><td>{now.company}</td>{cell((v) => percent(v.weight_pct))}{cell((v) => formatVolume(v.value_eur))}</tr>;
            })}</tbody>
          </table>
        </div>
      </Section>
    </>
  );
}
