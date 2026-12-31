import { type ThemeState, refOf } from "../../theme-builder/themeApi";
import { machineHref } from "../../theme-builder/address";
import { Failure, Note } from "../../theme-builder/parts";
import { useReadValues } from "./ReadValues";

/** The two tabs before any value was read: what that means, and the way to read them (or to approve the schema first). A submitted list (`editable` false) stays as it is. */
export function NotRead({ theme, released, editable }: { theme: ThemeState; released: boolean; editable: boolean }) {
  const read = useReadValues(refOf(theme));
  return (
    <>
      <Note action={!editable ? undefined : released
        ? read.button
        : <a className="button-link secondary" href={machineHref(refOf(theme))}>Open the schema</a>}>
        The values of the schema were not read.
      </Note>
      {editable && !released && <p className="muted">The schema is not approved yet. Open it on the Theme Machine and approve it.</p>}
      {editable && read.form}
      <Failure of={read.error} />
    </>
  );
}
