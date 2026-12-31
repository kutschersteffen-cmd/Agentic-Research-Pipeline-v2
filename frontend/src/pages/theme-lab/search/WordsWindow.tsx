import { Modal } from "../../../components/ui/Modal";
import { useThemeGraph } from "../../../lib/useThemeGraph";
import type { ThemeState } from "../../theme-builder/themeApi";
import { Loading, Failure } from "../../theme-builder/parts";

/** The search words of each activity, as the search uses them. A page of this tab shows an approved theme, whose words stay as they are. */
export function WordsWindow({ theme, onClose }: { theme: ThemeState; onClose: () => void }) {
  const graph = useThemeGraph(theme.taxonomy_id, theme.version);
  const activities = (graph.data?.nodes ?? []).filter((n) => n.kind === "BusinessActivity");
  return (
    <Modal title="Search words by activity" onClose={onClose} foot={<button type="button" onClick={onClose}>Close</button>}>
      <Failure of={graph.error} />
      {graph.isPending && <Loading />}
      {activities.map((a) => (
        <section key={a.node_id} className="tl-words">
          <h3>{a.name}</h3>
          <p>{a.synonyms.length ? a.synonyms.join(", ") : "No search words."}</p>
        </section>
      ))}
      <p className="muted">The words belong to the approved theme. Start a new version to change them.</p>
    </Modal>
  );
}
