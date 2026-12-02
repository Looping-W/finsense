import { http } from "./http";

export async function getTransactions(params) {
  const { data } = await http.get("/transactions", { params });
  return data;
}

export async function createTransaction(transaction) {
  const { data } = await http.post("/transactions", transaction);
  return data;
}

export async function updateTransaction(id, changes) {
  const { data } = await http.patch(`/transactions/${id}`, changes);
  return data;
}

export async function deleteTransaction(id) {
  await http.delete(`/transactions/${id}`);
}
