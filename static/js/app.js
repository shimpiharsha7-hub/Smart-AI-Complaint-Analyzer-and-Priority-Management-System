(function () {
  "use strict";
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }

  document.addEventListener("DOMContentLoaded", function () {
    // mobile sidebar
    var app = $(".app");
    $$("[data-toggle-nav]").forEach(function (b) {
      b.addEventListener("click", function () { app && app.classList.toggle("nav-open"); });
    });
    if (app) app.addEventListener("click", function (e) {
      if (app.classList.contains("nav-open") && !e.target.closest(".sidebar") && !e.target.closest("[data-toggle-nav]")) app.classList.remove("nav-open");
    });

    // dropdowns
    $$("[data-dropdown]").forEach(function (dd) {
      var btn = dd.querySelector("[data-dropdown-btn]");
      btn.addEventListener("click", function (e) {
        e.stopPropagation();
        $$("[data-dropdown].open").forEach(function (o) { if (o !== dd) o.classList.remove("open"); });
        dd.classList.toggle("open");
        btn.setAttribute("aria-expanded", dd.classList.contains("open"));
      });
    });
    document.addEventListener("click", function (e) {
      $$("[data-dropdown].open").forEach(function (o) { if (!o.contains(e.target)) o.classList.remove("open"); });
    });

    // password visibility
    $$("input[type=password]").forEach(function (inp) {
      var wrap = document.createElement("div");
      wrap.className = "pw-wrap";
      inp.parentNode.insertBefore(wrap, inp);
      wrap.appendChild(inp);
      var b = document.createElement("button");
      b.type = "button"; b.className = "pw-toggle"; b.setAttribute("aria-label", "Show password");
      b.innerHTML = '<svg class="icon icon-sm"><use href="#i-eye"></use></svg>';
      b.addEventListener("click", function () {
        var show = inp.type === "password";
        inp.type = show ? "text" : "password";
        b.setAttribute("aria-label", show ? "Hide password" : "Show password");
        b.innerHTML = '<svg class="icon icon-sm"><use href="#i-' + (show ? "eye-off" : "eye") + '"></use></svg>';
      });
      wrap.appendChild(b);
    });

    // file input label + drag state
    $$(".file-drop").forEach(function (zone) {
      var input = zone.querySelector("input[type=file]"), name = zone.querySelector(".fname");
      if (!input) return;
      input.addEventListener("change", function () {
        name.textContent = input.files.length ? input.files[0].name + " (" + Math.round(input.files[0].size / 1024) + " KB)" : "";
      });
      ["dragenter", "dragover"].forEach(function (ev) { zone.addEventListener(ev, function () { zone.classList.add("drag"); }); });
      ["dragleave", "drop"].forEach(function (ev) { zone.addEventListener(ev, function () { zone.classList.remove("drag"); }); });
    });

    // confirmation dialog for forms with data-confirm
    var modal = $("#confirm-modal"), pending = null;
    function openConfirm(form) {
      pending = form;
      $("#confirm-title", modal).textContent = form.getAttribute("data-confirm-title") || "Please confirm";
      $("#confirm-text", modal).textContent = form.getAttribute("data-confirm");
      var ok = $("#confirm-ok", modal);
      ok.textContent = form.getAttribute("data-confirm-button") || "Confirm";
      ok.className = "btn " + (form.getAttribute("data-confirm-style") || "btn-primary");
      modal.classList.add("open");
      ok.focus();
    }
    if (modal) {
      $$("form[data-confirm]").forEach(function (f) {
        f.addEventListener("submit", function (e) {
          if (f.dataset.confirmed) return;
          e.preventDefault();
          openConfirm(f);
        });
      });
      $("#confirm-cancel", modal).addEventListener("click", function () { modal.classList.remove("open"); pending = null; });
      modal.addEventListener("click", function (e) { if (e.target === modal) { modal.classList.remove("open"); pending = null; } });
      document.addEventListener("keydown", function (e) { if (e.key === "Escape") modal.classList.remove("open"); });
      $("#confirm-ok", modal).addEventListener("click", function () {
        if (!pending) return;
        pending.dataset.confirmed = "1";
        modal.classList.remove("open");
        var btn = pending.querySelector("[type=submit]");
        if (btn) btn.classList.add("loading");
        pending.submit();
      });
    }

    // loading state on normal form submit (not for GET filters / downloads)
    $$("form[method=post]:not([data-confirm])").forEach(function (f) {
      f.addEventListener("submit", function () {
        var btn = f.querySelector("button[type=submit]");
        if (btn && f.checkValidity()) setTimeout(function () { btn.classList.add("loading"); }, 0);
      });
    });

    // dismiss alerts
    $$(".alert .close").forEach(function (b) { b.addEventListener("click", function () { b.closest(".alert").remove(); }); });

    // live character counter
    $$("textarea[maxlength]").forEach(function (t) {
      var c = document.createElement("div"); c.className = "help right";
      t.parentNode.appendChild(c);
      function upd() { c.textContent = t.value.length + " / " + t.getAttribute("maxlength"); }
      t.addEventListener("input", upd); upd();
    });
  });
})();
