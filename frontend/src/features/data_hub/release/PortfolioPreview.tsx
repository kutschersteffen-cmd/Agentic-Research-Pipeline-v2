import { PeekButton } from "../../../components/ui/PeekButton";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { formatCount, formatVolume } from "../portfolios/format";
import type { S } from "../../../types";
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

type Figures = S["PortfolioFigures"];
type Holding = S["LargestHolding"];

function Preview({ state, preview }: { state: HubState; preview: ReturnType<typeof useQuery<Awaited<ReturnType<ReturnType<typeof previewQuery>["queryFn"]>>>> }) {
  const comparison = useQuery(compareQuery(state.state_id)).data;
  const [peeking, setPeeking] = useState(false);
  if (!preview.data) return <NotRead read={preview} failed="The preview could not be loaded. The data in use has not changed." />;
  const { portfolio_id, largest } = preview.data;
  const seen = comparison?.portfolios.find((p) => p.id === portfolio_id)?.as_of_before;
  // What this state would replace: a state that is or was in use replaces nothing any more.
  const inUse = state.status === "in_use" || state.status === "earlier" ? null : preview.data.before;
  const shown: Figures = peeking && inUse ? inUse : preview.data;
  const of = (figures: Figures | null | undefined, company: string) => figures?.largest.find((l) => l.company === company);
  // While it is held, the largest of before that are not among the largest now stand below, so no line moves.
  const companies = [...largest, ...(inUse && shown === inUse ? inUse.largest.filter((l) => !of(preview.data, l.company)) : [])].map((l) => l.company);
  const everyoneElse = !comparison ? "" : seen ? ` Everyone else sees ${dayText(seen)}.` : " Nobody else sees this portfolio yet.";
  return (
    <>
      <p className="dr-preview">{state.status === "in_use" ? "This state is in use now." : `Preview.${everyoneElse}`}</p>
      {inUse && <p><PeekButton peeking={peeking} onPeek={setPeeking}>{`Hold for ${dayText(inUse.as_of)}`}</PeekButton> <span className="muted" role="status">{peeking ? `In use now, ${dayText(inUse.as_of)}` : "The values that change are blue."}</span></p>}
      <KeyFigures figures={[{ label: "Value", value: formatVolume(shown.value_eur) }, { label: "Positions", value: formatCount(shown.positions) }, { label: "Data as of", value: dayText(shown.as_of) }]} />
      <Section title="Largest holdings">
        <div className="table-wrap">
          <table className="data-table pf-table pf-figures">
            <thead><tr><th>Company</th><th className="r">Weight</th><th className="r">Value</th></tr></thead>
            <tbody>{companies.map((company) => {
              const [now, was, held] = [of(preview.data, company), of(inUse, company), of(shown, company)];
              const cell = (text: (of: Holding) => string) => <td className="r" data-changed={(inUse && (!was || !now || text(was) !== text(now))) || undefined}>{held ? text(held) : "–"}</td>;
              return <tr key={company}><td>{company}</td>{cell((h) => percent(h.weight_pct))}{cell((h) => formatVolume(h.value_eur))}</tr>;
            })}</tbody>
          </table>
        </div>
      </Section>
    </>
  );
}
