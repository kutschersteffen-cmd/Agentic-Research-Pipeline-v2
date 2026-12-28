import { RichText } from "../../../components/TurnCard";
import { contentOf, stepOf, type FolderView } from "./contents";
import { byHand } from "./words";

export function ReportStep({ folder }: { folder: FolderView }) {
  const { text, limits } = contentOf(folder, "report")!;
  const checkedBy = stepOf(folder, "check").record!.saved_by;
  return (
    <article className="rs-report">
      {byHand(checkedBy) && <p className="tb-intro">{checkedBy} entered the check of this report by hand; it was not the second model.</p>}
      <RichText text={text} />
      <h3>Limits</h3>
      <ul className="rs-list">{limits.map((l, i) => <li key={i}>{l}</li>)}</ul>
    </article>
  );
}
