import test from "node:test";
import assert from "node:assert/strict";
import { shortName, splitAtNames } from "../src/lib/liveNames.ts";
import { paletteItems, taskItem } from "../src/lib/commandPalette.ts";

test("a company is found by its full name or without its legal form, as a whole word, once", () => {
  assert.equal(shortName("RWE AG"), "RWE");
  assert.equal(shortName("Acme Holdings plc"), "Acme Holdings");
  assert.equal(shortName("3M"), "3M");
  assert.deepEqual(splitAtNames("RWE leads. RWE AG again, not RWEX.", ["RWE AG"]), [{ text: "RWE", name: "RWE AG" }, { text: " leads. RWE AG again, not RWEX." }]);
  assert.deepEqual(splitAtNames("Ask Siemens Energy, not Siemens.", ["Siemens AG", "Siemens Energy AG"]).filter((p) => p.name).map((p) => [p.text, p.name]), [["Siemens Energy", "Siemens Energy AG"], ["Siemens", "Siemens AG"]]);
  assert.deepEqual(splitAtNames("Nothing here", []), [{ text: "Nothing here" }]);
});

test("the search finds the tasks that wait, before the runs", () => {
  const task = taskItem({ id: "T/1", title: "Heat pumps", about: "Alpha, Beta" });
  assert.deepEqual(task, { label: "Heat pumps", hint: "Inbox · Alpha, Beta", href: "#/inbox?task=T%2F1" });
  assert.deepEqual(paletteItems([], [{ label: "run", href: "#/r" }], [task]).slice(-2).map((i) => i.label), ["Heat pumps", "run"]);
});
