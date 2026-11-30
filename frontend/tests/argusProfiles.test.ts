import { test } from "node:test";
import assert from "node:assert/strict";
import { NO_OVERRIDES, copyName, effectiveSettings, nextOverrides, pickedProfile, sameOverrides, usageLine } from "../src/lib/argusProfiles.ts";
import type { ArgusProfile, ArgusProfileSettings } from "../src/types.ts";

const settings: ArgusProfileSettings = { mode: "normal", passages_per_field: 12, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25, run_review: true };
const profile = (name: string, over: Partial<ArgusProfile> = {}): ArgusProfile => ({ name, default: false, settings, ...over });

test("the flow's profile when it exists, else the default", () => {
  const list = [profile("Standard", { default: true }), profile("Quick")];
  assert.equal(pickedProfile(list, "Quick")?.name, "Quick");
  assert.equal(pickedProfile(list, "Gone")?.name, "Standard");
  assert.equal(pickedProfile(list, null)?.name, "Standard");
  assert.equal(pickedProfile([], null), undefined);
});

test("overrides lie on the profile; a value equal to the profile's is no override", () => {
  const o = nextOverrides(settings, NO_OVERRIDES, { passages_per_field: 5 });
  assert.equal(o.passages_per_field, 5);
  assert.equal(o.mode, null);
  assert.equal(effectiveSettings(settings, o).passages_per_field, 5);
  assert.equal(effectiveSettings(settings, o).mode, "normal");
  assert.equal(nextOverrides(settings, o, { passages_per_field: 12 }).passages_per_field, null);
  assert.deepEqual(nextOverrides(settings, o, { model: "m-1" }).model, "m-1");
  assert.equal(nextOverrides(settings, o, { model: "m-1" }).passages_per_field, 5); // an earlier override stays
});

test("overrides are the same whatever their empty keys", () => {
  assert.ok(sameOverrides(undefined, NO_OVERRIDES));
  assert.ok(!sameOverrides({ ...NO_OVERRIDES, ocr: "off" }, NO_OVERRIDES));
});

test("usage counts the runs whose profile starts with the name", () => {
  const runs = [{ params: { settings_profile: "Standard" } }, { params: { settings_profile: "Standard (changed)" } }, { params: {} }, { params: { settings_profile: "Quick" } }];
  assert.equal(usageLine(profile("Standard", { default: true }), runs), "Default · used by 2 runs");
  assert.equal(usageLine(profile("Quick"), runs), "used by 1 run");
});

test("a copy gets the next free name", () => {
  assert.equal(copyName("Quick", ["Quick"]), "Quick copy");
  assert.equal(copyName("Quick", ["Quick", "Quick copy"]), "Quick copy 2");
  assert.ok(copyName("x".repeat(60), ["x".repeat(60)]).length <= 60);
});
