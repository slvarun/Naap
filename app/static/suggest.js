// Customer suggestions on the new-order form. See templates/new.html.
//
// As she types the phone number (or the name), customers already on file
// that match are listed under it. Tapping one attaches the order to that
// customer instead of creating a second record for them. A number is not
// unique (a mother and daughter often share one), so a full number can list
// several people, and she can still go on typing a new name.
(function () {
  var box = document.querySelector("[data-suggest]");
  if (!box) return;
  var form = box.closest("form");
  var idInput = box.querySelector("[name=customer_id]");
  var labelInput = box.querySelector("[name=customer_label]");
  var chosen = box.querySelector("[data-chosen]");
  var typed = box.querySelector("[data-typed]");
  var list = box.querySelector("[data-list]");
  var phone = form.querySelector("[name=phone]");
  var name = form.querySelector("[name=name]");
  var timer = null, pending = null, lastQuery = "";

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function spaced(p) {  // 9848022338 -> 98480 22338, easier to check by eye
    return p && p.length === 10 ? p.slice(0, 5) + " " + p.slice(5) : p;
  }

  function monthYear(iso) {
    var d = new Date(iso + "T00:00:00");
    return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  }

  function details(c) {
    var bits = [spaced(c.phone)];
    bits.push(c.orders === 1 ? "1 order before" : c.orders ? c.orders + " orders before" : "no orders yet");
    return bits.join(", ");
  }

  function hideList() { list.hidden = true; list.textContent = ""; }

  function render(customers) {
    list.textContent = "";
    if (!customers.length) { hideList(); return; }
    list.appendChild(el("p", "suggest-head",
      customers.length === 1 ? "Already a customer? Tap to use their details."
                             : "Already a customer? Tap the right person."));
    customers.forEach(function (c) {
      var b = el("button", "suggest-item");
      b.type = "button";
      b.appendChild(el("span", "s-name", c.name));
      b.appendChild(el("span", "s-meta", details(c)));
      if (c.slip_on) b.appendChild(el("span", "s-slip", "Measurement slip on file from " + monthYear(c.slip_on)));
      b.addEventListener("click", function () { choose(c); });
      list.appendChild(b);
    });
    list.hidden = false;
  }

  function search() {
    var q = "phone=" + encodeURIComponent(phone.value) + "&name=" + encodeURIComponent(name.value);
    if (q === lastQuery) return;
    lastQuery = q;
    var digits = phone.value.replace(/\D/g, "");
    if (digits.length < 3 && name.value.trim().length < 2) { hideList(); return; }
    if (pending) pending.abort();
    pending = new AbortController();
    fetch("/customers/suggest?" + q, { signal: pending.signal, credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : { customers: [] }; })
      .then(function (j) { if (!idInput.value) render(j.customers || []); })
      .catch(function () { /* offline or aborted: just no suggestions */ });
  }

  function later() { clearTimeout(timer); timer = setTimeout(search, 250); }

  // Show the picked customer as a card and hide the typing fields. The name
  // and phone inputs keep their values, so the form still posts them.
  function showChosen(c) {
    chosen.textContent = "";
    var text = el("div", "chosen-text");
    text.appendChild(el("b", null, c.name));
    text.appendChild(el("span", "s-meta", details(c)));
    if (c.slip_on) text.appendChild(el("span", "s-slip", "Measurement slip on file from " + monthYear(c.slip_on)));
    chosen.appendChild(text);
    var undo = el("button", "small quiet", "Not them");
    undo.type = "button";
    undo.addEventListener("click", unchoose);
    chosen.appendChild(undo);
    chosen.hidden = false;
    typed.hidden = true;
    hideList();
  }

  function choose(c) {
    idInput.value = c.id;
    labelInput.value = JSON.stringify(c);
    name.value = c.name;
    phone.value = c.phone;
    showChosen(c);
    // Tell the draft: these fields changed without anyone typing in them.
    [idInput, labelInput, name, phone].forEach(function (i) {
      i.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }

  function unchoose() {
    idInput.value = "";
    labelInput.value = "";
    chosen.hidden = true;
    typed.hidden = false;
    lastQuery = "";
    [idInput, labelInput].forEach(function (i) {
      i.dispatchEvent(new Event("change", { bubbles: true }));
    });
    phone.focus();
    search();
  }

  // A restored draft sets customer_id: redraw the card. The draft may have
  // been restored before this script ran, or may fire change on it after.
  function redraw() {
    if (!idInput.value) return;
    try { showChosen(JSON.parse(labelInput.value)); } catch (e) { /* label lost: leave fields */ }
  }
  idInput.addEventListener("change", redraw);
  redraw();

  phone.addEventListener("input", later);
  name.addEventListener("input", later);
})();
