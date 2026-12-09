// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Beta 0.2 service worker: makes the app work offline.
// - The app files for this version are cached at install and served cache-first.
// - The device rules file (node.manifest.json) is network-first, falling back to the cache.
// - Only same-origin GET requests are handled. Nothing is sent anywhere; plans stay in localStorage.
// Bump VERSION whenever any file in SHELL changes, so installed copies update.
// Beta 0.5: the files are fetched with cache: "reload" at install, so a new version never caches
// stale copies from the browser's HTTP cache (that is how a 0.3 page could survive a reload). The
// page shows a calm "new version, reload" notice when this worker takes over (see app.js).
// Beta 0.5.1: the page asks the worker for its VERSION (a message with a reply port) and shows the
// "new version" notice only when that version is newer than the page's own (app.js SHELL_VERSION).
const VERSION = "s2r-shell-0.5.1-1";
const SHELL = [
  "./",
  "index.html",
  "app.js",
  "core.mjs",
  "vault.mjs",
  "share.mjs",
  "keepsake.mjs",
  "i18n.mjs",
  "i18n/en.json",
  "i18n/es.json",
  "style.css",
  "manifest.webmanifest",
  "manifest.es.webmanifest",
  "icons/icon-192.png",
  "icons/icon-512.png",
  "icons/icon-maskable-512.png",
  "node.manifest.json",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL.map((u) => new Request(u, { cache: "reload" })))).then(() => self.skipWaiting()));
});

self.addEventListener("message", (event) => {
  if (event.data === "s2r-version" && event.ports && event.ports[0]) event.ports[0].postMessage(VERSION);
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("s2r-shell-") && k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

async function networkFirst(request) {
  const cache = await caches.open(VERSION);
  try {
    const response = await fetch(request);
    if (response.ok) await cache.put(request, response.clone());
    return response;
  } catch {
    const hit = await cache.match(request, { ignoreSearch: true });
    if (hit) return hit;
    throw new Error("offline and not cached");
  }
}

async function cacheFirst(request) {
  const hit = await caches.match(request, { ignoreSearch: true });
  if (hit) return hit;
  if (request.mode === "navigate") {
    const shell = await caches.match("index.html");
    if (shell) return shell;
  }
  return fetch(request);
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  event.respondWith(url.pathname.endsWith("/node.manifest.json") ? networkFirst(request) : cacheFirst(request));
});
