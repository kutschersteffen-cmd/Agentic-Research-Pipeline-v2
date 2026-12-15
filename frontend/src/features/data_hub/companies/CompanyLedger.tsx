import { useLocation, useNavigate } from "react-router-dom";
import { CompanyLedgerView } from "./CompanyLedgerView";
import { useDefaultTab } from "./companyQueries";
import { ledgerTab, type LedgerTab } from "./ledgerFormat";

/** One company's ledger, its tab kept in `?tab=`: the company page's Data tab (`bare`, at `#/companies/<ref>/data`) or, whole, at `#/companies/<ref>`. */
export function CompanyLedger({ companyRef, bare }: { companyRef: string; bare?: boolean }) {
  const { search } = useLocation();
  const navigate = useNavigate();
  const asked = new URLSearchParams(search).get("tab");
  const fallback = useDefaultTab(companyRef, !!bare && !asked);
  const tab = asked ? ledgerTab(asked) : fallback;
  const go = (t: LedgerTab) => navigate(`/companies/${encodeURIComponent(companyRef)}${bare ? "/data" : ""}?tab=${t}`);
  return (
    <div className="page scr-page scr-flat ledger-page">
      {tab && <CompanyLedgerView key={companyRef} companyRef={companyRef} tab={tab} onTab={go} bare={bare} />}
    </div>
  );
}
