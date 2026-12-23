import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

/** What a screen of the workbench hands to the next one with `navigate(…, { state })`: what to show or open first, or a message. */
export interface Arrival { fieldId?: string; ruleId?: string; edit?: boolean; note?: string }

/** The hand-over this screen was opened with. It counts once: a reload or a way back opens the screen without it. */
export function useArrival(): Arrival {
  const { pathname, search, state } = useLocation();
  const navigate = useNavigate();
  const [arrival] = useState<Arrival>((state as Arrival | null) ?? {});
  useEffect(() => { if (state) void navigate(pathname + search, { replace: true, state: null }); }, [state, pathname, search, navigate]);
  return arrival;
}
