import { useEffect, useRef, useState, type ComponentProps } from "react";

/** A button whose click starts one request: locked, with the loading wheel, until the promise settles.
 * A locked button loses the focus, so it takes it back unless the focus has moved on. */
export function WorkButton({ onClick, disabled, ...rest }: Omit<ComponentProps<"button">, "onClick"> & { onClick: () => Promise<unknown> }) {
  const [working, setWorking] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const hadFocus = useRef(false);
  useEffect(() => {
    if (working || !hadFocus.current) return;
    hadFocus.current = false;
    if (document.activeElement === document.body) button.current?.focus({ preventScroll: true });
  }, [working]);
  const start = () => {
    hadFocus.current = document.activeElement === button.current;
    setWorking(true);
    void onClick().finally(() => setWorking(false));
  };
  return <button type="button" {...rest} ref={button} disabled={disabled || working} aria-busy={working} onClick={start} />;
}
