import { useContext } from "react";
import "../../styles/setupButton.css";
import { PanelShowContext } from "../../lib/contextPanel";

/** Opens the panel on its `Setup` tab. A page whose settings live in the panel offers this, as the panel stays closed until a pick
 * (Steffen 2026-12-15: the right panel only shows what is picked on the screen). */
export function SetupButton() {
  const show = useContext(PanelShowContext);
  return <button type="button" className="wsp-btn wsp-ghost" onClick={() => show("setup")}>Setup</button>;
}
