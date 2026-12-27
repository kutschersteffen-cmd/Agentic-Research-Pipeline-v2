import { Pill } from "../../../pages/theme-builder/parts";
import { contentOf, stepOf, type FolderView } from "./contents";
import { num } from "./words";

export function CheckStep({ folder }: { folder: FolderView }) {
  const check = contentOf(folder, "check")!;
  const problems = stepOf(folder, "check").record!.problems ?? [];
  const results = contentOf(folder, "calculation")?.results ?? [];
  const listed = (title: string, texts: string[]) => texts.length > 0 && <section className="tb-section"><h3>{title}</h3><ul className="rs-list">{texts.map((t, i) => <li key={i}>{t}</li>)}</ul></section>;
  return (
    <>
      <p className="tb-intro">A second reader ({check.checked_with}) got the question, the findings and the assumptions, but not the result, and calculated the values with its own program.</p>
      <div className="tb-table-wrap">
        <table className="tb-table" aria-label="Both calculations">
          <thead><tr><th>Company</th><th className="tb-w-number">Value, ARP</th><th className="tb-w-number">Value, check</th><th className="tb-w-number">Change, ARP</th><th className="tb-w-number">Change, check</th><th className="tb-w-type">Same result</th></tr></thead>
          <tbody>
            {results.map(({ company, answer }) => {
              const second = check.companies.find((c) => c.company === company);
              const differs = !second || problems.some((p) => p.startsWith(`${company}:`));
              return (
                <tr key={company}>
                  <td>{company}<small className="rs-under">{answer.unit}</small></td>
                  <td className="tb-number">{num(answer.before.enterprise_value)}</td><td className="tb-number">{second ? num(second.enterprise_value) : "–"}</td>
                  <td className="tb-number">{num(answer.value_change ?? 0, { signed: true })}</td><td className="tb-number">{second ? num(second.value_change, { signed: true }) : "–"}</td>
                  <td><Pill tone={differs ? "bad" : "good"}>{differs ? "No" : "Yes"}</Pill></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {listed("What has to be cleared up", problems)}
      {listed("Remarks", check.remarks)}
      {check.counter_evidence.length > 0 && (
        <section className="tb-section"><h3>Evidence against it</h3><ul className="rs-list">{check.counter_evidence.map((c, i) => <li key={i}>{c.claim} <a href={c.url} target="_blank" rel="noreferrer">Open the study</a></li>)}</ul></section>
      )}
    </>
  );
}
