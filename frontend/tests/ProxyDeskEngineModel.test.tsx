// Proxy Desk Voting Policy Engine (spec proxy-desk-rules-builder, slice 5): the rule model behind the editor, against the 63 starter rules.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { criterionName, rangeOf, valueText } from "../src/features/stewardiq/proxybeacon/engine/labels";
import { testProblem } from "../src/features/stewardiq/proxybeacon/engine/release";
import {
  changedRules, clone, conditionText, factsOf, groupOf, isOn, isOwn, limitOf, nameOfRule, ownId, ownPosition, putBack, restOfWhen, responsibleOf, ruleSentence, rulesOf,
  scopeLabel, scopeOf, slotCondition, toSlot, whoLabel, whoOf, withLimit, withOnlyIf, withoutRule, withRule, withScope, withWho, WHO, type Ctx,
} from "../src/features/stewardiq/proxybeacon/engine/rule";
import { BLANK, ruleFromTemplate, TEMPLATES } from "../src/features/stewardiq/proxybeacon/engine/templates";
import type { Guidelines, Rule } from "../src/features/stewardiq/proxybeacon/votes";

const STARTER = JSON.parse(readFileSync("tests/fixtures/proxyDeskStarterRules.json", "utf8")) as Guidelines;
const rules = rulesOf(STARTER);
const ctx: Ctx = { rows: new Map(), positions: STARTER.positions };
const byId = (id: string): Rule => rules.find((r) => r.rule_id === id) as Rule;

describe("the starter rules stay as they are", () => {
  it("has 63 rules and 46 positions", () => {
    expect([rules.length, STARTER.positions.length]).toEqual([63, 46]);
  });

  it("gives every condition back unchanged after the editor has read it", () => { // AC-108: apply unchanged writes nothing
    for (const r of rules) {
      expect(slotCondition(toSlot(r.fires_if))).toEqual(r.fires_if ?? null);
      expect(slotCondition(toSlot(r.unless))).toEqual(r.unless ?? null);
      expect(withOnlyIf(r, restOfWhen(r))).toEqual(r);
    }
  });

  it("gives every rule a sentence, a name, a person and a scope", () => {
    for (const r of rules) {
      expect(nameOfRule(r)).not.toBe("");
      expect(ruleSentence(r, ctx)).not.toContain("[object");
      expect(whoLabel(r)).not.toBe("");
      expect(["all", "high", "markets", "sectors"]).toContain(scopeOf(r));
      expect(groupOf(r, STARTER.positions)).toMatch(/^(accountability|board|pay)$/);
    }
  });

  it("puts rules in the three groups by their position", () => {
    const groups = new Set(rules.map((r) => groupOf(r, STARTER.positions)));
    expect([...groups].sort()).toEqual(["accountability", "board", "pay"]);
    expect(groupOf(byId("board.attendance"), STARTER.positions)).toBe("board");
  });

  it("counts no change when nothing changed, and names the rule that changed", () => {
    expect(changedRules(STARTER, clone(STARTER))).toEqual([]);
    const off = withRule(STARTER, { ...byId("board.attendance"), enabled: false });
    expect(changedRules(STARTER, off)).toEqual(["board.attendance"]);
    expect(isOn(byId("board.attendance"))).toBe(true);
  });
});

describe("for whom", () => {
  it("reads and writes every choice back", () => {
    const r = byId("board.attendance");
    for (const w of WHO) {
      const next = withWho(r, w.id);
      expect(whoOf(next)).toBe(w.id);
    }
  });

  it("writes the responsible person, with defaults, and never recommends for", () => {
    const r = withWho({ ...byId("board.attendance"), result: "for" }, "resp:environment:chair");
    expect(r.responsible).toEqual({ topic: "environment", members: "chair", if_unknown: "refer", if_not_up: "nomination_committee_chair" });
    expect(r.result).toBe("against");
    expect(responsibleOf(r)?.if_unknown).toBe("refer");
    expect(responsibleOf(byId("board.attendance"))).toBeNull();
    expect(whoLabel(r)).toBe("Person responsible for the environment");
  });

  it("keeps a chosen fallback when the topic changes, and drops the person when a role is chosen", () => {
    const base = withWho(byId("board.attendance"), "resp:social:all");
    const fb = { ...base, responsible: { ...base.responsible!, if_unknown: "board_chair" as const } };
    expect(withWho(fb, "resp:audit:chair").responsible?.if_unknown).toBe("board_chair");
    const role = withWho(fb, "role:board_chair");
    expect(role.responsible).toBeUndefined();
    expect(role.roles).toEqual(["board_chair"]);
  });

  it("writes the executive leaf for executive and non-executive directors", () => {
    const exec = withWho(byId("board.attendance"), "exec");
    expect(exec.when).toEqual({ fact: "is_executive", op: "==", value: true });
    expect(whoOf(exec)).toBe("exec");
    const non = withWho(exec, "nonexec");
    expect(non.when).toEqual({ fact: "is_executive", op: "is_not_true" });
    expect(whoOf(withWho(non, "every"))).toBe("every");
    expect(withWho(non, "every").when).toBeUndefined();
  });

  it("keeps the other conditions of `when` next to the executive leaf", () => {
    const r: Rule = { ...byId("board.attendance"), when: { fact: "market", op: "==", value: "US" } };
    const exec = withWho(r, "exec");
    expect(exec.when).toEqual({ all: [{ fact: "is_executive", op: "==", value: true }, { fact: "market", op: "==", value: "US" }] });
    expect(restOfWhen(exec).items).toEqual([{ fact: "market", op: "==", value: "US" }]);
    const any: Rule = { ...r, when: { any: [{ fact: "market", op: "==", value: "US" }, { fact: "market", op: "==", value: "UK" }] } };
    expect(whoOf(withWho(any, "exec"))).toBe("exec");
  });

  it("knows the other ballot items and says so for kinds it has no word for", () => {
    expect(whoOf({ ...byId("board.attendance"), kinds: ["say_on_pay"] })).toBe("sop");
    expect(whoOf({ ...byId("board.attendance"), kinds: ["auditor_ratification"] })).toBe("aud");
    expect(whoOf(withWho(byId("board.attendance"), "sh"))).toBe("sh");
    expect(whoOf(withWho(byId("board.attendance"), "sop"))).toBe("sop");
    expect(whoOf(withWho(byId("board.attendance"), "aud"))).toBe("aud");
    const odd: Rule = { ...byId("board.attendance"), kinds: ["merger"] };
    expect(whoOf(odd)).toBeNull();
    expect(whoLabel(odd)).toBe("Merger");
    expect(whoOf({ ...byId("board.attendance"), roles: ["a", "b"] })).toBeNull();
    expect(whoOf({ ...byId("board.attendance"), roles: ["unknown_role"] })).toBeNull();
  });
});

