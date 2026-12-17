// Installing the app on the home screen.
//
// Chrome and Edge offer it (beforeinstallprompt) over https once the
// manifest, icons and service worker check out; this keeps that offer and
// shows every [data-install-app] control (the sidebar's "Add to home
// screen", the welcome page's button). Tapping one asks the browser to
// install. Without the offer (Safari, an iPhone, plain http on the home
// Wi-Fi) they stay hidden and a link to /welcome still explains the menu way.
//
// The service worker (/sw.js) is what makes Chrome offer it, and shows a
// plain page when the phone has no connection. It keeps nothing else.
(function () {
  var N = window.Naap = window.Naap || {};
  var offer = null;

  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").catch(function () {});
  }

  function each(fn) { document.querySelectorAll("[data-install-app]").forEach(fn); }
  function tell(name) { document.dispatchEvent(new CustomEvent(name)); }

  N.installed = function () {
    return window.navigator.standalone === true ||
      window.matchMedia("(display-mode: standalone)").matches;
  };
  N.canInstall = function () { return !!offer; };
  N.install = function () {
    if (!offer) return Promise.resolve(false);
    var o = offer; offer = null;
    o.prompt();
    return o.userChoice.then(function (c) {
      // an offer can be used once; if declined, Chrome makes a new one later
      each(function (el) { el.hidden = true; });
      if (c.outcome === "accepted") { tell("naap:installed"); return true; }
      tell("naap:declined");
      return false;
    });
  };

  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    offer = e;
    each(function (el) { el.hidden = false; });
    tell("naap:installable");
  });
  window.addEventListener("appinstalled", function () {
    offer = null;
    each(function (el) { el.hidden = true; });
    tell("naap:installed");
  });

  document.addEventListener("click", function (e) {
    var el = e.target.closest && e.target.closest("[data-install-app]");
    if (!el || !offer) return;  // no offer: a link goes on to /welcome's instructions
    e.preventDefault();
    N.install();
  });
})();
