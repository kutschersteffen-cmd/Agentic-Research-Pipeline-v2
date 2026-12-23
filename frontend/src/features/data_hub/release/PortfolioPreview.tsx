import { useQuery } from "@tanstack/react-query";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { formatCount, formatVolume } from "../portfolios/format";
import { compareQuery, previewQuery, type HubState } from "./api";
import { dayText, percent } from "./format";
import { HubPage, NotRead, Section } from "./parts";
import { useShownState } from "./useShownState";

/** `#/release/preview/<portfolio>?state=<id>`: a portfolio as it will look once the state is released. */
export function PortfolioPreview({ portfolio, stateId }: { portfolio: string; stateId: string | null }) {
  const { state, read } = useShownState(stateId);
  const preview = useQuery({ ...previewQuery(state?.state_id ?? "", portfolio), enabled: !!state });
  return (
    <HubPage title={preview.data?.name ?? "Preview"}>
      <p className="page-what"><a href="#/release">Back to Release</a></p>
      {state ? <Preview state={state} preview={preview} /> : read.data !== undefined ? <p className="muted">There is no new state.</p> : <NotRead read={read} failed="The preview could not be loaded. The data in use has not changed." />}
    </HubPage>
  );
}

function Preview({ state, preview }: { state: HubState; preview: ReturnType<typeof useQuery<Awaited<ReturnType<ReturnType<typeof previewQuery>["queryFn"]>>>> }) {
  const comparison = useQuery(compareQuery(state.state_id)).data;
  if (!preview.data) return <NotRead read={preview} failed="The preview could not be loaded. The data in use has not changed." />;
  const { portfolio_id, value_eur, positions, as_of, largest } = preview.data;
  const seen = comparison?.portfolios.find((p) => p.id === portfolio_id)?.as_of_before;
  const everyoneElse = !comparison ? "" : seen ? ` Everyone else sees ${dayText(seen)}.` : " Nobody else sees this portfolio yet.";
  return (
    <>
      <p className="dr-preview">{state.status === "in_use" ? "This state is in use now." : `Preview.${everyoneElse}`}</p>
      <KeyFigures figures={[{ label: "Value", value: formatVolume(value_eur) }, { label: "Positions", value: formatCount(positions) }, { label: "Data as of", value: dayText(as_of) }]} />
      <Section title="Largest holdings">
        <div className="table-wrap">
          <table className="data-table pf-table pf-figures">
            <thead><tr><th>Company</th><th className="r">Weight</th><th className="r">Value</th></tr></thead>
            <tbody>{largest.map((row, i) => <tr key={i}><td>{row.company}</td><td className="r">{percent(row.weight_pct)}</td><td className="r">{formatVolume(row.value_eur)}</td></tr>)}</tbody>
          </table>
        </div>
      </Section>
    </>
  );
}
