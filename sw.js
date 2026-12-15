/* Service worker: makes the archive installable and usable offline.
 *
 * Same-origin files (page, script, data) are fetched from the network first
 * so a weekly data update shows up immediately, and fall back to the cached
 * copy when offline or when the network is too slow to be useful. Web fonts
 * are served from cache. Everything else (album covers, analytics, provider
 * links) is left to the browser. */

const VERSION = 'v7';
const SHELL_CACHE = `arr-shell-${VERSION}`;
const FONT_CACHE = 'arr-fonts-v1';
const SLOW_NETWORK_MS = 3500;
const PRECACHE = [
  './',
  './index.html',
  './app.js',
  './explore.html',
  './explore.js',
  './playlist.js',
  './search.js',
  './player.css',
  './listen.html',
  './manifest.webmanifest',
  './dist/discography.json',
  './art/notes.svg',
  './art/staff.svg',
  './icons/icon-192.png',
  './icons/icon-512.png',
];
const FONT_HOSTS = new Set(['fonts.googleapis.com', 'fonts.gstatic.com']);

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then((cache) => cache.addAll(PRECACHE.map((url) => new Request(url, { cache: 'reload' }))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((key) => key !== SHELL_CACHE && key !== FONT_CACHE).map((key) => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

async function networkFirst(request) {
  const cache = await caches.open(SHELL_CACHE);
  const cached = await cache.match(request, { ignoreSearch: true })
    || (request.mode === 'navigate' ? await cache.match('./index.html') : undefined);

  // GitHub Pages serves everything with "max-age=600", so a plain fetch
  // would be answered from the browser's own cache for ten minutes after a
  // change. "no-cache" makes the browser check with the server every time;
  // an unchanged file costs only a small "not modified" reply.
  const network = fetch(request.url, { cache: 'no-cache', credentials: 'same-origin' }).then((response) => {
    if (response.ok) cache.put(request, response.clone());
    return response;
  });

  if (!cached) return network;
  // Offline, or a connection too slow to wait for: show what we have, and
  // tell the page if the network copy turns out to be newer once it lands.
  let servedCached = false;
  const slow = new Promise((resolve) => setTimeout(() => {
    servedCached = true;
    resolve(cached);
  }, SLOW_NETWORK_MS));
  network.then((response) => {
    if (servedCached && response.ok && response.headers.get('etag') !== cached.headers.get('etag')) {
      announceUpdate(request.url);
    }
  }).catch(() => {});
  return Promise.race([network.catch(() => cached), slow]);
}

async function announceUpdate(url) {
  const clients = await self.clients.matchAll({ type: 'window' });
  clients.forEach((client) => client.postMessage({ type: 'arr-updated', url }));
}

async function cacheFirst(request) {
  const cache = await caches.open(FONT_CACHE);
  const cached = await cache.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok) cache.put(request, response.clone());
  return response;
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin === self.location.origin) {
    event.respondWith(networkFirst(request));
  } else if (FONT_HOSTS.has(url.hostname)) {
    event.respondWith(cacheFirst(request));
  }
});
