import { Fragment } from "react";
import { SidePanel } from "../../../../components/workbench/SidePanel";
import { lastName, type CodePart } from "./reports";

type Props = { part: CodePart; last: NonNullable<CodePart["last"]>; busy: boolean; onTake: ((text: string) => void) | null; onClose: () => void };

function Difference({ part }: { part: CodePart }) {
  return (
    <section>
      <h3>What is different</h3>
      <p className="uk-diff">
        {part.segments.map((s, i) => (
          <Fragment key={i}>
            {i > 0 && " "}
            {s.change === "added" ? <ins><span className="visually-hidden">added: </span>{s.text}</ins>
              : s.change === "removed" ? <del><span className="visually-hidden">removed: </span>{s.text}</del> : s.text}
          </Fragment>
        ))}
      </p>
      <small>{part.same_pct} % of the words are the same.</small>
    </section>
  );
}

/** What the last report said here, to check the new text against. */
export function LastAnswer({ part, last, busy, onTake, onClose }: Props) {
  return (
    <SidePanel title={part.title} tab={lastName(last.source)} onClose={onClose}>
      <div className="dk-profile">
        <section>
          <h3>{last.source}{last.page ? `, page ${last.page}` : ""}</h3>
          <p className="uk-last">{last.text}</p>
          {onTake && <button type="button" className="wg-button" disabled={busy} onClick={() => onTake(last.text)}>Take over this text</button>}
        </section>
        {part.kept ? <p className="muted">The text of this report is the same.</p> : part.segments.length > 0 && <Difference part={part} />}
      </div>
    </SidePanel>
  );
}
