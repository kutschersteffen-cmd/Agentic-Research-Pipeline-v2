import type { Company, ItemChoice } from "./company";
import type { Kind } from "./layouts";
import { PEER_CHOICES, type Look } from "./look";
import { dateText } from "./names";
import { useDetails } from "./openDetails";
import { Switch } from "./Switch";
import { useAgenda } from "./useVotesOf";

type Props = { look: Look; onLook: (change: Partial<Look>) => void };

const ITEMS: Record<ItemChoice, string> = { against: "Against management", repeated: "Repeated only", reason: "Same reason", all: "Full agenda" };
const FORMS = { reasons: "Reasons", lines: "Lines only", cards: "Cards", table: "Table" };

/** The switches some widgets have of their own, on a line below the title. */
export function WidgetSwitches({ kind, table, onTable, look, onLook, company, year }: Props & { kind: Kind; table: boolean; onTable: (table: boolean) => void; company?: Company; year: string[] | undefined }) {
  if (kind === "timeline") {
    return (
      <div className="va-switches">
        {!table && <Switch label="Items shown" options={ITEMS} value={look.timeline} onChange={(timeline) => onLook({ timeline })} />}
        <Switch label="Show as" options={FORMS} value={table ? "table" : look.as} onChange={(form) => { if (form !== "table") onLook({ as: form }); if (table !== (form === "table")) onTable(form === "table"); }} />
      </div>
    );
  }
  if (kind === "peers") return <div className="va-switches"><Switch label="Companies shown" options={{ largest: PEER_CHOICES.largest.label, ends: PEER_CHOICES.ends.label }} value={look.peers} onChange={(peers) => onLook({ peers })} /></div>;
  if (kind === "vote_lines") return <LinesSwitch all="All votes" look={look} onLook={onLook} />;
  return kind === "agenda" && company ? <AgendaSwitches company={company} year={year} look={look} onLook={onLook} /> : null;
}

function LinesSwitch({ all, look, onLook }: Props & { all: string }) {
  return <Switch label="Votes shown" options={{ all, against: "Against management" }} value={look.againstOnly ? "against" : "all"} onChange={(shown) => onLook({ againstOnly: shown === "against" })} />;
}

function AgendaSwitches({ company, year, look, onLook }: Props & { company: Company; year: string[] | undefined }) {
  const open = useDetails();
  const { meetings, meeting } = useAgenda(company, year, look);
  if (!meeting) return null;
  return (
    <div className="va-switches">
      <select aria-label="Meeting" value={meeting.id} onChange={(e) => onLook({ meeting: e.target.value })}>
        {meetings.map((m) => <option key={m.id} value={m.id}>{[dateText(m.date), m.type].filter(Boolean).join(", ")}</option>)}
      </select>
      <button type="button" className="wg-button" onClick={() => open({ kind: "meeting", id: meeting.id })}>Meeting details</button>
      <LinesSwitch all="All items" look={look} onLook={onLook} />
    </div>
  );
}
