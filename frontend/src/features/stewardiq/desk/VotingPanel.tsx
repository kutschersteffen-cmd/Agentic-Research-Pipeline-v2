import { SidePanel } from "../../../components/workbench/SidePanel";
import { dayMonth } from "../../../lib/issuer360";
import { DIRECTION, factName } from "../proxybeacon/reviews";
import { Pairs } from "./Pairs";
import { votingCheck, type Guidelines, type Voting } from "./standards";
import { useThemeNames } from "./standardsApi";

const VOTE: Record<string, string> = { ...DIRECTION, case_by_case: "Case by case", escalate: "Engagement first, then a vote against" };

/** A voting guideline as the Proxy Desk has it; only there it can be changed. */
export function VotingPanel({ guideline: g, guidelines, onClose }: { guideline: Voting; guidelines: Guidelines; onClose: () => void }) {
  const names = useThemeNames();
  const { policy } = guidelines;
  const related = g.theme_id ? guidelines.expectations.filter((e) => e.theme_id === g.theme_id) : [];
  return (
    <SidePanel title="Voting guideline" tab="Guideline" onClose={onClose}>
      <div className="dk-profile dk-guideline">
        <h3>{g.text}</h3>
        <Pairs rows={[["Theme", g.theme_id ? names[g.theme_id] : "No theme"], ["Vote", VOTE[g.action] ?? g.action]]} />
        <section>
          <h3>Data</h3>
          <Pairs rows={[["Fact", votingCheck(g, factName) ?? "Not linked yet"], ["Not met", g.not_met === null ? null : `${g.not_met} of the companies whose newest meeting was checked`]]} />
        </section>
        {related.length > 0 && <section><h3>Expectations on this theme</h3>{related.map((e) => <p key={e.id}>{e.text}</p>)}</section>}
        <section>
          <h3>Defined in</h3>
          <Pairs rows={[
            ["Where", "Proxy Desk, house policy"],
            ["Version", policy.version === 0 ? "Shipped with ARP, not released yet" : `${policy.version}${policy.released_at ? `, since ${dayMonth(policy.released_at)}` : ""}`],
            ["Released by", policy.released_by],
          ]} />
        </section>
        <div className="row-actions"><a className="wg-button" href="#/proxybeacon/policy">Open in Proxy Desk</a><button type="button" className="wg-button" onClick={onClose}>Close</button></div>
      </div>
    </SidePanel>
  );
}
