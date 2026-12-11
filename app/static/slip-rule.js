// The new-order form: a photo of the measurement slip is needed when the
// customer was measured, and optional when the measurements come from a
// garment they brought or are already on file. Says which, and stops Save
// with a message when the photo is needed and missing. intake.py checks too.
(function () {
  var form = document.querySelector("form[data-slip-rule]");
  if (!form) return;
  var source = form.elements.measurement_source;
  var input = form.querySelector("input[type=file][name=slip]");
  var need = form.querySelector("[data-slip-need]");
  var missing = form.querySelector("[data-slip-missing]");
  var NEEDED = "Write it on paper as usual, then photograph the whole slip, flat and in frame. " +
               "A slip on two pages: one photo of each.";
  var OPTIONAL = {
    sample_garment: "Photo optional: the garment they brought is the measurement. " +
                    "Add it under What they left with us.",
    on_file: "Photo optional: the measurements on their file are used.",
  };

  function needed() { return !(source.value in OPTIONAL); }
  function has() { return !!(input.files && input.files.length); }

  function show() {
    need.textContent = needed() ? NEEDED : OPTIONAL[source.value];
    if (!needed() || has()) missing.hidden = true;
  }

  source.addEventListener("change", show);
  input.addEventListener("change", show);  // photo.js announces each pick
  // On the form itself, so it runs before forms.js locks the Save button.
  form.addEventListener("submit", function (e) {
    if (!needed() || has()) return;
    e.preventDefault();
    missing.hidden = false;
    var calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
    missing.scrollIntoView({ block: "center", behavior: calm ? "auto" : "smooth" });
  });
  show();
})();
