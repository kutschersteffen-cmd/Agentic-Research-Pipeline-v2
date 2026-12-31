import { useConfirm } from "../../../lib/useConfirm";
import type { ThemeRef } from "../../theme-builder/address";
import { Failure } from "../../theme-builder/parts";
import { useThemeAction } from "../../theme-builder/themeApi";
import { useThemeProfile } from "../profile-window/profileApi";
import { startValues, type ThemeValues } from "./valuesApi";
import { againText, readWith } from "./valuesLogic";

/** Which profile read the values, and after the profile changed a way to read everything again; asks first what it costs. Shown on the tabs Run and Values. */
export function ReadWith({ theme, view, may, going }: { theme: ThemeRef; view: ThemeValues; may: boolean; going: boolean }) {
  const { ask, dialog } = useConfirm();
  const again = useThemeAction(() => startValues(theme, null, true));
  const limit = useThemeProfile(theme).data?.settings.cost_limit_usd;
  const companies = new Set(view.rows.map((r) => r.company_id)).size;
  return (
    <>
      {readWith(view) && <p className="muted">{readWith(view)}</p>}
      {view.profile_changed && may && !going && (
        <p>The profile has changed since. <button type="button" className="secondary" disabled={again.isPending} onClick={() => ask({ title: "Read all again?", text: <>{againText(view)} {limit != null && <span>It stops at {limit} USD, the limit of the profile.</span>}</>, yes: "Read all again", no: "Cancel" }, () => again.mutate(undefined))}>Read all again</button></p>
      )}
      {!!view.old_rows && !going && <p className="muted">{view.old_rows.toLocaleString("en-US")} of {companies.toLocaleString("en-US")} companies still have the values from before.</p>}
      <Failure of={again.error} />
      {dialog}
    </>
  );
}
