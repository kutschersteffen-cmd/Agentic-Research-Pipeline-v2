/** Holds a tab's place until its page is built (argus-target-state slices 7 and 8 replace it). */
export function ArgusSoon({ what }: { what: string }) {
  return (
    <div className="page">
      <h1>{what}</h1>
      <p className="muted" role="status">This page is not available yet.</p>
    </div>
  );
}
