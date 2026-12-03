/* Logs the person out after a short time with no activity, with a warning first.
   Real use (mouse, keys, touch, scrolling, typing) keeps the session alive. */
(function () {
  "use strict";
  var body = document.body, timeout = parseInt(body.dataset.idle || "0", 10);
  var token = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  function now() { return typeof window.__now === "number" ? window.__now : Date.now(); }
  if (!timeout) { return; }
  var warn = Math.min(15, Math.max(5, Math.floor(timeout / 4)));
  var last = now(), lastPing = now(), banner = null;
  var guard = { go: function (url) { window.location.href = url; } };   // replaceable, so it can be tested

  function ping() {
    lastPing = now();
    fetch("/auth/ping", { method: "POST", credentials: "same-origin",
      headers: { "X-CSRF-Token": token, "Content-Type": "application/json" }, body: "{}" })
      .then(function (r) { if (r.status === 401) { guard.go("/auth/login"); } })
      .catch(function () { /* offline: the server will decide */ });
  }
  function hide() { if (banner) { banner.style.display = "none"; } }
  function show(seconds) {
    if (!banner) {
      banner = document.createElement("div"); banner.className = "idle-banner";
      banner.innerHTML = '<span>⏳ কোনো কাজ না করায় আর <b id="idle-left"></b> সেকেন্ডে নিজে নিজে logout হবে।</span>' +
        '<button type="button" class="green small" id="idle-stay">চালু থাকুন</button>';
      document.body.appendChild(banner);
      banner.querySelector("#idle-stay").addEventListener("click", activity);
    }
    banner.querySelector("#idle-left").textContent = seconds; banner.style.display = "flex";
  }
  function activity() {
    var t = now(); last = t; hide();
    if (t - lastPing > Math.max(3000, timeout * 1000 / 3)) { ping(); }
  }
  function tick() {
    var idle = (now() - last) / 1000;
    if (idle >= timeout) { guard.go("/auth/idle-logout"); }
    else if (idle >= timeout - warn) { show(Math.ceil(timeout - idle)); }
    else { hide(); }
  }
  var busy = false;
  function throttled() { if (busy) { return; } busy = true; setTimeout(function () { busy = false; }, 400); activity(); }
  ["mousemove", "mousedown", "keydown", "touchstart", "scroll", "wheel", "input", "click"].forEach(function (ev) {
    window.addEventListener(ev, throttled, { passive: true, capture: true });
  });
  setInterval(tick, 1000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) { tick(); } });
  guard.tick = tick; guard.activity = activity;
  window.IdleGuard = guard;
})();
