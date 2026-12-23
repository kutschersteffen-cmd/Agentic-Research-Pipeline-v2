/** What stands in place of the figures while they load: a line of text and grey blocks. */
export const LoadingFigures = () => (
  <>
    <p className="muted loading" role="status">Loading the figures…</p>
    <div className="pf-loading" /><div className="pf-loading" /><div className="pf-loading" />
  </>
);
