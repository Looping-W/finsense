import assert from "node:assert/strict";
import test from "node:test";

import { resolveDashboardMonth } from "../src/dashboard-month.js";

const november = new Date("2026-11-30T15:59:00Z");
const december = new Date("2026-11-30T16:00:00Z");

test("a new interaction uses the Shanghai month after midnight", () => {
  assert.equal(resolveDashboardMonth(undefined, november).month, "2026-11");
  assert.equal(resolveDashboardMonth("2026-12", november).reason, "future");
  assert.deepEqual(resolveDashboardMonth("2026-12", december), {
    month: "2026-12", currentMonth: "2026-12", reason: null,
  });
  assert.equal(resolveDashboardMonth(undefined, december).month, "2026-12");
});

test("retains valid historical months and rejects malformed or repeated parameters", () => {
  assert.equal(resolveDashboardMonth("2026-11", december).month, "2026-11");
  for (const value of ["2026-1", "2026-13", "0999-12", null, ["2026-10", "2026-11"]]) {
    assert.deepEqual(resolveDashboardMonth(value, december), {
      month: "2026-12", currentMonth: "2026-12", reason: "invalid",
    });
  }
});
