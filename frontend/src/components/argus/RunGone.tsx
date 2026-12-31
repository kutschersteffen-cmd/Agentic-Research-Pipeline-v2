/** What a page of one run says when that run does not exist. */
export function RunGone() {
  return (
    <>
      <p role="status">This run does not exist. It may have been deleted.</p>
      <p><a className="button-link" href="#/argus/runs">Open Run history</a></p>
    </>
  );
}
