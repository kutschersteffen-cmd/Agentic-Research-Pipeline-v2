import { LayerA, LayerB } from "../../reporting/StewardReporting";
import { Frame } from "../DeskPage";
import { ReportTabs } from "../ReportTabs";

/** `#/stewardiq/reports/ledger` (Layer A) and `#/stewardiq/reports/outcomes` (Layer B): the two tabs of Reports that come from the FIR VOICE reporting. */
export function LedgerPage({ tab }: { tab: "ledger" | "outcomes" }) {
  return (
    <Frame title="Reports">
      <ReportTabs current={tab} />
      {tab === "ledger" ? <LayerA /> : <LayerB />}
    </Frame>
  );
}
