import { createContext, useContext, useState, type MouseEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { PaneGrip } from "./PaneGrip";

/** Where a workspace page puts its own left pane (`LeftPane`), and what a pick in it does. */
const LeftSlot = createContext<{ slot: HTMLElement | null; onPick: () => void }>({ slot: null, onPick: () => undefined });

type Props = {
  /** The left pane's content, or `"page"`: the page of the workspace renders it itself, through `LeftPane`. `null`: no left pane. */
  leftPane: ReactNode | "page" | null;
  listW: number;
  onListW: (px: number) => void;
  /** The page. */
  children: ReactNode;
  /** The pane on the right (the app's `ContextPanel`), when it is open. */
  rightPane: ReactNode;
  /** A link or button of the left pane was used: on a phone the page takes the screen. */
  onPick: () => void;
  /** On a phone the left pane can be the whole screen: its name then. The pane is the main landmark and has the screen's heading. */
  listTitle?: string | null;
};

/** The three columns every workspace screen sits in, inside the app grid beside the `Rail` (spec workbench-shell 3.1): the left pane
 * with its grip, `<main>`, and the right pane. Argus and Theme Lab keep their left pane's state in the page, so they hand it to the
 * shell with `LeftPane` instead of a `leftPane` node. */
export function WorkbenchShell({ leftPane, listW, onListW, children, rightPane, onPick, listTitle = null }: Props) {
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  return (
    <LeftSlot.Provider value={{ slot, onPick }}>
      {leftPane !== null && (
        <div className="wb-list-wrap" role={listTitle ? "main" : undefined} tabIndex={listTitle ? -1 : undefined}>
          {listTitle && <h1 className="visually-hidden">{listTitle}</h1>}
          {leftPane === "page" ? <div ref={setSlot} className="wb-left-slot" /> : leftPane}
          <PaneGrip label="Resize workspace pane" value={listW} min={168} max={360} onChange={onListW} onReset={() => onListW(228)} />
        </div>
      )}
      <main className="app-main" id="main" tabIndex={-1}>{children}</main>
      {rightPane}
    </LeftSlot.Provider>
  );
}

/** A workspace page's left pane, shown in the shell's left column (nothing while the shell has no such column). */
export function LeftPane({ children }: { children: ReactNode }) {
  const { slot, onPick } = useContext(LeftSlot);
  // A button that opens or closes a group (`aria-expanded`) is not a pick.
  const picked = (e: MouseEvent<HTMLDivElement>) => (e.target as HTMLElement).closest("a, button:not([aria-expanded])") && onPick();
  return slot ? createPortal(<div className="wb-left-slot" onClick={picked}>{children}</div>, slot) : null;
}
