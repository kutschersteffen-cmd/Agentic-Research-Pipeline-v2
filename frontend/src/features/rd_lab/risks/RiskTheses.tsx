import { LoadError } from "../../../components/LoadError";
import { Failure, Loading, Note, Pill, useRights } from "../../../pages/theme-builder/parts";
import { THESES, decideThesis, proposeTheses, useRiskAction, useTheses, type Thesis } from "./api";
import { clock } from "../../../lib/runs";
import { Report } from "./parts";
import type { RiskProps } from "./RiskPage";

const VERDICTS = { supported: ["Supported by the reports", "good"], partly: ["Partly supported", undefined], contradicted: ["Contradicted by the reports", "bad"] } as const;
const CHOICES = { research: "Research", watch: "Watched only" };

/** Theses the language model proposes from what the companies say. A person decides which ones get researched. */
export function RiskTheses({ risks, at }: RiskProps) {
  const { key } = risks.categories[at];
  const { data, isError, error } = useTheses(key);
  const { canEdit } = useRights();
  const propose = useRiskAction(() => proposeTheses(key), THESES(key));
  if (!data) return isError ? <LoadError what="The theses" error={error} /> : <Loading />;
  const running = data.run?.state === "running", open = data.theses.filter((t) => !t.choice).length;
  return (
    <>
      {running && <Note><span className="rs-wheel" aria-hidden="true" /><strong>ARP reads what the companies say and looks for theses</strong><br />Started {clock(data.run!.started_at)} by {data.run!.started_by}. You can leave this page.</Note>}
      {data.run?.state === "failed" && <Note tone="bad"><strong>No theses were written</strong><br />{data.run.error}</Note>}
      {open > 0 && !running && <Note tone="warn"><strong>{open === 1 ? "1 thesis waits for you" : `${open} theses wait for you`}</strong><br />Decide which ones are researched. The rest is only watched.</Note>}
      {!running && canEdit && (
        <section className="tb-section">
          {!data.theses.length && <p>ARP proposes theses from the statements and measures of these companies, with quotes for and against. You decide which ones get a research folder with studies and a valuation.</p>}
          <div className="tb-actions"><button type="button" className={data.theses.length ? "secondary" : undefined} disabled={propose.isPending} aria-busy={propose.isPending} onClick={() => propose.mutate(undefined)}>{data.theses.length ? "Propose more theses" : "Propose theses"}</button><span className="muted">Uses the language model and costs money.</span></div>
          <Failure of={propose.error} />
        </section>
      )}
      {data.theses.map((t) => <OneThesis key={t.id} riskKey={key} thesis={t} />)}
      {data.left_out.length > 0 && <details className="rs-more"><summary>{data.left_out.length} left out by the check</summary><ul className="rs-list">{data.left_out.map((why, i) => <li key={i}>{why}</li>)}</ul></details>}
      {data.model && <p className="cr-foot">The theses are the words of {data.model}. Each quote stands word for word in the report, and each number of a thesis stands in one of its quotes; whether the thesis follows from them is for you to judge.</p>}
    </>
  );
}

function OneThesis({ riskKey, thesis }: { riskKey: string; thesis: Thesis }) {
  const { canEdit } = useRights();
  const decide = useRiskAction((choice: Thesis["choice"]) => decideThesis(riskKey, thesis.id, choice), THESES(riskKey));
  const [verdict, tone] = VERDICTS[thesis.verdict];
  return (
    <section className="tb-section cr-thesis" aria-label={thesis.title}>
      <h2>{thesis.title}</h2>
      <p><Pill tone={tone}>{verdict}</Pill></p>
      <p>{thesis.why}</p>
      <div className="cr-halves">{(["for", "against"] as const).map((side) => {
        const evidence = thesis.evidence.filter((e) => e.side === side);
        return (
          <section key={side}>
            <h3>{side === "for" ? "For" : "Against"}</h3>
            {evidence.length ? <ul className="cr-quotes">{evidence.map((e, i) => <li key={i}><p>{e.says}</p><blockquote>{e.quote}</blockquote><Report url={e.url} quote={e.quote}>{e.company}, annual report</Report></li>)}</ul> : <p className="muted">Nothing found in the reports.</p>}
          </section>
        );
      })}</div>
      <div className="cr-decide">
        <span className="muted">Would act on: {thesis.acts_on}</span>
        {thesis.choice ? <><span>{CHOICES[thesis.choice]}</span>{thesis.folder_id && <a className="button-link" href={`#/research/${thesis.folder_id}`}>Open the research folder</a>}{canEdit && !thesis.folder_id && <button type="button" className="secondary" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate(null)}>Change</button>}</>
          : canEdit && <><button type="button" className="secondary" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate("watch")}>Watch only</button><button type="button" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate("research")}>Research it</button></>}
      </div>
      <Failure of={decide.error} />
    </section>
  );
}
