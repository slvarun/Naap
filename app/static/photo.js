// Photos on one <input type=file multiple>: camera or gallery, several per
// field. See templates/_photo.html.
//
// The browser replaces an input's files on every pick. This keeps the list:
// each pick (one camera shot, or several from the gallery) is added to what
// was there, then written back into the input, so the form posts them all.
// Each thumbnail has its own remove button.
//
// Fields marked data-shrink make photos smaller here before they are sent
// (photo-shrink.js). Measurement slips are never marked.
(function () {
  var shrink = Naap.shrink, hold = Naap.holdSave, plural = Naap.plural;  // photo-shrink.js

  document.querySelectorAll("[data-photo]").forEach(function (box) {
    var input = box.querySelector("input[type=file]");
    var list = box.querySelector(".photo-list");
    var count = box.querySelector(".photo-count");
    var btns = box.querySelector(".photo-btns");
    var camLabel = box.querySelector("[data-label=camera]");
    var fileLabel = box.querySelector("[data-label=file]");
    var max = +box.dataset.max || 10;
    var form = input.form;
    var kept = [];        // [{file, url}] in the order they were added
    var ours = false;     // the change event we fire ourselves, after updating
    var left = 0;         // how many the last pick could not fit

    box.classList.add("js");  // hides the plain input; the buttons take over

    box.querySelectorAll(".photo-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        // capture = straight to the rear camera on a phone, one shot. Without
        // it the phone offers gallery and files, several at a time.
        // `multiple` must be OFF for the camera: Android Chrome ignores
        // capture on a multiple input and opens the file chooser instead.
        // One shot per tap is fine: each is added to the ones kept.
        if (btn.dataset.mode === "camera") {
          input.removeAttribute("multiple");
          input.setAttribute("capture", "environment");
        } else {
          input.setAttribute("multiple", "");
          input.removeAttribute("capture");
        }
        input.click();
      });
    });

    // In a "left with us" row, photos need a word saying what they are. The
    // server keeps undescribed photos anyway, but asking costs a second.
    var row = box.closest(".received");
    var kind = row && row.querySelector("input[name=received_kinds]");
    var hint = kind && kind.placeholder;

    function draw() {
      list.textContent = "";
      kept.forEach(function (k, i) {
        var li = document.createElement("li");
        var img = document.createElement("img");
        img.src = k.url;
        img.alt = "Photo " + (i + 1) + ": " + (k.file.name || "photo");
        var x = document.createElement("button");
        x.type = "button";
        x.className = "photo-clear";
        x.setAttribute("aria-label", "Remove photo " + (i + 1));
        x.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
        x.addEventListener("click", function () { remove(k); });
        li.appendChild(img);
        li.appendChild(x);
        list.appendChild(li);
      });
      var n = kept.length;
      list.hidden = !n;
      box.classList.toggle("has-photo", n > 0);
      var say = n ? plural(n, "photo", "photos") : "";
      if (n >= max) say += ", the most one field can hold";
      if (left) say += (say ? ". " : "") + plural(left, "photo was", "photos were") + " left out";
      count.textContent = say;
      count.hidden = !say;
      btns.hidden = n >= max;
      camLabel.textContent = n ? "Take another" : "Take photo";
      fileLabel.textContent = n ? "Add more" : "Choose photos";
      if (kind) {
        kind.required = n > 0;
        kind.placeholder = n ? "What is this? e.g. " + hint.toLowerCase() : hint;
      }
    }

    // Write the list back into the input, and tell the form (the draft
    // keeps a copy of every photo on the phone).
    function sync() {
      // The camera tap turned `multiple` off; the field holds several again.
      input.setAttribute("multiple", "");
      var dt = new DataTransfer();
      kept.forEach(function (k) { dt.items.add(k.file); });
      input.files = dt.files;
      draw();
      ours = true;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }

    function remove(k) {
      URL.revokeObjectURL(k.url);
      kept = kept.filter(function (x) { return x !== k; });
      left = 0;
      sync();
    }

    function add(files, prepare) {
      var room = max - kept.length;
      left = Math.max(0, files.length - room);
      files = files.slice(0, Math.max(0, room));
      // Nothing to add (cancelled, or no room): the browser has still
      // replaced the input's files, so put the kept ones back.
      if (!files.length) { sync(); return Promise.resolve(); }
      hold(form, true);
      count.hidden = false;
      count.textContent = "Preparing " + plural(files.length, "photo", "photos") + "…";
      return Promise.all(files.map(prepare ? shrink : function (f) { return Promise.resolve(f); }))
        .then(function (ready) {
          ready.forEach(function (f, i) {
            kept.push({ file: f, original: files[i], url: URL.createObjectURL(f) });
          });
        })
        .finally(function () { hold(form, false); sync(); });
    }

    input.addEventListener("change", function (ev) {
      if (ours) { ours = false; return; }  // our own news: let the form hear it
      // A new pick: the input now holds only it. Hold this event back; the
      // full list is announced once it is added.
      ev.stopImmediatePropagation();
      add(Array.prototype.slice.call(input.files || []), box.hasAttribute("data-shrink"));
    });

    // A note's photos are made smaller, unless "these are a measurement
    // slip" is ticked when it is saved: then the originals go, full size.
    // Changing the input inside submit is in time: the form is read after.
    var fullIf = box.dataset.fullIf;
    if (form && fullIf) {
      form.addEventListener("submit", function () {
        var tick = form.elements[fullIf];
        var full = !!(tick && tick.checked);
        var dt = new DataTransfer();
        kept.forEach(function (k) { dt.items.add(full ? k.original : k.file); });
        input.files = dt.files;
      });
    }

    // The draft (draft.js) puts back photos saved on the phone, already prepared.
    input.photoRestore = function (files) {
      kept.forEach(function (k) { URL.revokeObjectURL(k.url); });
      kept = [];
      return add(files, false);
    };
  });
})();
