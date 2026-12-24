import { ruleName } from "../reviews";
import type { RulesCheck } from "../votes";

/** Why a policy cannot be sent for release: a rule whose tests fail or that has none; "" when every rule is tested. */
export function testProblem({ errors, tests, untested }: RulesCheck): string {
  if (errors.length > 0) return errors.join(" ");
  const failing = [...new Set([...tests.filter((t) => !t.ok).map((t) => t.rule_id), ...untested.map((u) => u.rule_id)])];
  return failing.length > 0 ? `A test is missing or fails for: ${failing.map(ruleName).join(", ")}.` : "";
}
