#!/usr/bin/env node
// Erzeugt sw.js mit versionierter Precache-Liste aller Build-Dateien.
// ForschungsWerk ist online-only: die App-Shell wird gecacht, /api/* nie.
import { readdirSync, statSync, writeFileSync, existsSync } from "node:fs";
import path from "node:path";

const dist = path.resolve("dist");
if (!existsSync(dist)) {
  console.error("dist/ fehlt – zuerst vite build ausführen.");
  process.exit(1);
}

function walk(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const p = path.join(dir, name);
    if (statSync(p).isDirectory()) out.push(...walk(p));
    else out.push(p);
  }
  return out;
}

const files = walk(dist)
  .map((f) => "/" + path.relative(dist, f).split(path.sep).join("/"))
  .filter((f) => f !== "/sw.js")
  .sort();

const version = "fw-" + Date.now();
const sw = `/* ForschungsWerk Service Worker – automatisch erzeugt */
const VERSION = ${JSON.stringify(version)};
const PRECACHE = ${JSON.stringify(files)};

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(VERSION)
      .then((cache) => cache.addAll(PRECACHE))
      .then(() => self.skipWaiting())
      .catch(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (url.pathname.startsWith("/api/") || url.pathname === "/health") {
    event.respondWith(
      fetch(request).catch(() => new Response(
        JSON.stringify({ detail: "Offline – ForschungsWerk benötigt den Server." }),
        { status: 503, headers: { "Content-Type": "application/json" } }
      ))
    );
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith((async () => {
      try {
        const response = await fetch(request);
        if (response && response.ok) {
          const cache = await caches.open(VERSION);
          await cache.put("/index.html", response.clone());
        }
        return response;
      } catch (err) {
        const cache = await caches.open(VERSION);
        const cached = (await cache.match("/index.html")) || (await cache.match("/"));
        return cached || new Response(
          "<!doctype html><html lang='de'><meta charset='utf-8'><title>Offline – ForschungsWerk</title><body style='font-family:system-ui;padding:2rem;background:#f4f1ea;color:#18202a'><h1>ForschungsWerk ist offline</h1><p>Die App-Shell ist geladen, aber Recherche und Daten brauchen den Server im Heimnetz.</p></body></html>",
          { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } }
        );
      }
    })());
    return;
  }

  event.respondWith((async () => {
    const cache = await caches.open(VERSION);
    const cached = await cache.match(request, { ignoreSearch: true });
    if (cached) return cached;
    try {
      const response = await fetch(request);
      if (response && response.ok) await cache.put(request, response.clone());
      return response;
    } catch (err) {
      return new Response("", { status: 503 });
    }
  })());
});
`;

writeFileSync(path.join(dist, "sw.js"), sw, "utf8");
console.log(`sw.js geschrieben (${files.length} Dateien, Version ${version})`);
