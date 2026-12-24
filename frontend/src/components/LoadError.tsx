import { useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { QueryClientContext } from "@tanstack/react-query";
import { apiMessage } from "../lib/apiError";
import { Icon } from "./Icon";
import { WorkButton } from "./WorkButton";

/** What a page says when a read failed: what is missing, why, and `Try again`. The button reads every failed query on the screen again,
 * so one click repairs a page whose reads all failed; a page that loads without a query passes `onRetry`. */
export function LoadError({ what, error, onRetry, className = "error-text", children }: {
  what: string; error?: unknown; onRetry?: () => unknown; className?: string; children?: ReactNode;
}) {
  const queries = useContext(QueryClientContext);
  const [kept] = useState(error); // a query clears its error while it reads again; the reason stays on the page until the read is over
  const reason = error || kept ? apiMessage(error || kept).replace(/\.$/, "") : "";
  const pressed = useRef(false);
  // The pressed button goes away with this message; the focus then moves to the page instead of getting lost.
  useEffect(() => () => {
    if (pressed.current && (!document.activeElement || document.activeElement === document.body)) document.getElementById("main")?.focus({ preventScroll: true });
  }, []);
  const retry = async () => {
    pressed.current = true;
    if (onRetry) await onRetry();
    else await queries?.refetchQueries({ type: "active", predicate: (q) => q.state.status === "error" });
  };
  return (
    <div className={`${className} load-error`} role="alert">
      <span>{what} could not be loaded{reason && `: ${reason}`}.{children}</span>
      <WorkButton className="secondary" onClick={retry}><Icon name="Refresh" />Try again</WorkButton>
    </div>
  );
}
