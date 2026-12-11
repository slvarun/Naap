// Where the unfinished new order is kept on this phone: typed fields in
// localStorage, photos in IndexedDB. Shared by draft-banner.js and draft.js;
// loaded before them. Nothing here is ever sent anywhere.
window.Naap = window.Naap || {};
(function () {
  var KEY = "naap:new-order";
  var SENT = "naap:new-order:sent";
  var DB_NAME = "naap-draft", STORE = "files";

  // ---- photo store ------------------------------------------------------
  function idb(mode, fn) {
    return new Promise(function (resolve, reject) {
      if (!window.indexedDB) return reject(new Error("no IndexedDB"));
      var open = indexedDB.open(DB_NAME, 1);
      open.onupgradeneeded = function () { open.result.createObjectStore(STORE); };
      open.onerror = function () { reject(open.error); };
      open.onsuccess = function () {
        var db = open.result;
        var tx = db.transaction(STORE, mode);
        var out = fn(tx.objectStore(STORE));
        tx.oncomplete = function () { db.close(); resolve(out && out.result); };
        tx.onerror = tx.onabort = function () { db.close(); reject(tx.error); };
      };
    });
  }
  var photos = {
    put: function (k, file) { return idb("readwrite", function (s) { s.put(file, k); }); },
    del: function (k) { return idb("readwrite", function (s) { s.delete(k); }); },
    get: function (k) { return idb("readonly", function (s) { return s.get(k); }); },
    clear: function () { return idb("readwrite", function (s) { s.clear(); }); },
  };

  function read() {
    try { return JSON.parse(localStorage.getItem(KEY)); } catch (e) { return null; }
  }
  function discard() {
    localStorage.removeItem(KEY);
    localStorage.removeItem(SENT);
    return photos.clear().catch(function () {});
  }
  function when(ms) {
    var d = new Date(ms), now = new Date();
    var t = d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
    if (d.toDateString() === now.toDateString()) return "today at " + t;
    return d.toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short" }) + " at " + t;
  }
  function whoFor(d) { return d.who ? "for " + d.who : "for a new customer"; }

  Naap.draft = { KEY: KEY, SENT: SENT, photos: photos, read: read, discard: discard,
                 when: when, whoFor: whoFor };
})();
