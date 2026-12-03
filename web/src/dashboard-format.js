export function money(amount) {
  if (amount === null) return "—";
  const sign = amount.startsWith("-") ? "−" : "";
  const [whole, fraction] = amount.replace(/^-/, "").split(".");
  return `${sign}¥${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}.${fraction}`;
}

export function monthLabel(month) {
  const [year, ordinal] = month.split("-");
  return `${year} 年 ${Number(ordinal)} 月`;
}
