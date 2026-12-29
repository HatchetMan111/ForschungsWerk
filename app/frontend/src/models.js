import { api } from "./api";

let cache = null;
let cacheTime = 0;
let pending = null;
const TTL = 10 * 60 * 1000;

export async function loadModels(force = false) {
  if (!force && cache && Date.now() - cacheTime < TTL) return cache;
  if (!force && pending) return pending;
  pending = api("/api/openrouter/models" + (force ? "?refresh=true" : ""))
    .then((data) => {
      cache = data.models || [];
      cacheTime = Date.now();
      return cache;
    })
    .finally(() => {
      pending = null;
    });
  return pending;
}

export function invalidateModels() {
  cache = null;
  cacheTime = 0;
}

export function findModel(models, id) {
  return (models || []).find((m) => m.id === id);
}

export function modelNiceName(id) {
  if (!id) return "Kein Modell";
  const parts = id.split("/");
  if (parts.length < 2) return id;
  const name = parts.slice(1).join("/");
  return name
    .replace(/[-_]/g, " ")
    .replace(/\b(\w)/g, (m) => m.toUpperCase())
    .replace("Gpt", "GPT")
    .replace("Glm", "GLM");
}
