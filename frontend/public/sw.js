const CACHE_NAME = "bg-assistant-v2";
const PRECACHE_URLS = ["/", "/manifest.json", "/icon.svg"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  // Never intercept SSE streams, internal callbacks, auth/quota endpoints, or rulebook uploads/PDFs
  if (
    url.pathname.includes("/api/v1/qa/") ||
    url.pathname.includes("/api/v1/internal/") ||
    url.pathname.includes("/api/v1/dev/rulebooks/") ||
    url.pathname.includes("/api/v1/auth/") ||
    url.pathname.includes("/api/v1/rulebooks/") ||
    url.pathname === "/api/v1/me"
  ) {
    return;
  }

  const shouldCache =
    request.cache !== "no-store" &&
    (url.origin === self.location.origin || url.pathname.startsWith("/api/v1/recipes"));

  // Network-first with cache fallback for pages, static bundles, and recipe JSONs
  event.respondWith(
    fetch(request)
      .then((response) => {
        if (response && response.ok && shouldCache) {
          const cloned = response.clone();
          event.waitUntil(
            caches.open(CACHE_NAME).then((cache) => cache.put(request, cloned)),
          );
        }
        return response;
      })
      .catch(async () => {
        const cached = await caches.match(request);
        if (cached) return cached;
        return new Response("Offline", { status: 503, statusText: "Offline" });
      }),
  );
});
