// The photos behind a board row, opened over the board. See board.html.
// Fetched only when tapped: signed links last an hour, and the board should
// never pull phone-sized photos for every order just to show the list.
(function () {
  var dlg = document.querySelector("[data-viewer]");
  if (!dlg || !dlg.showModal) return;
  var title = dlg.querySelector(".v-title");
  var img = dlg.querySelector(".v-stage img");
  var msg = dlg.querySelector(".v-msg");
  var cap = dlg.querySelector(".v-cap");
  var nav = dlg.querySelector(".v-nav");
  var count = dlg.querySelector(".v-count");
  var prev = dlg.querySelector(".v-prev");
  var next = dlg.querySelector(".v-next");
  var photos = [], at = 0;

  function say(text) { img.hidden = true; msg.textContent = text; msg.hidden = false; }

  function show(i) {
    at = (i + photos.length) % photos.length;
    var p = photos[at];
    cap.textContent = p.label;
    count.textContent = (at + 1) + " of " + photos.length;
    nav.hidden = photos.length < 2;
    if (!p.url) { say("This photo couldn't be opened. Storage may be unreachable; try again in a minute."); return; }
    msg.hidden = true;
    img.hidden = false;
    img.removeAttribute("src");
    img.alt = p.label;
    dlg.classList.add("loading");
    img.onload = function () { dlg.classList.remove("loading"); };
    img.onerror = function () { dlg.classList.remove("loading"); say("This photo didn't load. Check the connection and try again."); };
    img.src = p.url;
  }

  document.querySelectorAll("[data-photos]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      photos = []; title.textContent = ""; cap.textContent = ""; nav.hidden = true;
      dlg.classList.add("loading");
      say("Loading photos…");
      dlg.showModal();
      fetch(btn.dataset.photos, { credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (j) {
          title.textContent = j.order_no;
          photos = j.photos || [];
          if (!photos.length) { dlg.classList.remove("loading"); say("No photos on this order."); return; }
          show(0);
        })
        .catch(function () {
          dlg.classList.remove("loading");
          say("Couldn't load the photos. Check the connection and try again.");
        });
    });
  });

  prev.addEventListener("click", function () { show(at - 1); });
  next.addEventListener("click", function () { show(at + 1); });
  dlg.querySelector(".v-close").addEventListener("click", function () { dlg.close(); });
  dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });  // the backdrop
  dlg.addEventListener("keydown", function (e) {
    if (photos.length < 2) return;
    if (e.key === "ArrowLeft") show(at - 1);
    if (e.key === "ArrowRight") show(at + 1);
  });
  dlg.addEventListener("close", function () { img.removeAttribute("src"); });
})();
