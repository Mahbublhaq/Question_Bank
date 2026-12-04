/* Question Paper Set page: drag & drop from the question bank onto the A4 page,
   reorder, edit, and the AI assistant. Plain JS; every change goes to the server first. */
(function () {
  "use strict";
  var root = document.getElementById("builder");
  if (!root) { return; }
  var pid = root.dataset.pid;
  var csrf = (document.querySelector('meta[name="csrf"]') || {}).content || "";
  var sheet = document.getElementById("sheet");
  var editing = null, lastAi = "";

  function $(id) { return document.getElementById(id); }
  function toast(msg) {
    var t = $("pb-toast"); t.textContent = msg; t.style.display = "block";
    clearTimeout(toast.t); toast.t = setTimeout(function () { t.style.display = "none"; }, 3500);
  }
  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(body || {}) })
      .then(function (r) { if (r.status === 401) { window.location.href = "/auth/login"; } return r.json(); });
  }
  function api(path, body) { return post("/paper/" + pid + path, body); }
  function refresh() {
    return fetch("/paper/" + pid + "/sheet", { credentials: "same-origin" }).then(function (r) { return r.text(); })
      .then(function (html) { sheet.innerHTML = html; if (window.QMath) { QMath.render(sheet); } });
  }
  function act(path, body) {
    return api(path, body).then(function (res) {
      if (!res.ok) { toast(res.error || "হয়নি"); return res; }
      return refresh().then(function () { return res; });
    }).catch(function () { toast("সংযোগে সমস্যা হয়েছে।"); return { ok: false }; });
  }
  function setUsed(qid, used) {
    var b = root.querySelector('[data-add="' + qid + '"]');
    if (b) { b.disabled = used; b.textContent = used ? "✓ আছে" : "＋ যোগ"; }
  }
  function orderFromDom() {
    return Array.prototype.map.call(sheet.querySelectorAll(".pitem"), function (el) { return +el.dataset.id; });
  }
  function saveOrder() { return act("/reorder", { order: orderFromDom() }); }
  function itemData(el) { return JSON.parse(el.dataset.json); }

  // ---- editor window (edit a copy, or write a new question by hand)
  function openEditor(data) {
    editing = data;
    data = data || { qtype: "short", content: "", stimulus: "", answer: "", marks: 1, options: { A: "", B: "", C: "", D: "" } };
    $("ed-title").textContent = editing ? "প্রশ্ন সম্পাদনা" : "নতুন প্রশ্ন লিখুন";
    $("ed-qtype").value = data.qtype; $("ed-stimulus").value = data.stimulus; $("ed-content").value = data.content;
    $("ed-answer").value = data.answer; $("ed-marks").value = data.marks;
    "ABCD".split("").forEach(function (k) { $("ed-opt" + k).value = data.options[k] || ""; });
    $("ed-overlay").style.display = "block";
    $("ed-content").dispatchEvent(new Event("input", { bubbles: true }));
  }
  function saveEditor() {
    var body = { qtype: $("ed-qtype").value, stimulus: $("ed-stimulus").value, content: $("ed-content").value,
      answer: $("ed-answer").value, marks: $("ed-marks").value, options: {} };
    "ABCD".split("").forEach(function (k) { body.options[k] = $("ed-opt" + k).value; });
    var path = editing ? "/item/" + editing.id + "/update" : "/add-custom";
    return act(path, body).then(function (res) { if (res && res.ok) { $("ed-overlay").style.display = "none"; } });
  }

  // ---- clicks
  root.addEventListener("click", function (ev) {
    var t = ev.target.closest("button, a");
    if (!t) { return; }
    if (t.dataset.additem) { act("/add-item", { item_id: +t.dataset.additem }); }
    else if (t.dataset.lp) {
      $("lp-bank").style.display = t.dataset.lp === "bank" ? "" : "none"; var lp = $("lp-papers"); if (lp) { lp.style.display = t.dataset.lp === "papers" ? "" : "none"; }
    }
    else if (t.dataset.add) { act("/add", { question_id: +t.dataset.add }).then(function (r) { if (r && r.ok) { setUsed(t.dataset.add, true); } }); }
    else if (t.id === "add-selected") { act("/add-selected").then(function (r) { if (r && r.ok) { toast(r.added + "টি নির্বাচিত প্রশ্ন যোগ হয়েছে।"); } }); }
    else if (t.id === "new-custom") { openEditor(null); }
    else if (t.id === "ed-save") { saveEditor(); }
    else if (t.id === "ed-cancel") { $("ed-overlay").style.display = "none"; }
    else if (t.id === "pb-print") { window.print(); }
    else if (t.id === "hdr-save") {
      act("/header", { school_name: $("h-school").value, title: $("h-title").value, full_marks: $("h-marks").value,
        duration: $("h-duration").value, instructions: $("h-inst").value }).then(function (r) { if (r && r.ok) { toast("সংরক্ষিত হয়েছে।"); } });
    }
    else if (t.dataset.tab) { root.className = "show-" + t.dataset.tab; }
    else if (t.dataset.chip) { $("ai-in").value = t.dataset.chip; $("ai-in").focus(); }
    else if (t.id === "ai-send") { askAi(); }
    else if (t.id === "ai-add") {
      if (!lastAi) { return; }
      act("/add-custom", { qtype: $("ai-type").value, content: lastAi, marks: $("ai-marks").value });
    }
    else if (t.dataset.act) {
      var el = t.closest(".pitem"), d = itemData(el);
      if (t.dataset.act === "edit") { openEditor(d); }
      else if (t.dataset.act === "del") { if (confirm("এই প্রশ্ন পেজ থেকে সরাবেন? (প্রশ্নভান্ডারে থাকবে)")) { act("/item/" + d.id + "/delete").then(function (r) { if (r && r.ok && d.qid) { setUsed(d.qid, false); } }); } }
      else if (t.dataset.act === "up" && el.previousElementSibling && el.previousElementSibling.classList.contains("pitem")) { el.parentNode.insertBefore(el, el.previousElementSibling); saveOrder(); }
      else if (t.dataset.act === "down" && el.nextElementSibling && el.nextElementSibling.classList.contains("pitem")) { el.parentNode.insertBefore(el.nextElementSibling, el); saveOrder(); }
      else if (t.dataset.act === "ai") {
        $("ai-in").value = "নিচের প্রশ্নের বানান ও ভাষা ঠিক করে দাও:\n\n" + d.content; root.className = "show-ai"; $("ai-in").focus();
      }
    }
  });

  // ---- drag and drop (desktop). On phones use the buttons.
  root.addEventListener("dragstart", function (ev) {
    var bq = ev.target.closest && ev.target.closest(".bq"), it = ev.target.closest && ev.target.closest(".pitem");
    if (bq && bq.dataset.iid) { ev.dataTransfer.setData("text/plain", "p:" + bq.dataset.iid); }
    else if (bq) { ev.dataTransfer.setData("text/plain", "q:" + bq.dataset.qid); }
    else if (it) { ev.dataTransfer.setData("text/plain", "i:" + it.dataset.id); it.classList.add("dragging"); }
  });
  root.addEventListener("dragend", function () {
    sheet.classList.remove("drop-hover");
    Array.prototype.forEach.call(sheet.querySelectorAll(".dragging"), function (e) { e.classList.remove("dragging"); });
  });
  sheet.addEventListener("dragover", function (ev) { ev.preventDefault(); sheet.classList.add("drop-hover"); });
  sheet.addEventListener("dragleave", function (ev) { if (ev.target === sheet) { sheet.classList.remove("drop-hover"); } });
  sheet.addEventListener("drop", function (ev) {
    ev.preventDefault(); sheet.classList.remove("drop-hover");
    var data = ev.dataTransfer.getData("text/plain") || "";
    if (data.indexOf("q:") === 0) {
      var qid = data.slice(2);
      act("/add", { question_id: +qid }).then(function (r) { if (r && r.ok) { setUsed(qid, true); } });
    } else if (data.indexOf("p:") === 0) {
      act("/add-item", { item_id: +data.slice(2) });
    } else if (data.indexOf("i:") === 0) {
      var dragged = sheet.querySelector('.pitem[data-id="' + data.slice(2) + '"]');
      var over = ev.target.closest && ev.target.closest(".pitem");
      if (!dragged || !over || over === dragged) { return; }
      var box = over.getBoundingClientRect(), after = ev.clientY > box.top + box.height / 2;
      over.parentNode.insertBefore(dragged, after ? over.nextSibling : over);
      saveOrder();
    }
  });

  // ---- question bank search
  function filterBank() {
    var q = ($("bank-q").value || "").toLowerCase(), type = $("bank-type").value;
    Array.prototype.forEach.call(root.querySelectorAll(".bq"), function (b) {
      b.style.display = (!q || b.dataset.text.indexOf(q) !== -1) && (!type || b.dataset.type === type) ? "" : "none";
    });
  }
  if ($("bank-q")) { $("bank-q").addEventListener("input", filterBank); $("bank-type").addEventListener("change", filterBank); }

  // ---- AI assistant
  function askAi() {
    var prompt = $("ai-in").value.trim(), out = $("ai-out");
    if (!prompt) { toast("আগে কী জানতে চান লিখুন।"); return; }
    out.textContent = "ভাবছি… (১০-৩০ সেকেন্ড লাগতে পারে)"; $("ai-send").disabled = true;
    post("/ai/ask", { prompt: prompt }).then(function (res) {
      $("ai-send").disabled = false;
      if (!res.ok) { out.textContent = res.error || "AI সাড়া দেয়নি।"; $("ai-actions").style.display = "none"; return; }
      lastAi = res.text; out.textContent = res.text; $("ai-actions").style.display = "block";
      if (window.QMath) { QMath.render(out); }
    }).catch(function () { $("ai-send").disabled = false; out.textContent = "সংযোগে সমস্যা হয়েছে।"; });
  }

  window.PB = { act: act, api: api, refresh: refresh, orderFromDom: orderFromDom };
})();
