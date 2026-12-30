import "./themeLab.css";
import { Icon } from "../../components/Icon";
import { SendPanel, type SendUniverse } from "../../components/SendPanel";
import { HoldButton } from "../../components/ui/HoldButton";
import { Failure, Loading, Note, ReasonPanel, SidePanel, count, usePick, useRights } from "../theme-builder/parts";
import { EXPOSURE, isUnclear } from "../theme-builder/RatingCells";
import { act, approve, refOf, sendBack, useRatings, useThemeAction, type CompanyRating, type PlainAction, type ThemeState } from "../theme-builder/themeApi";
import { ExportList } from "./ExportList";
import { Quarters } from "./Quarters";
import { tabHref } from "./links";
import { openChanges, openLines } from "./reviewWords";
import { useReview } from "./reviewApi";

type Tier = CompanyRating["rating"];
type Panel = { kind: "sendBack" | "send" | "saveSend" };
const RUN_OPEN = new Set<string>(["pending", "running", "cancelled", "failed"]);

const inList = (r: CompanyRating) => r.decision !== "left_out";
/** A person decided that it belongs, but the run gave no rating: it needs a correction. */
const noRating = (r: CompanyRating) => r.decision === "belongs" && r.rating === "None";
const SEND_TIERS: [Tier, string][] = (["High", "Medium", "Low"] as const).map((t) => [t, `${t} exposure (${EXPOSURE[t]})`]);
/** The companies the panel Save or send offers, by their exposure: not those rated None, still waiting for a decision, or left out by a person. */
const sendable = (r: CompanyRating) => r.decision !== "open" && r.decision !== "left_out" && r.rating !== "None" && !isUnclear(r);

const intro = "You submit the list, a second person approves it, then you export it. After that the list, its reasons and the settings are frozen.";

function stateLine(theme: ThemeState, mine: boolean, approvesOwn: boolean) {
  const { state, sent_at } = theme.ratings;
  if (sent_at) return "This theme is done. A new filing shows up under Overview.";
  if (state === "approved") return "The ratings are approved and the list is saved. Send it to the project Themes in Argus, which keeps the numbers up to date.";
  if (state === "in_review") return mine ? approvesOwn ? "You submitted the ratings. Approve them, or take them back to change them." : "You submitted the ratings. A second person has to approve them." : "Another person submitted these ratings. Corrections are marked. Approve them or send them back.";
  if (state === "sent_back") return "The approver sent the ratings back. Change them, then submit them again.";
  return null;
}

