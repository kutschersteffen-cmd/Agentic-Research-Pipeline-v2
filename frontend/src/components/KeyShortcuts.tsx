import { Fragment, useEffect, useRef, useState } from "react";
import { G_KEYS, G_WAIT_MS, ASK_KEY, plainKey, type KeyHints } from "../lib/keys";
import { Modal } from "./ui/Modal";

const MODIFIERS = new Set(["Shift", "Control", "Alt", "Meta"]);

const Keys = ({ keys }: { keys: string[] }) => (
  <>{keys.map((k, i) => <Fragment key={k}>{i > 0 && " "}<kbd>{k}</kbd></Fragment>)}</>
);

/**
 * The keyboard layer of the app shell (spec linear-a-brand, slice 4): `G` then a letter jumps to an area, `?` lists the keys.
 * The key after `G` is consumed (the capture listener stops it before any page shortcut); a key that is no destination does nothing.
 * `pageKeys` are the current page's own keys, listed in the help.
 */
export function KeyShortcuts({ pageKeys }: { pageKeys: KeyHints }) {
  const [pending, setPending] = useState(false);
  const [help, setHelp] = useState(false);
  const timer = useRef<number>(undefined);

  useEffect(() => {
    let waiting = false;
    const end = () => { waiting = false; window.clearTimeout(timer.current); setPending(false); };
    const onKey = (e: KeyboardEvent) => {
      if (!plainKey(e) || MODIFIERS.has(e.key)) return;
      if (waiting) {
        e.preventDefault();
        e.stopPropagation();
        const to = G_KEYS.find(([k]) => k === e.key.toLowerCase());
        end();
        if (to) window.location.hash = to[1].slice(1);
      } else if (e.key.toLowerCase() === "g" && !e.repeat) {
        waiting = true;
        setPending(true);
        timer.current = window.setTimeout(end, G_WAIT_MS);
      } else if (e.key === "?") {
        e.preventDefault();
        setHelp(true);
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.clearTimeout(timer.current);
    };
  }, []);

  const own = pageKeys.filter(([keys]) => keys.join() !== "J,K");
  return (
    <>
      {pending && <p className="g-hint" role="status">G …</p>}
      {help && (
        <Modal title="Keyboard shortcuts" onClose={() => setHelp(false)} compact>
          <dl className="key-help">
            <div><dt><Keys keys={["⌘K"]} /></dt><dd>Search or jump to a screen</dd></div>
            {G_KEYS.map(([k, , name]) => <div key={k}><dt><Keys keys={["G", k.toUpperCase()]} /></dt><dd>Go to {name}</dd></div>)}
            <div><dt><Keys keys={["J", "K"]} /></dt><dd>Move down and up a list</dd></div>
            <div><dt><Keys keys={ASK_KEY[0]} /></dt><dd>Agent ARP beside the page</dd></div>
            {own.map(([keys, does]) => <div key={does}><dt><Keys keys={keys} /></dt><dd>{does[0].toUpperCase() + does.slice(1)}</dd></div>)}
          </dl>
        </Modal>
      )}
    </>
  );
}
