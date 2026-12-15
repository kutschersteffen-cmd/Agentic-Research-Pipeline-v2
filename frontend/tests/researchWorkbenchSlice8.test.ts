// Spec research-workbench, slice 8: the Agent page's addresses (AC-63) and its mode (AC-62).
import test from "node:test";
import assert from "node:assert/strict";
import { redirectHash } from "../src/lib/nav.ts";
import { addressMode, agentHref, modeOfSearch } from "../src/lib/agent.ts";

test("#/rfp and #/reporting become modes of #/agent, keeping the id (AC-63)", () => {
  assert.equal(redirectHash("#/rfp"), "#/agent?mode=rfp");
  assert.equal(redirectHash("#/rfp/7"), "#/agent?mode=rfp&project=7");
  assert.equal(redirectHash("#/reporting"), "#/agent?mode=presentation");
  assert.equal(redirectHash("#/reporting/p1"), "#/agent?mode=presentation&id=p1");
  assert.equal(redirectHash("#/agent?mode=rfp"), null);
  assert.equal(redirectHash("#/agent/ask/a1"), null);
});

test("the mode follows the thread, then ?mode=, then the first one the person has (AC-62, AC-63)", () => {
  assert.equal(addressMode(null, "", true), "Ask");
  assert.equal(addressMode(null, "", false), "Plan");
  assert.equal(addressMode({ kind: "ask", id: "a1" }, "", true), "Ask");
  assert.equal(addressMode({ kind: "plan", id: "p1" }, "", true), "Plan");
  assert.equal(addressMode({ kind: "exploration", id: "e1" }, "", true), "Explore");
  assert.equal(addressMode({ kind: "presentation", id: "r1" }, "", true), "Present");
  assert.equal(addressMode(null, "?mode=research", true), "Plan");
  assert.equal(addressMode(null, "?mode=explore", true), "Explore");
  assert.equal(addressMode(null, "?mode=presentation", false), "Plan"); // a viewer cannot make a deck
  assert.equal(addressMode(null, "?mode=nonsense", true), "Ask");
  assert.equal(modeOfSearch("?mode=rfp"), "rfp");
  assert.equal(modeOfSearch(""), null);
});

test("a thread's list row links to its own address", () => {
  assert.equal(agentHref({ kind: "ask", id: "a 1" }), "#/agent/ask/a%201");
  assert.equal(agentHref({ kind: "plan", id: "p1" }), "#/agent/p1");
});
