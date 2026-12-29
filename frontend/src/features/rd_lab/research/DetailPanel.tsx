import { useContext, useEffect, useRef, type ComponentProps } from "react";
import { PanelHideContext } from "../../../lib/contextPanel";
import { useStableCallback } from "../../../lib/useStableCallback";
import { SidePanel } from "../../../pages/theme-builder/parts";

/** The details of what was picked. When its row goes with a new version or another step, the panel closes too instead of staying empty. */
export function DetailPanel(props: ComponentProps<typeof SidePanel>) {
  const hide = useStableCallback(useContext(PanelHideContext));
  const here = useRef(false);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
      setTimeout(() => { if (!here.current) hide(); }); // React's strict mode takes an effect away and brings it back at once
    };
  }, [hide]);
  return <SidePanel {...props} />;
}
