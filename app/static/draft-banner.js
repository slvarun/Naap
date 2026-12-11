// Every page but the new-order form: after a save, the draft goes; on the
// board, a draft not yet saved shows a "Continue it" banner. See draft.js.
(function () {
  var D = Naap.draft;  // draft-store.js
  if (document.querySelector("form[data-draft]")) return;  // draft.js looks after the form

  // The order page the server redirects to after saving: the order exists.
  if (/[?&]saved=1/.test(location.search)) {
    if (localStorage.getItem(D.SENT)) D.discard();
    history.replaceState(null, "", location.pathname);  // a refresh shouldn't repeat it
    return;
  }

  var d = D.read();
  var main = document.querySelector("main");
  if (!d || !main || location.pathname !== "/") return;
  var note = document.createElement("div");
  note.className = "draft-banner";
  var p = document.createElement("p");
  p.textContent = "You started a new order " + D.whoFor(d) + " " + D.when(d.saved) + " and didn't save it.";
  var a = document.createElement("a");
  a.className = "btn small";
  a.href = d.href || "/new";
  a.textContent = "Continue it";
  note.appendChild(p);
  note.appendChild(a);
  main.insertBefore(note, main.firstChild);
})();
