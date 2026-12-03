import { http } from "./http";

export async function getBudgets(month, headers) {
  const { data } = await http.get("/budgets", { params: { month }, headers });
  return data;
}

export async function saveBudgets(month, budgets, headers) {
  const { data } = await http.put("/budgets", budgets, { params: { month }, headers });
  return data;
}
