import { http } from "./http";

export async function getCategories(config) {
  const { data } = await http.get("/categories", config);
  return data;
}

export async function createCategory(category) {
  const { data } = await http.post("/categories", category);
  return data;
}

export async function updateCategory(id, changes) {
  const { data } = await http.patch(`/categories/${id}`, changes);
  return data;
}

export async function deleteCategory(id) {
  await http.delete(`/categories/${id}`);
}
