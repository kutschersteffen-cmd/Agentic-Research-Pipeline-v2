import { useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { WorkButton } from "../../../components/WorkButton";
import { isConflict } from "../../../lib/runReview";
import { MonthlyRun } from "../portfolios/MonthlyRun";
import { useHubAccess } from "../release/access";
import { refusalOf, useStep } from "../release/api";
import { dayText } from "../release/format";
import { Section } from "../release/parts";
import { loadsQuery, pullEsg, pullNews, type Feed, type Overview } from "./api";
import { CHANNEL, FEEDS, feedHref, isFileFeed, wizardHref } from "./hubText";
import { LoadPage } from "./LoadPage";
import { Loads } from "./Loads";
import { FeedStatus, NoRole, WithOverview } from "./parts";
import { useOverview } from "./useOverview";
import { Wizard } from "./Wizard";
import { Icon } from "../../../components/Icon";

/** `#/feeds` (spec data-hub, decision 39): every feed and the last loads, the history of one feed, one load, and the way a file is loaded. */
export function Feeds({ params: [first, second] }: { params: string[] }) {
  if (first === "load" && isFileFeed(second ?? "")) return <Wizard key={second} feed={second as Parameters<typeof Wizard>[0]["feed"]} />;
  if (first === "loads" && second) return <LoadPage key={second} loadId={second} />;
  if (first) return <FeedPage key={first} name={first} />;
  return <WithOverview title="Feeds">{(overview) => <AllFeeds overview={overview} />}</WithOverview>;
}

function AllFeeds({ overview }: { overview: Overview }) {
  const { mayPrepare } = useHubAccess();
  const loadsRead = !useInfiniteQuery(loadsQuery()).isPending;
  return (
    <>
      {!mayPrepare && <NoRole />}
      <p className="muted">{overview.new?.as_of ? `New files collect in the state of ${dayText(overview.new.as_of)}. ` : ""}A file counts only after a release.</p>
      <table className="co-table dh-table dh-feeds">
        <caption className="visually-hidden">Feeds</caption>
        <thead><tr><th scope="col">Feed</th><th scope="col">In use</th><th scope="col">Loaded</th><th scope="col">Comes by</th><th scope="col">Status</th><th scope="col"><span className="visually-hidden">Next step</span></th></tr></thead>
        <tbody>
          {overview.feeds.map((f) => (
            <tr key={f.feed} data-still="">
              <td><a href={feedHref(f.feed)}>{f.name}</a>{f.detail && <small>{f.detail}</small>}</td>
              <td data-head="In use">{f.in_use_as_of ? dayText(f.in_use_as_of) : "–"}</td>
              <td data-head="Loaded">{f.new_as_of ? dayText(f.new_as_of) : "–"}</td>
              <td data-head="Comes by">{CHANNEL[f.channel]}</td>
              <td data-head="Status"><FeedStatus feed={f} /></td>
              <td>{mayPrepare && <FeedStep feed={f} />}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <Section title="Last loads"><Loads /></Section>
      {/* after the loads, or they would push it down when they arrive */}
      {mayPrepare && loadsRead && <div className="dh-monthly"><MonthlyRun /></div>}
    </>
  );
}

function FeedPage({ name }: { name: string }) {
  const feed = useOverview().query.data?.feeds.find((f) => f.feed === name);
  return <WithOverview title={feed?.name ?? "Feed"} above={[FEEDS]}>{() => <OneFeed feed={feed} />}</WithOverview>;
}

function OneFeed({ feed }: { feed: Feed | undefined }) {
  const { mayPrepare } = useHubAccess();
  if (!feed) return <p>There is no such feed.</p>;
  return (
    <>
      <div className="dr-status">
        <div><p>{feed.in_use_as_of ? `In use: ${dayText(feed.in_use_as_of)}. ` : ""}{feed.new_as_of ? `Loaded: ${dayText(feed.new_as_of)}. ` : ""}<FeedStatus feed={feed} /></p></div>
        {mayPrepare && <FeedStep feed={feed} />}
      </div>
      <Section title="All loads"><Loads feed={feed.feed} /></Section>
    </>
  );
}

/** `Pull now` for a feed with a provider, else the way to load a file. ESG data can come both ways. */
function FeedStep({ feed }: { feed: Feed }) {
  return (
    <span className="wg-actions">
      {feed.can_pull && <PullButton feed={feed} />}
      {isFileFeed(feed.feed) && <a className="button-link secondary" href={wizardHref(feed.feed, null, feed.needed_as_of)} aria-label={`Load file: ${feed.name}`}><Icon name="Upload" />Load file</a>}
    </span>
  );
}

function PullButton({ feed }: { feed: Feed }) {
  const [done, setDone] = useState("");
  const pull = useStep((replace: boolean) => (feed.feed === "news"
    ? pullNews().then((r) => setDone(`${r.added} new articles`))
    : pullEsg(replace).then((r) => setDone(`${r.loads.reduce((n, l) => n + l.rows, 0).toLocaleString("en")} rows loaded`))));
  const start = (replace: boolean) => { setDone(""); return pull.mutateAsync(replace).catch(() => undefined); };
  const taken = pull.isError && isConflict(pull.error.message); // the month is there already
  return (
    <>
      <WorkButton onClick={() => start(false)} disabled={pull.isPending} aria-label={`Pull now: ${feed.name}`}>Pull now</WorkButton>
      {taken && <WorkButton className="secondary" onClick={() => start(true)}>Replace</WorkButton>}
      {pull.isError && <span className="error-text" role="alert">{refusalOf(pull.error)}</span>}
      {done && <span role="status">{done}</span>}
    </>
  );
}