describe("applies to", () => {
  it("writes markets, sectors and the high-emitter leaf, and takes them away again", () => {
    const r = byId("board.attendance");
    const high = withScope(r, "high");
    expect(scopeOf(high)).toBe("high");
    expect(scopeLabel(high)).toBe("High-emitting sectors only");
    const markets = withScope(high, "markets", ["US", "UK"]);
    expect([scopeOf(markets), markets.markets, markets.when]).toEqual(["markets", ["US", "UK"], undefined]);
    expect(scopeLabel(markets)).toBe("Markets: US, UK");
    const sectors = withScope(markets, "sectors", ["Energy"]);
    expect([scopeOf(sectors), sectors.markets, sectors.sectors]).toEqual(["sectors", undefined, ["Energy"]]);
    expect(scopeLabel(sectors)).toBe("Sectors: Energy");
    expect(withScope(sectors, "all")).toEqual(r);
    expect(scopeLabel(r)).toBe("All companies");
  });
});

describe("the slider", () => {
  it("moves a literal in the rule and a parameter in the position", () => {
    const withLiteral = rules.find((r) => limitOf(r, ctx)?.param === null) as Rule | undefined;
    const withParameter = rules.find((r) => limitOf(r, ctx)?.param) as Rule;
    expect(withParameter).toBeTruthy();
    const lim = limitOf(withParameter, ctx)!;
    const moved = withLimit(withParameter, STARTER.positions, lim, lim.value + lim.step);
    expect(moved.rule).toBe(withParameter);
    const pos = moved.positions.find((p) => p.issue_id === withParameter.issue_id)!;
    expect(JSON.stringify(pos.parameters)).toContain(String(lim.value + lim.step));
    const after = withRule({ ...STARTER, positions: moved.positions }, moved.rule);
    expect(changedRules(STARTER, after)).toContain(withParameter.rule_id);
    if (withLiteral) {
      const l2 = limitOf(withLiteral, ctx)!;
      const m2 = withLimit(withLiteral, STARTER.positions, l2, l2.value + 1);
      expect(limitOf(m2.rule, ctx)?.value).toBe(l2.value + 1);
    }
  });

  it("offers no slider where a rule has no single number", () => {
    expect(limitOf({ ...byId("board.attendance"), fires_if: { fact: "a", op: "is_not_true" } }, ctx)).toBeNull();
    expect(limitOf({ ...byId("board.attendance"), fires_if: undefined }, ctx)).toBeNull();
  });

  it("counts a moved limit as a change of every rule that reads it", () => {
    const r = rules.find((x) => limitOf(x, ctx)?.param) as Rule;
    const lim = limitOf(r, ctx)!;
    const { positions } = withLimit(r, STARTER.positions, lim, lim.value + lim.step);
    const readers = rules.filter((x) => x.issue_id === r.issue_id && JSON.stringify(x).includes(`"${lim.param}"`)).map((x) => x.rule_id);
    expect(changedRules(STARTER, { ...STARTER, positions }).sort()).toEqual(readers.sort());
  });
});

