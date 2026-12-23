import { useState, type ComponentProps } from "react";

/** A button whose click starts one request: locked, with the loading wheel, until the promise settles. */
export function WorkButton({ onClick, disabled, ...rest }: Omit<ComponentProps<"button">, "onClick"> & { onClick: () => Promise<unknown> }) {
  const [working, setWorking] = useState(false);
  const start = () => {
    setWorking(true);
    void onClick().finally(() => setWorking(false));
  };
  return <button type="button" {...rest} disabled={disabled || working} aria-busy={working} onClick={start} />;
}
