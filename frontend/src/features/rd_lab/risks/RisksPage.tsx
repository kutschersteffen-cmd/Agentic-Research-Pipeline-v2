import "../../../styles/themeBuilder.css";
import "../research/research.css";
import "./risks.css";
import { AllRisks } from "./AllRisks";
import { Collection } from "./Collection";
import { Companies } from "./Companies";
import { CompanyPage } from "./CompanyPage";
import { Tips, WithRisks } from "./parts";
import { RiskPage } from "./RiskPage";
import { Sectors } from "./Sectors";
import { SimilarRisks } from "./SimilarRisks";

/** Company risks (spec company-risks): `#/risks` collects them, `all`, `similar`, `sectors` and `companies` compare them,
  * `risk/<key>/<tab>` and `company/<id>/<tab>` show one. */
export function RisksPage({ params: [screen, id, tab] }: { params: string[] }) {
  return <Tips><Screen screen={screen} id={id} tab={tab} /></Tips>;
}

function Screen({ screen, id, tab }: { screen?: string; id?: string; tab?: string }) {
  if (screen === "all") return <WithRisks title="All risks">{(risks) => <AllRisks risks={risks} />}</WithRisks>;
  if (screen === "similar") return <WithRisks title="Similar risks">{(risks) => <SimilarRisks key={id} risks={risks} first={id} />}</WithRisks>;
  if (screen === "sectors") return <WithRisks title="By sector">{(risks) => <Sectors risks={risks} />}</WithRisks>;
  if (screen === "companies") return <WithRisks title="By company">{(risks) => <Companies risks={risks} />}</WithRisks>;
  if (screen === "risk" && id) return <WithRisks title="Risk">{(risks) => <RiskPage key={id} risks={risks} riskKey={id} tab={tab} />}</WithRisks>;
  if (screen === "company" && id) return <WithRisks title="Company">{(risks) => <CompanyPage key={id} risks={risks} companyId={id} tab={tab} />}</WithRisks>;
  return <Collection />;
}