/** Delivery: submit the list, a second person approves it, export it and send it to the project Themes. */
export function DeliveryTab({ theme, onSendUniverse }: { theme: ThemeState; onSendUniverse: SendUniverse }) {
  const ref = refOf(theme);
  const ratings = useRatings(ref, theme.ratings.submission);
  const review = useReview({ taxonomyId: theme.taxonomy_id, version: theme.open_review?.version ?? theme.version }, theme.open_review?.review_id);
  const { canEdit, mayApprove, approvesOwn, submitted } = useRights();
  const { picked, pick, close } = usePick<Panel>();
  const step = useThemeAction((action: PlainAction) => act(ref, action), close);
  const submission = theme.ratings.submission ?? "";
  const accept = useThemeAction(() => approve(ref, "ratings-approve", submission), close);
  const back = useThemeAction((reason: string) => sendBack(ref, "ratings-send-back", submission, reason), close);
  const { state, submitted_by, reason, sent_at, sent_count } = theme.ratings;
  const rows = ratings.data ?? [];
  const mine = submitted(submitted_by);
  const editable = canEdit && (state === "draft" || state === "sent_back");
  const lines = openLines(theme, openChanges(review.data));
  const unrated = rows.filter((r) => inList(r) && noRating(r));
  const waiting = rows.filter((r) => r.decision === "open").length;
  const unclearRows = rows.filter((r) => inList(r) && isUnclear(r));
  const complete = !RUN_OPEN.has(theme.run_status ?? "") && theme.ratings.unclear === 0;
  const old = ratings.isPlaceholderData;
  const line = stateLine(theme, mine, approvesOwn);
  if (!ratings.data) return <><Failure of={ratings.error} />{ratings.isPending && <Loading />}</>;
  return (
    <div className="tl-delivery">
      <p>{intro}</p>
      {line && <p className="muted">{line}</p>}
      <div className="tb-actions">
        {editable && <button type="button" disabled={!complete || lines.length > 0 || unrated.length > 0 || unclearRows.length > 0 || rows.length === 0 || step.isPending} aria-busy={step.isPending} onClick={() => step.mutate("ratings-submit")}>Submit list</button>}
        {state === "in_review" && mine && <button type="button" className="secondary" disabled={step.isPending} aria-busy={step.isPending} onClick={() => step.mutate("ratings-take-back")}>Take back</button>}
        {state === "in_review" && mayApprove(submitted_by) && <>
          {!mine && <button type="button" className="secondary" onClick={() => pick({ kind: "sendBack" })}>Send back</button>}
          <HoldButton disabled={accept.isPending || old} aria-busy={accept.isPending} onHold={() => accept.mutate(undefined)}>Approve list</HoldButton>
        </>}
        {canEdit && !RUN_OPEN.has(theme.run_status ?? "") && rows.some(sendable) && <button type="button" className="secondary" onClick={() => pick({ kind: "saveSend" })}><Icon name="Save" />Save or send</button>}
        {state === "approved" && !sent_at && canEdit && <button type="button" onClick={() => pick({ kind: "send" })}><Icon name="Send" />Send to project Themes</button>}
      </div>
      <Failure of={step.error ?? accept.error} />
      {editable && lines.length > 0 && (
        <ul className="tl-open" aria-label="What is still open">
          {lines.map((l) => <li key={l.text}><Note tone="warn" action={<a className="button-link secondary" href={tabHref(ref, l.tab)}>{l.tab === "changes" ? "Go to Changes" : "Go to Review"}</a>}>{l.text}</Note></li>)}
        </ul>
      )}
      {state === "sent_back" && reason && <Note tone="warn">Reason: “{reason}”</Note>}
      {state === "in_review" && mine && !mayApprove(submitted_by) && <Note tone="warn">Waiting for approval. You cannot approve your own ratings: another approver signs in and finds the theme under Overview.</Note>}
      {editable && !complete && <Note tone="warn" action={<a className="button-link secondary" href={tabHref(ref, "run")}>Go to the run</a>}>The run is not finished, so the list is not complete.</Note>}
      {sent_at && <Note tone="good" action={<a className="button-link secondary" href="#/argus/projects/themes">Open the project</a>}>Sent: {count(sent_count, "company is", "companies are")} now in the project Themes in Argus.</Note>}
      {state === "approved" ? <ExportList theme={theme} /> : <p className="muted">Preview. You can export it after the list is approved.</p>}
      <Quarters theme={theme} />
      {picked?.kind === "sendBack" && <ReasonPanel title="Send back" label="What has to change?" confirm="Send back" busy={back.isPending} error={back.error} onConfirm={(text) => back.mutate(text)} onClose={close} />}
      {picked?.kind === "saveSend" && (
        <SendPanel
          title="Save or send" start="universe" name={`${theme.name}, version ${theme.version}`} onSendUniverse={onSendUniverse} onClose={close}
          groups={SEND_TIERS.map(([tier, label]) => ({ label, ids: rows.filter((r) => sendable(r) && r.rating === tier).map((r) => r.company_id) }))}
          names={Object.fromEntries(rows.map((r) => [r.company_id, r.name]))}
          notes={[...(unclearRows.length > 0 ? [`${count(unclearRows.length, "company has", "companies have")} an unclear exposure and ${unclearRows.length === 1 ? "is" : "are"} left out.`] : []), ...(waiting > 0 ? [`${count(waiting, "company still waits", "companies still wait")} for a decision and ${waiting === 1 ? "is" : "are"} left out.`] : []), ...(state === "approved" ? [] : ["These ratings are not approved yet."])]}
        />
      )}
      {picked?.kind === "send" && (
        <SidePanel title="Send to project Themes" onClose={close}>
          <p>The project gets the companies and the schema of this theme. It then keeps revenue shares and evidence up to date. The ratings and their sources stay here.</p>
          <dl className="tb-facts">
            <dt>Companies</dt><dd>{theme.ratings.rated} approved {theme.ratings.rated === 1 ? "company" : "companies"}</dd>
            <dt>Schema</dt><dd>{theme.name}, version {theme.version}</dd>
          </dl>
          <Failure of={step.error} />
          <div className="tb-actions">
            <button type="button" disabled={step.isPending} aria-busy={step.isPending} onClick={() => step.mutate("send")}><Icon name="Send" />Send</button>
            <button type="button" className="secondary" onClick={close}>Cancel</button>
          </div>
        </SidePanel>
      )}
    </div>
  );
}
