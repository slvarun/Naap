// The unfinished new order, kept on this phone until it is saved.
//
// Typed fields go to localStorage; photos go to IndexedDB (localStorage holds
// only text, and a phone photo is megabytes). Both stay on this device: the
// draft is never sent anywhere until she presses Save order.
//
// Lifecycle:
//   on /new        restore the draft, then save every change to it
//   on submit      mark it as sent, but keep it: the upload may still fail
//   on the order   page the server redirects to after saving (?saved=1),
//                  the order exists: delete the draft. Any other way out of
//                  a failed save (error page, back, the board) keeps it.
//   on the board   a draft shows a "continue it" banner.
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

  var form = document.querySelector("form[data-draft]");

  // ---- every page but the form -------------------------------------------
  if (!form) {
    if (/[?&]saved=1/.test(location.search)) {
      if (localStorage.getItem(SENT)) discard();
      history.replaceState(null, "", location.pathname);  // a refresh shouldn't repeat it
      return;
    }
    var d = read();
    var main = document.querySelector("main");
    if (!d || !main || location.pathname !== "/") return;
    var note = document.createElement("div");
    note.className = "draft-banner";
    var p = document.createElement("p");
    p.textContent = "You started a new order " + whoFor(d) + " " + when(d.saved) + " and didn't save it.";
    var a = document.createElement("a");
    a.className = "btn small";
    a.href = d.href || "/new";
    a.textContent = "Continue it";
    note.appendChild(p);
    note.appendChild(a);
    main.insertBefore(note, main.firstChild);
    return;
  }

  // ---- the new-order form ------------------------------------------------
  var here = location.pathname + location.search;
  var noteBox = form.querySelector("[data-draft-note]");
  var fields = Array.prototype.filter.call(form.elements, function (e) {
    return e.name && e.type !== "submit" && e.type !== "button";
  });
  // The same name can repeat (three received rows): address each by position.
  function keyOf(e) {
    var same = fields.filter(function (f) { return f.name === e.name; });
    return e.name + "#" + same.indexOf(e);
  }
  var initial = {};
  fields.forEach(function (e) { if (e.type !== "file") initial[keyOf(e)] = e.value; });

  var saving = false, timer = null, hasPhoto = {};

  function save() {
    if (!saving) return;
    var values = {}, changed = false;
    fields.forEach(function (e) {
      if (e.type === "file") return;
      values[keyOf(e)] = e.value;
      if (e.value !== initial[keyOf(e)]) changed = true;
    });
    var anyPhoto = Object.keys(hasPhoto).some(function (k) { return hasPhoto[k]; });
    if (!changed && !anyPhoto) { localStorage.removeItem(KEY); return; }
    var name = form.querySelector("[name=name]");
    localStorage.setItem(KEY, JSON.stringify({
      saved: Date.now(), href: here, values: values, photos: hasPhoto,
      who: name && name.value.trim() || "",
    }));
  }
  function soon() { clearTimeout(timer); timer = setTimeout(save, 300); }

  function message(text, buttons) {
    noteBox.textContent = "";
    var p = document.createElement("p");
    p.textContent = text;
    noteBox.appendChild(p);
    var row = document.createElement("div");
    row.className = "draft-acts";
    buttons.forEach(function (b) { row.appendChild(b); });
    noteBox.appendChild(row);
    noteBox.hidden = false;
  }
  function button(label, cls, fn) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = cls;
    b.textContent = label;
    b.addEventListener("click", fn);
    return b;
  }
  function startOver() {
    saving = false;  // or leaving the page (pagehide) would save it straight back
    clearTimeout(timer);
    discard().then(function () { location.replace(here); });
  }

  function listen() {
    saving = true;
    form.addEventListener("input", soon);
    form.addEventListener("change", function (ev) {
      var e = ev.target;
      if (e.type === "file") {
        var k = keyOf(e), f = e.files && e.files[0];
        hasPhoto[k] = !!f;
        (f ? photos.put(k, f) : photos.del(k)).catch(function () {});
      }
      soon();
    });
    window.addEventListener("pagehide", save);
  }

  function restore(d) {
    // Set every value first, then announce them, so a listener that reads two
    // fields (the customer card reads id and label) sees both.
    fields.forEach(function (e) {
      var k = keyOf(e);
      if (e.type !== "file" && k in d.values) e.value = d.values[k];
    });
    fields.forEach(function (e) {
      if (e.type !== "file") e.dispatchEvent(new Event("change", { bubbles: true }));
    });
    var files = fields.filter(function (e) { return e.type === "file" && d.photos && d.photos[keyOf(e)]; });
    return Promise.all(files.map(function (e) {
      var k = keyOf(e);
      return photos.get(k).then(function (f) {
        if (!f) return;
        var dt = new DataTransfer();
        dt.items.add(f instanceof File ? f : new File([f], "photo.jpg", { type: f.type || "image/jpeg" }));
        e.files = dt.files;
        hasPhoto[k] = true;
        e.dispatchEvent(new Event("change", { bubbles: true }));  // photo.js shows it
      }).catch(function () {});
    })).then(function () { return files.length; });
  }

  function start() {
    localStorage.removeItem(SENT);  // back here after a failed save: keep going
    var d = read();
    if (!d) { listen(); return; }

    if (d.href && d.href !== here) {
      // A draft for a different customer page. Don't overwrite it unasked.
      message("You have an unsaved order " + whoFor(d) + " from " + when(d.saved) + ".", [
        button("Continue that one", "small", function () { location.href = d.href; }),
        button("Discard it", "small quiet", function () {
          discard().then(function () { noteBox.hidden = true; listen(); });
        }),
      ]);
      return;
    }

    restore(d).then(function () {
      listen();
      message("Picked up where you left off, " + when(d.saved) + ".", [
        button("Start over", "small quiet", startOver),
      ]);
    });
  }

  form.addEventListener("submit", function () {
    save();
    localStorage.setItem(SENT, "1");
  });

  // After photo.js and suggest.js have set up, so restored fields redraw.
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
