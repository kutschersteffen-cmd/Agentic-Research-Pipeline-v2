/** @vitest-environment jsdom */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { LoadError } from "../src/components/LoadError";
import { createQueryClient } from "../src/lib/queryClient";

afterEach(cleanup);

it("says what is missing and why without the status code, and reads what failed again", async () => {
  const read = vi.fn().mockRejectedValueOnce(new Error("500: The store is down")).mockResolvedValue("Ten rows");
  const other = vi.fn().mockResolvedValue("Kept");
  function Page() {
    const rows = useQuery({ queryKey: ["rows"], queryFn: read, retry: false });
    const more = useQuery({ queryKey: ["more"], queryFn: other, retry: false });
    return <>{rows.isError && <LoadError what="The rows" error={rows.error} />}<p>{rows.data}</p><p>{more.data}</p></>;
  }
  render(<QueryClientProvider client={createQueryClient()}><main id="main" tabIndex={-1}><Page /></main></QueryClientProvider>);
  expect((await screen.findByRole("alert")).textContent).toBe("The rows could not be loaded: The store is down.Try again");
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Ten rows")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(document.activeElement?.id).toBe("main"); // the button is gone, so the focus moves to the page
  expect(other).toHaveBeenCalledOnce(); // what did load is not read again
});

it("uses the page's own way to load, also outside a query client, and locks the button meanwhile", async () => {
  let done = () => {};
  const load = vi.fn(() => new Promise<void>((resolve) => { done = resolve; }));
  render(<LoadError what="The schedule" onRetry={load} />);
  const button = screen.getByRole("button", { name: "Try again" }) as HTMLButtonElement;
  expect(screen.getByRole("alert").textContent).toBe("The schedule could not be loaded.Try again");
  button.focus();
  fireEvent.click(button);
  expect(load).toHaveBeenCalledOnce();
  expect(button.disabled).toBe(true);
  button.blur(); // what a browser does with a locked button
  done();
  await waitFor(() => expect(button.disabled).toBe(false));
  await waitFor(() => expect(document.activeElement).toBe(button)); // it failed again: the next Enter tries once more
});
