// The phone's menu, and the find button.
//
// Menu: the button in the top bar slides the sidebar in (side.css). Without
// this script the button is a link to #side and :target does the same.
// Closed by the ✕, by tapping the page beside it, or by Escape.
//
// Find: the board and the cutting screen show a magnifier; the box opens
// under it, ready to type. Open from the start when it is showing results.
// Without this script the box is simply always there.
(function () {
  var root = document.documentElement;
  var menu = document.querySelector(".menu");
  var side = document.getElementById("side");

  function openMenu() {
    root.classList.add("nav-open");
    if (menu) menu.setAttribute("aria-expanded", "true");
    var first = side && side.querySelector("a[aria-current=page], li a");
    if (first) first.focus({ preventScroll: true });
  }
  function closeMenu(back) {
    if (!root.classList.contains("nav-open")) return;
    root.classList.remove("nav-open");
    if (menu) {
      menu.setAttribute("aria-expanded", "false");
      if (back) menu.focus({ preventScroll: true });
    }
  }

  if (menu && side) {
    menu.addEventListener("click", function (e) { e.preventDefault(); openMenu(); });
    document.querySelectorAll(".side-close, .scrim").forEach(function (a) {
      a.addEventListener("click", function (e) { e.preventDefault(); closeMenu(true); });
    });
  }

  // ---- find
  var toggle = document.querySelector(".find-toggle");
  var box = toggle && document.getElementById(toggle.getAttribute("aria-controls"));
  function setFind(open) {
    box.classList.toggle("open", open);
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    toggle.setAttribute("aria-label", open ? "Close find" : "Find an order");
    if (open) {
      var input = box.querySelector("input[type=search]");
      if (input) { input.focus(); input.select(); }
    }
  }
  if (toggle && box) {
    toggle.hidden = false;
    toggle.addEventListener("click", function () {
      var open = !box.classList.contains("open");
      // Closing while it shows results goes back to the list it came from.
      if (!open && box.dataset.searching) { location.href = box.getAttribute("action"); return; }
      setFind(open);
    });
  }

  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    if (root.classList.contains("nav-open")) { closeMenu(true); return; }
    if (box && box.classList.contains("open") && !box.dataset.searching &&
        box.contains(document.activeElement)) {
      setFind(false);
      toggle.focus();
    }
  });
})();
