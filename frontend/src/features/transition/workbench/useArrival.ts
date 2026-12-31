import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

/** What a screen of the workbench hands to the next one with `navigate(…, { state })`: what to show or open first, a message, or that the schema
 * was made just now, so its page takes the focus from the button that is gone. `forRelease`: the release waits for this rule or field, so saving it leads back there. */
export interface Arrival { fieldId?: string; ruleId?: string; edit?: boolean; note?: string; made?: boolean; forRelease?: boolean; }

/** The hand-over this screen was opened with. It counts once: a reload or a way back opens the screen without it. */
export function useArrival(): Arrival {
  const { pathname, search, state } = useLocation();
  const navigate = useNavigate();
  const [arrival] = useState<Arrival>((state as Arrival | null) ?? {});
  useEffect(() => { if (state) void navigate(pathname + search, { replace: true, state: null }); }, [state, pathname, search, navigate]);
  return arrival;
}
