/* Live numbers on the admin dashboard. Polls in the background without keeping the session alive. */
(function () {
  "use strict";
  var root = document.getElementById("live");
  if (!root) { return; }
  var BN = "০১২৩৪৫৬৭৮৯";
  function bn(v) { return String(v).replace(/[0-9]/g, function (d) { return BN.charAt(+d); }); }
  function setText(k, v) { var el = root.querySelector('[data-k="' + k + '"]'); if (el) { el.textContent = v; } }
  function ring(k, pct, color) {
    var el = root.querySelector('[data-ring="' + k + '"]'); if (!el) { return; }
    el.style.setProperty("--p", pct == null ? 0 : pct); el.style.setProperty("--c", color(pct));
    el.querySelector("b").textContent = pct == null ? "—" : bn(Math.round(pct)) + "%";
  }
  function level(p) { return p == null ? "#94a3b8" : p < 60 ? "#10b981" : p < 85 ? "#f59e0b" : "#e11d48"; }
  function render(d) {
    var s = d.server || {};
    ring("cpu", s.available ? s.cpu : null, level); ring("ram", s.available ? s.ram : null, level);
    setText("cores", s.available ? bn(s.cores) + " কোর" : "psutil ইনস্টল নেই");
    setText("ramtxt", s.available ? bn(s.ram_used_mb) + " / " + bn(s.ram_total_mb) + " MB" : "—");
    setText("active_now", bn(d.active_now.length)); setText("active_recent", bn(d.active_recent));
    setText("time", d.time);
    Object.keys(d.counts).forEach(function (k) { setText("c_" + k, bn(d.counts[k])); });
    d.databases.forEach(function (db) {
      var box = root.querySelector('[data-db="' + db.key + '"]'); if (!box) { return; }
      var bar = box.querySelector(".bar"), pct = db.percent;
      bar.className = "bar " + (pct == null ? "" : pct >= 85 ? "bad" : pct >= 60 ? "warn" : "");
      bar.firstElementChild.style.width = (pct == null ? 0 : pct) + "%";
      box.querySelector('[data-f="pct"]').textContent = pct == null ? "—" : bn(pct) + "% ব্যবহৃত";
      box.querySelector('[data-f="free"]').textContent = db.free_mb == null ? "—" : "বাকি " + bn(db.free_mb) + " MB";
      box.querySelector('[data-f="used"]').textContent = db.used_mb == null ? "—" : bn(db.used_mb) + " / " + bn(db.limit_mb) + " MB";
      box.querySelector('[data-f="lat"]').textContent = db.latency_ms == null ? "—" : bn(db.latency_ms) + " ms";
      box.querySelector('[data-f="conn"]').textContent = db.connections == null ? "—" : bn(db.connections);
      box.querySelector(".dot").className = "dot" + (db.status === "up" ? "" : " down");
    });
    var list = root.querySelector("#people"); list.textContent = "";
    if (!d.active_now.length) { list.textContent = "এই মুহূর্তে কেউ সক্রিয় নন।"; }
    d.active_now.forEach(function (u) {
      var row = document.createElement("div"); row.className = "person";
      var av = document.createElement("span"); av.className = "av"; av.textContent = (u.name || "?").charAt(0).toUpperCase();
      var box = document.createElement("div"); var nm = document.createElement("b"); nm.textContent = u.name + " (" + u.code + ")";
      var sm = document.createElement("small"); sm.textContent = u.role + " · " + bn(u.ago) + " সেকেন্ড আগে · " + u.path;
      box.appendChild(nm); box.appendChild(sm); row.appendChild(av); row.appendChild(box); list.appendChild(row);
    });
    var top = Math.max.apply(null, d.week.map(function (x) { return Math.max(x.actions, x.logins); }).concat([1]));
    var cols = root.querySelectorAll(".chart .col");
    d.week.forEach(function (x, i) {
      if (!cols[i]) { return; }
      cols[i].querySelector(".a").style.height = Math.round(x.actions / top * 100) + "%";
      cols[i].querySelector(".l").style.height = Math.round(x.logins / top * 100) + "%";
      cols[i].title = "কাজ: " + x.actions + ", লগইন: " + x.logins;
    });
  }
  function poll() {
    fetch("/admin/stats.json", { credentials: "same-origin", headers: { "X-Background": "1" } })
      .then(function (r) { if (r.status === 401) { window.location.href = "/auth/login"; return null; } return r.json(); })
      .then(function (d) { if (d) { render(d); } }).catch(function () { /* try again later */ });
  }
  setInterval(poll, 10000);
  window.LiveDash = { render: render, poll: poll };
})();
