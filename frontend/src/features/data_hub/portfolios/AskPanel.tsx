import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { snapshotLine } from "../../../lib/askPortfolio";
import type { S, Served } from "../../../types";
import { ALL } from "./AnalyticsHead";
import { answerOf } from "./askAnswer";
import { FigureTable } from "./FigureTable";
import { askPortfolio, portfoliosQuery, ruleFieldsQuery } from "./queries";
import { Icon } from "../../../components/Icon";
import { WorkingLine } from "../../../components/ElapsedLine";

const EXAMPLES = ["How much do we hold in Energy?", "What is our exposure by sector?", "How much do we hold in France?"];

/** Asks a question about the open portfolio. The language model only writes the query; the figures come from the holdings. */
export function AskPanel({ portfolio, onClose }: { portfolio: S["PortfolioPositions"]; onClose: () => void }) {
  const [question, setQuestion] = useState("");
  const ask = useMutation({ mutationFn: (asked: string) => askPortfolio(asked, portfolio.portfolio_id === ALL ? [] : [portfolio.portfolio_id]) });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    ask.mutate(question.trim());
  };
  return (
    <SidePanel title="Ask ARP" tab="Ask the portfolio" onClose={onClose}>
      <div className="wg-edit">
        <p className="muted">{`Context: ${portfolio.name}${portfolio.as_of ? `, holdings as of ${portfolio.as_of}` : ""}`}</p>
        {ask.isIdle && (
          <>
            <p>Ask about this portfolio, for example:</p>
            <div className="pf-choices">
              {EXAMPLES.map((example) => <button key={example} type="button" className="wg-button" onClick={() => { setQuestion(example); ask.mutate(example); }}>{example}</button>)}
            </div>
          </>
        )}
        {!ask.isIdle && <p className="pf-question">{ask.variables}</p>}
        {ask.isPending && <WorkingLine>Turning the question into a query and counting the holdings</WorkingLine>}
        {ask.isError && <p className="error-text" role="alert">Ask could not answer this question. Try again.</p>}
        {ask.data && <Answer answer={ask.data} portfolio={portfolio} />}
        <form className="wg-edit" data-box="chat" onSubmit={submit}>
          <label className="wg-field">Question<textarea rows={3} value={question} onChange={(e) => setQuestion(e.target.value)} /></label>
          <button type="submit" className="wg-done" disabled={ask.isPending || !question.trim()} aria-busy={ask.isPending}><Icon name="Send" />Ask</button>
        </form>
      </div>
    </SidePanel>
  );
}

function Answer({ answer, portfolio }: { answer: Served<S["AskAnswer"]>; portfolio: S["PortfolioPositions"] }) {
  const portfolios = useQuery(portfoliosQuery).data ?? [];
  const fields = useQuery(ruleFieldsQuery).data ?? [];
  if (!answer.resolvable) return <p role="status">{answer.clarification_needed || "I can't answer that from the holdings."}</p>;
  if (!answer.spec || !answer.result) return <p role="status">{answer.answer_text}</p>;
  const { sentence, name, rows, columns } = answerOf(answer.spec, answer.result, portfolio, portfolios, fields);
  const snapshots = snapshotLine(answer.snapshot_dates ?? []);
  return (
    <>
      <p role="status">{sentence}</p>
      {rows.length > 0 && <FigureTable name={name} rows={rows} columns={columns} />}
      <p className="muted">
        {`The figure comes from the holdings, not from the language model.${snapshots ? ` ${snapshots}.` : ""}`}
        {answer.spec.metric === "weighted_avg_datapoint" && portfolio.simulated && " ESG and climate values are simulated."}
      </p>
    </>
  );
}
