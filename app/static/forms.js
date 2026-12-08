// Every form in the app saves once per tap. On a slow phone connection a
// second tap on Save used to send the order again (the server now refuses
// to make it twice, see intake.py; this stops the second request at all).
// The submit event only fires once the browser's own checks have passed,
// so a form that still needs a field is never left locked.
(function () {
  function buttons(form) {
    var inside = form.querySelectorAll("button:not([type=button])");
    var outside = form.id ? document.querySelectorAll('button[form="' + form.id + '"]') : [];
    return Array.prototype.concat.call([], Array.prototype.slice.call(inside), Array.prototype.slice.call(outside));
  }

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (e.defaultPrevented) return;
    if (form.dataset.sending) { e.preventDefault(); return; }
    form.dataset.sending = "1";
    var pressed = e.submitter;
    // After this tick, so the browser has already read the form.
    setTimeout(function () {
      buttons(form).forEach(function (b) {
        b.dataset.label = b.textContent;
        b.disabled = true;
        if (b === pressed || buttons(form).length === 1) b.textContent = "Saving…";
      });
    }, 0);
  });

  // Back to a page the browser kept: make it usable again.
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    document.querySelectorAll("form[data-sending]").forEach(function (form) {
      delete form.dataset.sending;
      buttons(form).forEach(function (b) {
        b.disabled = false;
        if (b.dataset.label) b.textContent = b.dataset.label;
      });
    });
  });
})();