describe("own rules", () => {
  it("makes a free id from the name", () => {
    expect(ownId("Serious Climate Failure!", [])).toBe("own.serious_climate_failure");
    expect(ownId("Serious Climate Failure!", ["own.serious_climate_failure", "own.serious_climate_failure_2"])).toBe("own.serious_climate_failure_3");
    expect(ownId("???", [])).toBe("own.rule");
    expect(isOwn({ ...byId("board.attendance"), rule_id: "own.x" })).toBe(true);
  });

  it("adds, replaces and removes a rule, with its tests, and relaxes a position left without rules", () => {
    const t = TEMPLATES[0];
    const { rule, position } = ruleFromTemplate(t, rules.map((r) => r.rule_id));
    expect(rule.rule_id.startsWith("own.")).toBe(true);
    expect(position.required).toBe(false);
    const added = withRule(STARTER, rule, [...STARTER.positions, position]);
    expect(rulesOf(added)).toHaveLength(64);
    expect(changedRules(STARTER, added)).toEqual([rule.rule_id]);
    const renamed = withRule(added, { ...rule, name: "Other" });
    expect(rulesOf(renamed)).toHaveLength(64);
    const gone = withoutRule({ ...added, tests: [{ rule_id: rule.rule_id, name: "t", positions: [], expect: {} } as never] }, rule.rule_id);
    expect(rulesOf(gone)).toHaveLength(63);
    expect(gone.tests).toEqual([]);
    const single = withoutRule({ positions: [{ ...position, required: true }], rules: [rule] }, rule.rule_id);
    expect(single.positions[0].required).toBe(false);
    expect(withoutRule(STARTER, "does.not.exist")).toEqual({ ...STARTER, tests: STARTER.tests ?? [] });
  });

  it("builds an own position from the rule", () => {
    const p = ownPosition({ ...byId("board.attendance"), rule_id: "own.a", issue_id: "own.a", rationale: "Why" }, "pay");
    expect(p).toMatchObject({ issue_id: "own.a", group: "pay", required: false, rationale: "Why", action: "against", vote_target: "director_election" });
  });

  it("makes a valid rule of every template", () => {
    for (const t of [...TEMPLATES, BLANK]) {
      const { rule, position } = ruleFromTemplate(t, ["own.x"]);
      expect(rule.rule_id).toBe(position.issue_id);
      expect(rule.name).toBe(t.name);
      expect(factsOf(rule).length).toBeGreaterThan(0);
      expect(ruleSentence(rule, ctx)).not.toBe("");
      expect(whoOf(rule)).toBe(t.who);
    }
  });
});

describe("words", () => {
  it("names criteria and writes values", () => {
    expect(criterionName("attendance_pct")).not.toBe("attendance_pct");
    expect(criterionName("some_new_key")).toBe("Some new key");
    expect(criterionName("x", { key: "x", name: "My own" } as never)).toBe("My own");
    expect(valueText(true, null)).toBe("yes");
    expect(valueText(false, null)).toBe("no");
    expect(valueText(75, "%")).toBe("75%");
    expect(valueText(3, "years")).toBe("3 years");
    expect(valueText("text", null)).toBe("text");
    const [min, max, step] = rangeOf({ key: "attendance_pct", unit: "%" }, 75);
    expect(min).toBeLessThan(75);
    expect(max).toBeGreaterThan(75);
    expect(step).toBeGreaterThan(0);
    const [a, b, c] = rangeOf(undefined, 12);
    expect(a <= 12 && 12 <= b && c > 0).toBe(true);
  });

  it("writes a condition in words", () => {
    expect(conditionText({ fact: "attendance_pct", op: "<", value: 75 }, ctx, byId("board.attendance"))).toContain("below 75");
    expect(conditionText({ any: [{ fact: "controlled_company", op: "is_not_true" }, { fact: "attendance_pct", op: ">=", value: 90 }] }, ctx, byId("board.attendance"))).toContain(" or ");
  });

  it("says what blocks a release", () => {
    expect(testProblem({ errors: [], tests: [], untested: [] })).toBe("");
    expect(testProblem({ errors: ["bad"], tests: [], untested: [] } as never)).toContain("bad");
    expect(testProblem({ errors: [], tests: [{ rule_id: "board.attendance", ok: false }], untested: [{ rule_id: "own.x" }] } as never)).toContain("A test is missing or fails for:");
  });

  it("does not hold back a release for a rule that is switched off", () => {
    const check = { errors: [], tests: [{ rule_id: "board.attendance", ok: false }], untested: [{ rule_id: "own.x" }] } as never;
    expect(testProblem(check, new Set(["board.attendance", "own.x"]))).toBe("");
    expect(testProblem(check, new Set(["own.x"]))).toContain("A test is missing or fails for:");
  });

  it("puts a deleted rule back at its place with its tests, and leaves the rest as it is", () => {
    const c = STARTER;
    const [first, second] = rulesOf(c);
    const tests = (c.tests ?? []).filter((t) => t.rule_id === first.rule_id);
    const without = withoutRule(c, first.rule_id);
    const other = withRule(without, { ...second, enabled: false });
    const back = putBack(other, first, 0, tests, true);
    expect(rulesOf(back)[0].rule_id).toBe(first.rule_id);
    expect(isOn(rulesOf(back)[1])).toBe(false);
    expect((back.tests ?? []).filter((t) => t.rule_id === first.rule_id)).toHaveLength(tests.length);
  });
});
