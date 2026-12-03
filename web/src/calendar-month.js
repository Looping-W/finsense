const shanghaiMonthFormatter = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit",
});

export function monthInShanghai(date = new Date()) {
  const parts = shanghaiMonthFormatter.formatToParts(date);
  return [parts.find(({ type }) => type === "year").value, parts.find(({ type }) => type === "month").value].join("-");
}

export function shiftMonth(month, delta) {
  const [year, ordinal] = month.split("-").map(Number);
  const index = year * 12 + ordinal - 1 + delta;
  const shiftedYear = Math.floor(index / 12);
  if (shiftedYear < 1000 || shiftedYear > 9999) return null;
  return `${shiftedYear}-${String(index % 12 + 1).padStart(2, "0")}`;
}
