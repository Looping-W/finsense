import assert from "node:assert/strict";
import test from "node:test";

import { allocationBalance, inspectSave, monthInShanghai, shiftMonth } from "../src/budget-form.js";

const submitted = {
  version: "editing-version",
  total: "0.30",
  categories: [{ category_id: 1, amount: "0.1" }, { category_id: 3, amount: "0.20" }],
};

function readBack(version, amount, categories = []) {
  return { version, total: { amount, used: "99.00" }, categories };
}

test("uses Shanghai month even across UTC month boundaries", () => {
  assert.equal(monthInShanghai(new Date("2024-02-29T16:00:00Z")), "2024-03");
  assert.equal(monthInShanghai(new Date("2024-02-29T15:59:59Z")), "2024-02");
  assert.equal(shiftMonth("2024-01", -1), "2023-12");
  assert.equal(shiftMonth("9999-12", 1), null);
});

test("computes allocation with exact cents, including incomplete and overallocated drafts", () => {
  assert.equal(allocationBalance("0.30", [{ amount: "0.1" }, { amount: "0.20" }]), 0n);
  assert.equal(allocationBalance("0.30", [{ amount: "0.31" }]), -1n);
  assert.equal(allocationBalance("1500", [{ amount: "600" }, { amount: "" }]), 90000n);
  assert.equal(allocationBalance("1500", [{ amount: "600.001" }]), null);
  assert.equal(allocationBalance(null, []), null);
});

test("read-back checks the submitted settings before the version", () => {
  const result = readBack("committed-version", "0.3", [
    { category_id: 3, category_name: "改名后", amount: "0.2" },
    { category_id: 1, amount: "0.10" },
  ]);
  assert.equal(inspectSave(result, submitted), "applied");
});

test("different settings with the original version allow a manual retry", () => {
  assert.equal(inspectSave(readBack("editing-version", null), submitted), "retry");
});

test("different settings with a changed version require conflict recovery", () => {
  assert.equal(inspectSave(readBack("other-version", "1.00"), submitted), "conflict");
});
