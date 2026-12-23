import { parseIntakeError, rowErrorText } from "../../../lib/holdings";

/** Why a file was not loaded: the message, then one line per wrong row. */
export function IntakeFailure({ error }: { error: Error }) {
  const { message, errors } = parseIntakeError(error);
  return (
    <div className="error-text" role="alert">
      <p>{message}</p>
      {errors.length > 0 && <ul>{errors.map((e, i) => <li key={i}>{rowErrorText(e)}</li>)}</ul>}
    </div>
  );
}
