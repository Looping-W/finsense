import { monthInShanghai } from "./calendar-month.js";

const monthPattern = /^[1-9][0-9]{3}-(0[1-9]|1[0-2])$/;

export function resolveDashboardMonth(value, date) {
  const currentMonth = monthInShanghai(date);
  if (value === undefined) return { month: currentMonth, currentMonth, reason: null };
  if (typeof value !== "string" || !monthPattern.test(value)) {
    return { month: currentMonth, currentMonth, reason: "invalid" };
  }
  if (value > currentMonth) return { month: currentMonth, currentMonth, reason: "future" };
  return { month: value, currentMonth, reason: null };
}
