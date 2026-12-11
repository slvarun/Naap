// The unfinished new order, kept on this phone until it is saved.
//
// Typed fields go to localStorage; photos go to IndexedDB (localStorage holds
// only text, and a phone photo is megabytes), every photo of each field. Both stay on this device: the
// draft is never sent anywhere until she presses Save order.
//
// Lifecycle:
//   on /new        restore the draft, then save every change to it
//   on submit      mark it as sent, but keep it: the upload may still fail
//   on the order   page the server redirects to after saving (?saved=1),
//                  the order exists: delete the draft. Any other way out of
//                  a failed save (error page, back, the board) keeps it.
//   on the board   a draft shows a "continue it" banner.
//
// draft-store.js keeps it; draft-banner.js does the board and the ?saved=1
// clean-up; this file is the form.
(function () {
  var D = Naap.draft, KEY = D.KEY, SENT = D.SENT, photos = D.photos,
      read = D.read, discard = D.discard, when = D.when, whoFor = D.whoFor;
  var form = document.querySelector("form[data-draft]");
  if (!form) return;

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
        var k = keyOf(e), list = Array.prototype.slice.call(e.files || []);
        hasPhoto[k] = list.length > 0;
        (list.length ? photos.put(k, list) : photos.del(k)).catch(function () {});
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
    // Where each field's photos were stored: its own key, or for a draft
    // made before rows had a field each (received_photos#1), the old one.
    function storedAt(e) {
      var k = keyOf(e);
      if (d.photos && d.photos[k]) return k;
      var m = /^received_photos_(\d+)#0$/.exec(k);
      var old = m && "received_photos#" + m[1];
      return old && d.photos && d.photos[old] ? old : null;
    }
    var files = fields.filter(function (e) { return e.type === "file" && storedAt(e); });
    return Promise.all(files.map(function (e) {
      var k = keyOf(e);
      return photos.get(storedAt(e)).then(function (v) {
        // a list since several photos per field; a single file before that
        var list = (Array.isArray(v) ? v : v ? [v] : []).map(function (f) {
          return f instanceof File ? f : new File([f], "photo.jpg", { type: f.type || "image/jpeg" });
        });
        if (!list.length) return;
        hasPhoto[k] = true;
        if (k !== storedAt(e)) photos.put(k, list).catch(function () {});
        if (e.photoRestore) return e.photoRestore(list);  // photo.js shows them
        var dt = new DataTransfer();
        list.forEach(function (f) { dt.items.add(f); });
        e.files = dt.files;
        e.dispatchEvent(new Event("change", { bubbles: true }));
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
