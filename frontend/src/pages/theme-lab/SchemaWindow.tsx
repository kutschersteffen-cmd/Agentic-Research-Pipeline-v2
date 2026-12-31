import { Modal } from "../../components/ui/Modal";
import type { ThemeState } from "../theme-builder/themeApi";
import { DraftWindow } from "./schema-window/DraftWindow";

const HANDED_OVER = [
  ["4 percentages", "Share of revenue, CapEx and OpEx, and R&D intensity"],
  ["12 pieces of evidence", "Revenue, CapEx and R&D amounts, R&D programme, milestone, capacity, orders, partnerships, news, and three stage checks"],
  ["Search words", "From the activity and from the approved boxes of the graph"],
];

/** The window of the schema on the Theme Machine. Before the theme is approved it says what the schema will get for each activity, a preview with
 * no switch and no foot; after it, the values ARP asks for, chosen here and approved by an approver. */
export function SchemaWindow({ theme, onClose, onApproved, onProfile }: { theme: ThemeState; onClose: () => void; onApproved: (said: string) => void; onProfile?: () => void }) {
  if (theme.status === "approved") return <DraftWindow theme={theme} onClose={onClose} onApproved={onApproved} onProfile={onProfile} />;
  return (
    <Modal title="Schema" onClose={onClose}>
      <div className="tb-table-wrap">
        <table className="tb-table" aria-label="What the schema gets for each activity">
          <thead><tr><th colSpan={2}>What the schema gets for each activity</th></tr></thead>
          <tbody>{HANDED_OVER.map(([what, text]) => <tr key={what}><td className="tb-nowrap"><strong>{what}</strong></td><td>{text}</td></tr>)}</tbody>
        </table>
      </div>
    </Modal>
  );
}
