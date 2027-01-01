import "./liveCompanies.css";
import { Fragment, useEffect, useState } from "react";
import { Avatar } from "../../../components/ui/Avatar";
import { Popover } from "../../../components/ui/Popover";
import { Toast } from "../../../components/ui/Toast";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { splitAtNames, type ShowNamesOf } from "../../../lib/liveNames";
import { useMe } from "../../../lib/reviewer";
import { useEngagements } from "./engagementApi";
import { engagementPath, goalText, type Row } from "./engagements";
import { LeadPick } from "./LeadPick";
import { StageDots } from "./StageDots";
import { failedLine } from "../../../lib/storing";

/** A company in an answer that we engage with: its stage and who leads stand at the name, as they are now, and open into the engagement. */
function LiveCompany({ text, rows, leads, onRefused }: { text: string; rows: Row[]; leads: string[] | null; onRefused: (text: string) => void }) {
  const [first] = rows;
  return (
    <span className="live-co">
      <Popover className="live-co-name" name={`${text}, ${rows.length === 1 ? "open engagement" : `${rows.length} open engagements`}`}
        label={<>{text}<span className="live-co-now"><StageDots stage={first.step} />{first.lead && <Avatar name={first.lead} />}</span></>}>
        <div className="live-co-box">
          {rows.map((e) => (
            <section key={e.engagement_id}>
              <h3>{e.company}</h3>
              <p>{goalText(e)}</p>
              <dl>
                <div><dt>Stage</dt><dd><StageDots stage={e.step} /></dd></div>
                {e.no_reply_days !== null ? <div><dt>Reply</dt><dd className="dk-amber">None for {e.no_reply_days} days</dd></div> : e.next_step?.due && <div><dt>Due</dt><dd>{dayMonth(e.next_step.due)}</dd></div>}
                <div><dt>Lead</dt><dd>{leads ? <LeadPick row={e} leads={leads} onRefusedLater={(err) => onRefused(failedLine(err, () => `The lead of ${e.company} was not changed: ${detailOf(err)}`))} /> : e.lead || "—"}</dd></div>
              </dl>
              <a href={engagementPath(e.engagement_id)}>Open the engagement</a>
            </section>
          ))}
        </div>
      </Popover>
    </span>
  );
}

/** Hands over how the companies with an open engagement show in a text, and again whenever that changed. The answers stay
 * mounted meanwhile, so a chart that was switched to its table stays a table. It draws only the message about a change that was refused after its box was closed. */
export function LiveCompanies({ onShow }: { onShow: (show: ShowNamesOf | null) => void }) {
  const [refused, setRefused] = useState<string | null>(null);
  const open = useEngagements("open").data;
  const me = useMe();
  useEffect(() => {
    if (!open?.length) return onShow(null);
    const names = [...new Set(open.map((e) => e.company))];
    const leads = !me || me.role === "viewer" ? null : [...new Set([...open.map((e) => e.lead), me.name].filter((n): n is string => !!n))];
    onShow((text, said) => {
      const pieces = splitAtNames(text, names, said);
      if (pieces.length === 1 && !pieces[0].name) return text;
      return pieces.map((p, i) => (p.name ? <LiveCompany key={i} text={p.text} rows={open.filter((e) => e.company === p.name)} leads={leads} onRefused={setRefused} /> : <Fragment key={i}>{p.text}</Fragment>));
    });
  }, [open, me, onShow]);
  return <Toast said={refused === null ? null : { text: refused }} onGone={() => setRefused(null)} />;
}
