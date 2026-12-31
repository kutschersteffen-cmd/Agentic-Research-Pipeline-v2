import { useContext, useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { WindowPlace, type Arrival } from "./place";

/** The hand-over this screen was opened with. It counts once: a reload or a way back opens the screen without it. */
export function useArrival(): Arrival {
  const { pathname, search, state } = useLocation();
  const navigate = useNavigate();
  const inWindow = useContext(WindowPlace);
  const [arrival] = useState<Arrival>(inWindow?.arrival ?? (state as Arrival | null) ?? {});
  useEffect(() => { if (!inWindow && state) void navigate(pathname + search, { replace: true, state: null }); }, [inWindow, state, pathname, search, navigate]);
  return arrival;
}
