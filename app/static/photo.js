// Camera or file, on one <input type=file>. See templates/_photo.html.
document.querySelectorAll("[data-photo]").forEach(function (box) {
  var input = box.querySelector("input[type=file]");
  var chosen = box.querySelector(".photo-chosen");
  var img = chosen.querySelector("img");
  var label = chosen.querySelector(".photo-name");
  var url = null;

  box.classList.add("js");  // hides the plain input; the buttons take over

  box.querySelectorAll(".photo-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      // capture = straight to the rear camera on a phone. Without it the
      // phone offers gallery and files. Desktops ignore it either way.
      if (btn.dataset.mode === "camera") input.setAttribute("capture", "environment");
      else input.removeAttribute("capture");
      input.click();
    });
  });

  function show() {
    if (url) { URL.revokeObjectURL(url); url = null; }
    var f = input.files && input.files[0];
    if (!f) { chosen.hidden = true; box.classList.remove("has-photo"); return; }
    url = URL.createObjectURL(f);
    img.src = url;
    label.textContent = f.name || "photo";
    chosen.hidden = false;
    box.classList.add("has-photo");
  }

  input.addEventListener("change", show);

  // In a "left with us" row, a photo needs a word saying what it is. The
  // server keeps an undescribed photo anyway, but asking costs a second.
  var row = box.closest(".received");
  var kind = row && row.querySelector("input[name=received_kinds]");
  if (kind) {
    var hint = kind.placeholder;
    input.addEventListener("change", function () {
      var has = !!(input.files && input.files[0]);
      kind.required = has;
      kind.placeholder = has ? "What is this? e.g. " + hint.toLowerCase() : hint;
    });
  }
  chosen.querySelector(".photo-clear").addEventListener("click", function () {
    input.value = "";
    // As if she had picked nothing, so anything listening (the draft) hears it.
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
});
