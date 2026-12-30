import { OriginalLink } from "../../../../../components/OriginalPage";
import { reportUrl, type TaxonomyProfile } from "./impactApi";
import { PROOF, ROLES, shareText } from "./words";

type Source = { document?: string | null; document_url?: string | null; page?: number | null; quote?: string | null };
function Place({ at }: { at: Source }) {
  if (!at.document) return <>–</>;
  const page = `page ${at.page}`;
  return <>{at.document_url ? <OriginalLink title={at.document} src={reportUrl(at.document)} web={at.document_url} quote={at.quote} page={at.page}>{page}</OriginalLink> : page}<small className="muted gbo-under">{at.quote ? `“${at.quote}”` : "Read from a picture on the page"} {at.document}</small></>;
}

const TESTS = { dnsh: "No significant harm to the other goals", safeguards: "Minimum safeguards" } as const;

/** Each use against the climate criterion of its activity, and the parts a bank enters for its Green Asset Ratio. */
export function TaxonomyUses({ profile }: { profile: TaxonomyProfile }) {
  const { ratio } = profile;
  const parts: [string, number][] = [
    ["Climate criterion met, with proof", ratio.climate], ["of it enabling", ratio.enabling], ["of it transitional", ratio.transitional], ["Called aligned, without proof", ratio.claimed],
    ["Nuclear power", ratio.nuclear], ["Fossil gas", ratio.gas], ["Aligned: all three tests with proof", ratio.aligned]];
  return (
    <section aria-label="EU taxonomy">
      <h3 className="aprj-sub">EU taxonomy, use by use</h3>
      <p className="muted">A criterion counts as met once the report shows it for the financed projects with a value or a check. A review by others is shown on top.</p>
      <div className="gbi-two">
        <table className="plain-table">
          <thead><tr><th scope="col">For the Green Asset Ratio</th><th scope="col" className="gbo-num">Of the proceeds</th></tr></thead>
          <tbody>{parts.map(([name, share]) => <tr key={name}><td>{name}</td><td className="mono gbo-num">{shareText(share)}</td></tr>)}</tbody>
        </table>
        <table className="plain-table gbi-criteria">
          <thead><tr><th scope="col">For all proceeds</th><th scope="col">Proof</th><th scope="col">In the report</th></tr></thead>
          <tbody>{profile.tests.map((t) => <tr key={t.key}><td>{TESTS[t.key]}</td><td>{PROOF[t.level]}{t.share > 0 && <small className="muted gbo-under">For {shareText(t.share)} of the proceeds</small>}{t.why && <small className="muted gbo-under">{t.why}</small>}</td><td><Place at={t} /></td></tr>)}</tbody>
        </table>
      </div>
      <details className="gbi-line">
        <summary>All {profile.uses.length} uses with activity and proof</summary>
        <table className="plain-table gbi-criteria">
          <thead><tr><th scope="col">Use</th><th scope="col">Climate criterion</th><th scope="col">In the report</th></tr></thead>
          <tbody>
            {profile.uses.map((u, i) => (
              <tr key={`${i} ${u.name}`}>
                <td>{u.name}<small className="muted gbo-under">{shareText(u.share)} of the proceeds</small><small className="muted gbo-under">{u.activity ?? "Activity not clear"}{u.role && u.role !== "own" && `, ${ROLES[u.role]}`}</small></td>
                <td>{PROOF[u.level]}<small className="muted gbo-under">{u.why}</small></td>
                <td><Place at={u} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}
