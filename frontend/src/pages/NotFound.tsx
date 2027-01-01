import { ScreenHead } from "../components/ScreenHead";

/** An address whose first part no page has (spec nine-medium-ux-findings, slice 5). The address stays, and nothing in the navigation is marked. */
export function NotFound() {
  return (
    <div className="page scr-page">
      <ScreenHead title="Page not found" lead="This page does not exist. The link may be old or mistyped." />
      <p><a className="button-link" href="#/home">Open Home</a></p>
    </div>
  );
}
