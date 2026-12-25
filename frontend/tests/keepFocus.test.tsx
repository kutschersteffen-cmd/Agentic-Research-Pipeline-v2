// Proxy Desk Research: the pressed button goes away with its press, and focus stays in the same item.
import { afterEach, expect, it, vi } from "vitest";
import { keepFocus } from "../src/features/stewardiq/proxybeacon/desk/Research";

afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ""; });

it("waits while the pressed button is still in its item, then focuses the item's first button", () => {
  document.body.innerHTML = `<li data-item="M1-1"><div class="dk-do"><button id="pressed">Confirm</button></div></li>`;
  const frames: FrameRequestCallback[] = [];
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => frames.push(cb));
  document.getElementById("pressed")!.focus();
  keepFocus("M1-1");
  frames.shift()!(0); // the frame comes before the button is gone
  expect(frames).toHaveLength(1); // so it asks for the next frame
  document.querySelector(".dk-do")!.innerHTML = `<button id="undo">Undo</button>`; // the pressed button is replaced
  frames.shift()!(0);
  expect(document.activeElement?.id).toBe("undo");
  expect(frames).toHaveLength(0);
});

it("leaves focus alone when it already moved to another place", () => {
  document.body.innerHTML = `<li data-item="M1-1"><div class="dk-do"><button>Confirm</button></div></li><input id="elsewhere" />`;
  const frames: FrameRequestCallback[] = [];
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => frames.push(cb));
  document.getElementById("elsewhere")!.focus();
  keepFocus("M1-1");
  frames.shift()!(0);
  expect(document.activeElement?.id).toBe("elsewhere");
  expect(frames).toHaveLength(0);
});
