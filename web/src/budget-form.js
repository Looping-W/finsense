export { monthInShanghai, shiftMonth } from "./calendar-month.js";

export function amountCents(amount) {
  if (typeof amount !== "string" || amount.trim() !== amount || !/^[0-9]{1,10}(?:\.[0-9]{1,2})?$/.test(amount)) return null;
  const [whole, fraction = ""] = amount.split(".");
  const cents = BigInt(whole + fraction.padEnd(2, "0"));
  return cents > 0n ? cents : null;
}

export function decimalFromCents(cents) {
  const digits = cents.toString().padStart(3, "0");
  return `${digits.slice(0, -2)}.${digits.slice(-2)}`;
}

export function allocationBalance(total, categories) {
  let available = amountCents(total);
  if (available === null) return null;
  for (const row of categories) {
    if (row.amount === "") continue;
    const cents = amountCents(row.amount);
    if (cents === null) return null;
    available -= cents;
  }
  return available;
}

export function budgetConfiguration(result) {
  return {
    total: result.total.amount,
    categories: result.categories.map(({ category_id, amount }) => ({ category_id, amount })),
  };
}

function normalizedConfiguration({ total, categories }) {
  function normalizeAmount(amount) {
    const cents = amountCents(amount);
    return cents === null ? amount : cents.toString();
  }
  const normalized = categories.map(({ category_id, amount }) => [category_id, normalizeAmount(amount)]);
  normalized.sort(([first], [second]) => first - second);
  return JSON.stringify([normalizeAmount(total), normalized]);
}

export function sameConfiguration(left, right) {
  return normalizedConfiguration(left) === normalizedConfiguration(right);
}

export function inspectSave(result, submitted) {
  if (sameConfiguration(budgetConfiguration(result), submitted)) return "applied";
  return result.version === submitted.version ? "retry" : "conflict";
}
