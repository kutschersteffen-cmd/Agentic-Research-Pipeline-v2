import { ruleName } from "../reviews";
import type { RulesCheck } from "../votes";

/** Why a policy cannot be sent for release: a rule that is on and whose tests fail or that has none; "" when every such rule is tested. */
export function testProblem({ errors, tests, untested }: RulesCheck, off: ReadonlySet<string> = new Set()): string {
  if (errors.length > 0) return errors.join(" ");
  const failing = [...new Set([...tests.filter((t) => !t.ok).map((t) => t.rule_id), ...untested.map((u) => u.rule_id)])].filter((id) => !off.has(id));
  return failing.length > 0 ? `A test is missing or fails for: ${failing.map(ruleName).join(", ")}.` : "";
}
