import { http } from "./http";

export async function getMonthStats(month, headers, signal) {
  const { data } = await http.get("/stats/month", { params: { month }, headers, signal });
  return data;
}
