import { ListWindow, usePick } from "../../../pages/theme-builder/parts";
import { contentOf, type Finding, type FolderView } from "./contents";
import { DetailPanel } from "./DetailPanel";
import { StudyText } from "./StudyText";

const DIRECTION: Record<Finding["direction"], string> = { up: "Rises", down: "Falls", none: "No effect", mixed: "Mixed" };
const result = (f: Finding) => (f.size === null ? DIRECTION[f.direction] : `${DIRECTION[f.direction]}: ${f.size} ${f.unit}`.trim());
const cause = (f: Finding) => `${f.cause} → ${f.effect}`;

export function FindingsStep({ folder }: { folder: FolderView }) {
  const { findings, left_out } = contentOf(folder, "findings")!;
  const { picked, pick, close } = usePick<string>();
  const open = findings.find((f) => f.id === picked);
  return (
    <>
      <p className="tb-intro">Each finding rests on a sentence copied word for word from the study. Studies that disagree stay side by side.</p>
      <ListWindow rows={findings} name={(f) => `${cause(f)} ${f.method} ${f.source_id}`} find="Find a finding">{(shown) => (
        <table className="tb-table" aria-label="Findings">
          <thead><tr><th>Finding</th><th>Result</th><th className="rs-wide">Method</th><th className="tb-w-verdict rs-wide">Study</th></tr></thead>
          <tbody>
            {shown.map((f) => (
              <tr key={f.id} aria-selected={f.id === picked}>
                <td><button type="button" className="tb-link" onClick={() => pick(f.id)}>{cause(f)}</button></td>
                <td>{result(f)}</td><td className="rs-wide">{f.method}</td><td className="rs-wide">{f.source_id}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}</ListWindow>
      {left_out.length > 0 && (
        <details className="rs-more"><summary>Left out: {left_out.length}</summary><ul className="rs-list">{left_out.map((text, i) => <li key={i}>{text}</li>)}</ul></details>
      )}
      {open && <DetailPanel title={cause(open)} onClose={close}><FindingDetail finding={open} folder={folder} /></DetailPanel>}
    </>
  );
}

export function FindingDetail({ finding, folder }: { finding: Finding; folder: FolderView }) {
  const source = contentOf(folder, "sources")?.sources.find((s) => s.id === finding.source_id);
  return (
    <>
      {source ? <StudyText source={source} quote={finding.quote} /> : <blockquote className="rs-paper">{finding.quote}</blockquote>}
      <dl className="tb-facts">
        <dt>Result</dt><dd>{result(finding)}</dd>
        <dt>Method</dt><dd>{finding.method}</dd>
        {finding.period && <><dt>Period</dt><dd>{finding.period}</dd></>}
        {finding.region && <><dt>Region</dt><dd>{finding.region}</dd></>}
      </dl>
    </>
  );
}
