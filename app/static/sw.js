// The service worker, served at /sw.js so it covers the whole app.
//
// It does one thing: when the phone has no connection, a page opened from
// the home-screen icon shows a plain "no connection" page instead of the
// browser's error. It caches nothing else: orders, photos and forms always
// come from the server, so nobody ever sees an old order as if it were now.
// Having it is also what lets Chrome offer to install the app.
var CACHE = "naap-offline-1";
var OFFLINE = "/offline";

self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) {
    return c.addAll([OFFLINE, "/static/icons/icon.svg"]);
  }));
  self.skipWaiting();
});

self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k !== CACHE; })
                           .map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener("fetch", function (e) {
  // only opening a page; never a form being sent, a photo or anything else
  if (e.request.mode !== "navigate" || e.request.method !== "GET") return;
  e.respondWith(fetch(e.request).catch(function () { return caches.match(OFFLINE); }));
});
