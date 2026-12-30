import { useEffect, useRef, useState, type ComponentProps } from "react";
import { Icon } from "./Icon";
import { WorkButton } from "./WorkButton";

const COPIED_MS = 1500;

/** Copies, then says so in its own place for a moment. `copy` throws when it did not work: the caller says why, and the button keeps its word. */
export function CopyButton({ copy, children, icon = true, ...rest }: Omit<ComponentProps<"button">, "onClick"> & { copy: () => Promise<unknown>; children: string; icon?: boolean }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const run = async () => {
    setCopied(false);
    try {
      await copy();
    } catch {
      return;
    }
    setCopied(true);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setCopied(false), COPIED_MS);
  };
  return <WorkButton {...rest} onClick={run}>{icon && <Icon name={copied ? "Approve" : "Copy"} />}{copied ? "Copied" : children}</WorkButton>;
}
