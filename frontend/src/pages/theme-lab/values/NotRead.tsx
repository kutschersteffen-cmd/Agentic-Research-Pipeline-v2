import { useThemeAction, type ThemeState, refOf } from "../../theme-builder/themeApi";
import { machineHref } from "../../theme-builder/address";
import { Failure, Note } from "../../theme-builder/parts";
import { startValues } from "./valuesApi";

/** The two tabs before any value was read: what that means, and the way to read them (or to approve the schema first). A submitted list (`editable` false) stays as it is. */
export function NotRead({ theme, released, editable }: { theme: ThemeState; released: boolean; editable: boolean }) {
  const read = useThemeAction(() => startValues(refOf(theme), null));
  return (
    <>
      <Note action={!editable ? undefined : released
        ? <button type="button" disabled={read.isPending} aria-busy={read.isPending} onClick={() => read.mutate()}>Read the values</button>
        : <a className="button-link secondary" href={machineHref(refOf(theme))}>Open the schema</a>}>
        The values of the schema were not read.
      </Note>
      {editable && !released && <p className="muted">The schema is not approved yet. Open it on the Theme Machine and approve it.</p>}
      <Failure of={read.error} />
    </>
  );
}
