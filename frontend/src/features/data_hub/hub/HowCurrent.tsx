import type { CSSProperties } from "react";
import { dayText } from "../release/format";
import { Section } from "../release/parts";
import type { Feed } from "./api";
import { axisOf, feedHref } from "./hubText";
import { FeedStatus } from "./parts";

const at = (percent: number) => ({ "--at": `${percent}%` }) as CSSProperties;

/** Every feed on one time axis: what is in use, what is loaded, and the month end it should reach. The dates stand beside it as text. */
export function HowCurrent({ feeds }: { feeds: Feed[] }) {
  const shown = feeds.filter((f) => f.in_use_as_of || f.new_as_of || f.status !== "empty");
  const axis = axisOf(shown, new Date().toISOString().slice(0, 10));
  return (
    <Section title="How current is the data" aside={<a href="#/feeds">All feeds</a>}>
      <table className="co-table dh-table dh-current">
        <caption className="visually-hidden">How current is the data</caption>
        <thead>
          <tr>
            <th scope="col">Feed</th>
            <th scope="col"><span className="visually-hidden">Time</span><span className="dh-axis" aria-hidden="true">{axis.months.map((m) => <i key={m.at} className="dh-month" style={at(m.at)}>{m.label}</i>)}</span></th>
            <th scope="col">In use</th><th scope="col">Loaded</th><th scope="col">Status</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((f) => (
            <tr key={f.feed} data-still="">
              <td><a href={feedHref(f.feed)}>{f.name}</a></td>
              <td>
                <span className="dh-axis" aria-hidden="true">
                  {axis.needed && f.needed_as_of && <i className="dh-needed" style={at(axis.needed.at)} />}
                  {f.new_as_of && <i className="dh-mark" data-kind="new" style={at(axis.at(f.new_as_of))} />}
                  {f.in_use_as_of && <i className="dh-mark" data-kind={f.status === "behind" ? "behind" : "in_use"} style={at(axis.at(f.in_use_as_of))} />}
                </span>
              </td>
              <td data-head="In use">{f.in_use_as_of ? dayText(f.in_use_as_of) : "–"}</td>
              <td data-head="Loaded">{f.new_as_of ? dayText(f.new_as_of) : "–"}</td>
              <td data-head="Status"><FeedStatus feed={f} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="dh-legend" aria-hidden="true">
        <span><i className="dh-mark" data-kind="in_use" />In use</span>
        <span><i className="dh-mark" data-kind="behind" />In use, too old</span>
        <span><i className="dh-mark" data-kind="new" />Loaded, not released</span>
        {axis.needed && <span><i className="dh-needed" />Should reach {dayText(axis.needed.day)}</span>}
      </p>
    </Section>
  );
}
