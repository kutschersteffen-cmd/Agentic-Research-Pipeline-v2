import { RichText } from "../../../components/TurnCard";
import { contentOf, type FolderView } from "./contents";

export function ReportStep({ folder }: { folder: FolderView }) {
  const { text, limits } = contentOf(folder, "report")!;
  return (
    <article className="rs-report">
      <RichText text={text} />
      <h3>Limits</h3>
      <ul className="rs-list">{limits.map((l, i) => <li key={i}>{l}</li>)}</ul>
    </article>
  );
}
