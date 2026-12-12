// surfaceGround finds what an Orb in a card is drawn onto (docs/superpowers/specs/2026-12-12-orb-drawn.md, Slice 1 item 3).
// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { surfaceGround } from "../src/lib/orbMotion";

const mount = (outer: string, inner: string) => {
  const card = document.createElement("section");
  card.style.backgroundColor = outer;
  const stage = document.createElement("div");
  stage.style.backgroundColor = inner;
  const orb = document.createElement("div");
  stage.append(orb);
  card.append(stage);
  document.body.append(card);
  return orb;
};

afterEach(() => {
  document.body.innerHTML = "";
  document.documentElement.style.removeProperty("--arp-ground");
});

describe("surfaceGround", () => {
  it("takes the nearest ancestor with an opaque background", () => {
    const rgb = surfaceGround(mount("rgb(255, 0, 0)", "rgb(0, 51, 102)"), false).rgb;
    expect(rgb).toEqual([0, 51 / 255, 102 / 255]);
  });

  it("skips a see-through background and keeps the theme flag", () => {
    const ground = surfaceGround(mount("rgb(255, 0, 0)", "rgba(0, 0, 0, 0.5)"), true);
    expect(ground).toEqual({ rgb: [1, 0, 0], light: true });
  });

  it("falls back to the page ground when nothing is opaque", () => {
    document.documentElement.style.setProperty("--arp-ground", "#0B0E14");
    expect(surfaceGround(mount("transparent", "transparent"), false).rgb).toEqual([11 / 255, 14 / 255, 20 / 255]);
  });

  it("falls back to black when there is no ground token either", () => {
    expect(surfaceGround(mount("transparent", "transparent"), false).rgb).toEqual([0, 0, 0]);
  });
});
