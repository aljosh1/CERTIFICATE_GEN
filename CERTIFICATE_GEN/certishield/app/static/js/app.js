/* CertiShield — small progressive enhancements. Pages work without JS. */
(function () {
  "use strict";

  // Dismissible flash messages.
  document.querySelectorAll(".flash-close").forEach(function (button) {
    button.addEventListener("click", function () {
      var flash = button.closest(".flash");
      if (flash) flash.remove();
    });
  });

  // Auto-hide success/info flash messages after a few seconds.
  document.querySelectorAll(".flash-success, .flash-info").forEach(function (flash) {
    window.setTimeout(function () {
      flash.style.transition = "opacity .4s ease, transform .4s ease";
      flash.style.opacity = "0";
      flash.style.transform = "translateY(-6px)";
      window.setTimeout(function () { flash.remove(); }, 420);
    }, 7000);
  });

  // Client-side helpers for JSON API consumers (not required by the HTML UI).
  window.CertiShield = {
    csrfToken: function () {
      var meta = document.querySelector('meta[name="csrf-token"]');
      if (meta && meta.getAttribute("content")) return meta.getAttribute("content");
      var match = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
      return match ? decodeURIComponent(match[1]) : "";
    },
    api: function (path, options) {
      options = options || {};
      var headers = Object.assign({ "X-CSRFToken": window.CertiShield.csrfToken(), "X-Requested-With": "XMLHttpRequest" }, options.headers || {});
      if (options.json !== undefined) {
        headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(options.json);
      }
      return fetch(path, Object.assign({ credentials: "same-origin" }, options, { headers: headers })).then(function (response) {
        return response.json().catch(function () { return { ok: false, error: "Unexpected response" }; });
      });
    },
  };
})();
