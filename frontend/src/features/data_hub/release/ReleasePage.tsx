import "../../../styles/widgets.css";
import "../../../styles/portfolios.css";
import "../../../styles/dataRelease.css";
import { ChangedPositions } from "./ChangedPositions";
import { EarlierStates } from "./EarlierStates";
import { NewState } from "./NewState";
import { HubPage } from "./parts";
import { PortfolioPreview } from "./PortfolioPreview";
import { StatePage } from "./StatePage";

/** `#/release` and the pages below it (spec data-hub, slice 6): what a new data state changes, its release, and the states before it. */
export function ReleasePage({ params: [page, id], search }: { params: string[]; search: string }) {
  const stateId = new URLSearchParams(search).get("state");
  if (page === "positions") return <ChangedPositions key={stateId} stateId={stateId} />;
  if (page === "preview" && id) return <PortfolioPreview key={id} portfolio={id} stateId={stateId} />;
  if (page === "states" && id) return <StatePage key={id} id={id} />;
  const earlier = page === "states";
  return (
    <HubPage title="Release">
      <nav className="wb-tabs" aria-label="Release">
        <a href="#/release" aria-current={earlier ? undefined : "page"}>New state</a>
        <a href="#/release/states" aria-current={earlier ? "page" : undefined}>Earlier states</a>
      </nav>
      {earlier ? <EarlierStates /> : <NewState />}
    </HubPage>
  );
}
