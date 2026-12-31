import { useThemeAction, type ThemeState, refOf } from "../../theme-builder/themeApi";
import { machineHref } from "../../theme-builder/address";
import { Failure, Note, useRights } from "../../theme-builder/parts";
import { startValues } from "./valuesApi";

/** The two tabs before any value was read: what that means, and the way to read them (or to approve the schema first). */
export function NotRead({ theme, released }: { theme: ThemeState; released: boolean }) {
  const { canEdit } = useRights();
  const read = useThemeAction(() => startValues(refOf(theme), null));
  return (
    <>
      <Note action={released
        ? canEdit && <button type="button" disabled={read.isPending} aria-busy={read.isPending} onClick={() => read.mutate()}>Read the values</button>
        : <a className="button-link secondary" href={machineHref(refOf(theme))}>Open the schema</a>}>
        The values of the schema were not read.
      </Note>
      {!released && <p className="muted">The schema is not approved yet. Open it on the Theme Machine and approve it.</p>}
      <Failure of={read.error} />
    </>
  );
}
