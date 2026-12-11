// Making a photo smaller on the phone before it is sent, and holding the
// form's Save while that runs. Used by photo.js; loaded before it.
// Measurement slips are never shrunk: the tailor cuts from that handwriting.
window.Naap = window.Naap || {};
(function () {
  var LONG_EDGE = 2000;       // px on the long side after shrinking
  var QUALITY = 0.85;         // JPEG quality: fabric texture and print stay clear
  var SMALL = 500 * 1024;     // under this, a photo is sent as it is

  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

  function baseName(name) { return (name || "photo").replace(/\.[^.]+$/, ""); }

  // A smaller JPEG of the photo, upright, or the photo itself if anything
  // goes wrong or the result isn't smaller. Never loses the photo.
  function shrink(f) {
    if (!/^image\//.test(f.type || "image/") || f.size < SMALL || !window.createImageBitmap) {
      return Promise.resolve(f);
    }
    return createImageBitmap(f, { imageOrientation: "from-image" }).then(function (bmp) {
      var s = Math.min(1, LONG_EDGE / Math.max(bmp.width, bmp.height));
      var w = Math.round(bmp.width * s), h = Math.round(bmp.height * s);
      var c = document.createElement("canvas");
      c.width = w; c.height = h;
      var g = c.getContext("2d");
      g.fillStyle = "#fff";            // a PNG's clear areas would turn black in a JPEG
      g.fillRect(0, 0, w, h);
      g.drawImage(bmp, 0, 0, w, h);
      if (bmp.close) bmp.close();
      return new Promise(function (resolve) {
        c.toBlob(function (b) {
          resolve(b && b.size < f.size
            ? new File([b], baseName(f.name) + ".jpg", { type: "image/jpeg", lastModified: f.lastModified })
            : f);
        }, "image/jpeg", QUALITY);
      });
    }).catch(function () { return f; });
  }

  // While photos are being prepared, the form's Save waits: a photo still
  // being shrunk is not yet in the input, and would be left out.
  function hold(form, on) {
    if (!form) return;
    var n = (+form.dataset.photoBusy || 0) + (on ? 1 : -1);
    form.dataset.photoBusy = n > 0 ? n : "";
    form.querySelectorAll("button:not([type=button])").forEach(function (b) {
      if (n > 0 && !b.dataset.waitLabel) {
        b.dataset.waitLabel = b.textContent;
        b.disabled = true;
        b.textContent = "Preparing photos…";
      } else if (n <= 0 && b.dataset.waitLabel) {
        b.textContent = b.dataset.waitLabel;
        delete b.dataset.waitLabel;
        b.disabled = false;
      }
    });
  }

  Naap.shrink = shrink;
  Naap.holdSave = hold;
  Naap.plural = plural;
})();
