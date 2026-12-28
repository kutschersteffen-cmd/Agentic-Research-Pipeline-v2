import type { Project } from "../../../../../types";
import { LoadError } from "../../../../../components/LoadError";
import { useChecks, type CheckKey } from "./impactApi";
import { listHref, type Chosen } from "./ListPicker";
import { CHECKS, shareText } from "./words";

/** What is in order around the bonds of a list, and which bonds wait for a person. */
export function ListChecks({ project, chosen }: { project: Project; chosen: Chosen }) {
  const at = { portfolio: chosen.portfolio.portfolio_id, day: chosen.day };
  const { data, error } = useChecks(at.portfolio, at.day);
  if (error) return <LoadError what="The checks" error={error} />;
  if (!data) return null;
  const of = (key: CheckKey, state: string) => data.bonds.filter((b) => b.checks.some((c) => c.key === key && c.state === state));
  const excluded = of("exclusions", "person").sort((a, b) => b.share_of_volume - a.share_of_volume);
  return (
    <section className="gbi-environment" aria-labelledby="gbi-list-checks">
      <h2 id="gbi-list-checks" className="aprj-sub">Checks around the bonds</h2>
      <table className="plain-table">
        <thead><tr><th scope="col">Check</th><th scope="col" className="gbo-num">In order</th><th scope="col" className="gbo-num">Needs a person</th><th scope="col" className="gbo-num">Open</th></tr></thead>
        <tbody>
          {(Object.keys(CHECKS) as CheckKey[]).map((key) => {
            const person = of(key, "person").length;
            return <tr key={key}><td>{CHECKS[key].name}<small className="muted gbo-under">{CHECKS[key].what}</small></td><td className="mono gbo-num">{of(key, "fine").length + of(key, "not_needed").length}</td><td className="mono gbo-num"><span data-need={person > 0 || undefined}>{person}</span></td><td className="mono gbo-num">{of(key, "open").length}</td></tr>;
          })}
        </tbody>
      </table>
      <p className="muted">Numbers of bonds. No check changes the total.</p>
      {excluded.length > 0 && (
        <details className="gbi-line">
          <summary>Excluded activities: {excluded.length} {excluded.length === 1 ? "bond needs" : "bonds need"} a person</summary>
          <table className="plain-table gbi-criteria">
            <thead><tr><th scope="col">Bond</th><th scope="col">Of portfolio</th><th scope="col">Why</th></tr></thead>
            <tbody>{excluded.map((b) => <tr key={b.security_id}><td><a href={listHref(project, "results", at, { bond: b.security_id })}>{b.name}</a></td><td className="mono">{shareText(b.share_of_volume)}</td><td>{b.checks.find((c) => c.key === "exclusions")!.note}</td></tr>)}</tbody>
          </table>
        </details>
      )}
    </section>
  );
}
