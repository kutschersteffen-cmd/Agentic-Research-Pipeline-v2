// Spec engagement-desk, slice 2: what the Engagements pages say about an engagement.
import test from "node:test";
import assert from "node:assert/strict";
import { engagementPath, eventText, goalText, metaText, nextEscalations, stageText } from "../src/features/stewardiq/desk/engagements.ts";

test("only the stages above the current one are offered", () => {
  assert.equal(nextEscalations("private_engagement").length, 5);
  assert.deepEqual(nextEscalations("escalation_to_chair"), ["vote_against_management", "file_or_cofile_resolution", "public_statement"]);
  assert.deepEqual(nextEscalations("public_statement"), []);
  assert.equal(stageText("escalation_to_chair"), "Stage 3\u2003Escalation to Chair");
});

test("an engagement without a goal says why", () => {
  assert.equal(goalText({ goal: "Publish a target", purpose: "change" }), "Publish a target");
  assert.equal(goalText({ goal: null, purpose: "information" }), "Information talk");
  assert.equal(goalText({ goal: null, purpose: "change" }), "No goal yet");
});

test("the line under the goal leaves out what is not stored", () => {
  const objective = { objective_id: "o", description: "d", measured_by: "25 % less", target_date: "2027-06-30" };
  assert.equal(metaText({ theme: "Transition", objective, lead: "A. Lead" }), "Transition\u2003Measured by: 25 % less\u2003Until 30 Jun 2027\u2003Lead: A. Lead");
  assert.equal(metaText({ theme: "Nature", objective: null, lead: null }), "Nature\u2003Lead: none");
});

test("days in the text of an event read as everywhere in the app", () => {
  assert.equal(eventText("Until 2027-10-19 instead of 2027-07-01."), "Until 19 Oct 2027 instead of 1 Jul 2027.");
});

test("an id is safe in the address", () => assert.equal(engagementPath("a/b", "prepare"), "#/engagements/a%2Fb/prepare"));
