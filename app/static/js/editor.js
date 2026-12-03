/* Symbol / formula toolbar, live math preview and MathLive formula editor.
   Works on any field marked with data-math. Plain JS, no build step. */
(function () {
  "use strict";
  var SUB = "₀₁₂₃₄₅₆₇₈₉";

  // H2SO4 -> H₂SO₄ ; Ca(OH)2 -> Ca(OH)₂   (digits after a letter or a closing bracket)
  function chemFormat(s) {
    return s.replace(/([A-Za-z\)\]])(\d+)/g, function (_, a, d) {
      return a + d.replace(/\d/g, function (x) { return SUB.charAt(+x); });
    });
  }
  if (typeof module !== "undefined") { module.exports = { chemFormat: chemFormat }; }
  if (typeof document === "undefined") { return; }

  function chars(str) { return str.split(" "); }
  var SYMBOLS = {
    "গ্রিক অক্ষর": chars("α β γ δ ε θ λ μ π ρ σ τ φ ω Δ Σ Ω Φ Ψ Λ Π"),
    "গণিতের চিহ্ন": chars("± × ÷ ≠ ≈ ≡ ≤ ≥ < > ∞ √ ∛ ∑ ∏ ∫ ∂ ∇ ∝ ∴ ∵ ∈ ∉ ⊂ ⊃ ∪ ∩ ∅ ℝ ℕ ℤ ℚ ½ ⅓ ¼ ¾ ⅔"),
    "জ্যামিতি": chars("∠ ⊥ ∥ △ □ ⊙ ≅ ∼ ° ′ ″ ⌒ →"),
    "সূচক ও নিচের সংখ্যা": chars("⁰ ¹ ² ³ ⁴ ⁵ ⁶ ⁷ ⁸ ⁹ ⁺ ⁻ ⁿ ₀ ₁ ₂ ₃ ₄ ₅ ₆ ₇ ₈ ₉ ₊ ₋"),
    "তীর ও রসায়ন": chars("→ ← ↔ ⇌ ⇄ ↑ ↓ ⟶ Δ °C ℃ °F"),
    "একক ও পদার্থ": chars("Ω µ Å ħ ℓ ‰ ° ′ ″ ∝ ≈ ± ⊥")
  };
  function f(label, tex) { return [label, "$" + tex + "$"]; }
  var FORMULAS = {
    "গণিত সূত্র": [
      f("দ্বিঘাত সমীকরণের সূত্র", "x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}"),
      f("(a+b)²", "(a+b)^2 = a^2 + 2ab + b^2"), f("(a−b)²", "(a-b)^2 = a^2 - 2ab + b^2"),
      f("a²−b²", "a^2 - b^2 = (a+b)(a-b)"), f("ভগ্নাংশ", "\\frac{a}{b}"), f("বর্গমূল", "\\sqrt{x}"),
      f("ঘাত (x^n)", "x^{n}"), f("নিচের সংখ্যা (x_n)", "x_{n}"),
      f("sin θ", "\\sin\\theta"), f("cos θ", "\\cos\\theta"), f("tan θ", "\\tan\\theta"),
      f("sin²θ + cos²θ = 1", "\\sin^2\\theta + \\cos^2\\theta = 1"),
      f("log₁₀ x", "\\log_{10} x"), f("ln x", "\\ln x"),
      f("সীমা (lim)", "\\lim_{x \\to 0} \\frac{\\sin x}{x} = 1"),
      f("যোগজ (∫)", "\\int_{a}^{b} f(x)\\,dx"), f("অন্তরীকরণ", "\\frac{d}{dx}(x^n) = nx^{n-1}"),
      f("যোগফল (∑)", "\\sum_{i=1}^{n} i = \\frac{n(n+1)}{2}"),
      f("পিথাগোরাসের সূত্র", "a^2 + b^2 = c^2"), f("বৃত্তের ক্ষেত্রফল", "A = \\pi r^2"),
      f("বৃত্তের পরিধি", "C = 2\\pi r"), f("ত্রিভুজের ক্ষেত্রফল", "A = \\frac{1}{2} b h"),
      f("ম্যাট্রিক্স", "\\begin{pmatrix} a & b \\\\ c & d \\end{pmatrix}")
    ],
    "পদার্থবিজ্ঞান সূত্র": [
      f("v = u + at", "v = u + at"), f("s = ut + ½at²", "s = ut + \\frac{1}{2}at^2"),
      f("v² = u² + 2as", "v^2 = u^2 + 2as"), f("F = ma", "F = ma"), f("W = Fs", "W = Fs"),
      f("ক্ষমতা P = W/t", "P = \\frac{W}{t}"), f("গতিশক্তি", "E_k = \\frac{1}{2}mv^2"),
      f("স্থিতিশক্তি", "E_p = mgh"), f("ঘনত্ব ρ = m/V", "\\rho = \\frac{m}{V}"),
      f("চাপ p = F/A", "p = \\frac{F}{A}"), f("ওহমের সূত্র V = IR", "V = IR"), f("P = VI", "P = VI"),
      f("তাপ Q = mcΔT", "Q = mc\\Delta T"), f("v = fλ", "v = f\\lambda"), f("T = 1/f", "T = \\frac{1}{f}"),
      f("প্রতিসরাঙ্ক n", "n = \\frac{\\sin i}{\\sin r}"),
      f("মহাকর্ষ সূত্র", "F = G\\frac{m_1 m_2}{r^2}"), f("কুলম্বের সূত্র", "F = k\\frac{q_1 q_2}{r^2}"),
      f("E = mc²", "E = mc^2")
    ],
    "রসায়ন: যৌগ ও আয়ন": [
      f("পানি H₂O", "\\ce{H2O}"), f("কার্বন ডাই-অক্সাইড CO₂", "\\ce{CO2}"), f("সালফিউরিক অ্যাসিড", "\\ce{H2SO4}"),
      f("হাইড্রোক্লোরিক অ্যাসিড", "\\ce{HCl}"), f("নাইট্রিক অ্যাসিড", "\\ce{HNO3}"), f("সোডিয়াম ক্লোরাইড", "\\ce{NaCl}"),
      f("সোডিয়াম হাইড্রক্সাইড", "\\ce{NaOH}"), f("ক্যালসিয়াম হাইড্রক্সাইড", "\\ce{Ca(OH)2}"),
      f("ক্যালসিয়াম কার্বনেট", "\\ce{CaCO3}"), f("অ্যামোনিয়া", "\\ce{NH3}"), f("মিথেন", "\\ce{CH4}"),
      f("ইথানল", "\\ce{C2H5OH}"), f("গ্লুকোজ", "\\ce{C6H12O6}"), f("হাইড্রোজেন পারক্সাইড", "\\ce{H2O2}"),
      f("O₂", "\\ce{O2}"), f("N₂", "\\ce{N2}"), f("H₂", "\\ce{H2}"),
      f("Na⁺", "\\ce{Na+}"), f("Cl⁻", "\\ce{Cl-}"), f("Ca²⁺", "\\ce{Ca^2+}"),
      f("SO₄²⁻", "\\ce{SO4^2-}"), f("OH⁻", "\\ce{OH-}"), f("H⁺", "\\ce{H+}")
    ],
    "রসায়ন: বিক্রিয়া ও সূত্র": [
      f("2H₂ + O₂ → 2H₂O", "\\ce{2H2 + O2 -> 2H2O}"), f("N₂ + 3H₂ ⇌ 2NH₃", "\\ce{N2 + 3H2 <=> 2NH3}"),
      f("HCl + NaOH → NaCl + H₂O", "\\ce{HCl + NaOH -> NaCl + H2O}"),
      f("CaCO₃ →(Δ) CaO + CO₂", "\\ce{CaCO3 ->[\\Delta] CaO + CO2}"),
      f("মোল n = m/M", "n = \\frac{m}{M}"), f("PV = nRT", "PV = nRT"),
      f("ঘনমাত্রা C = n/V", "C = \\frac{n}{V}"), f("pH", "pH = -\\log[\\ce{H+}]")
    ]
  };

  var lastField = null, hint = null, buttons = null;
  var MATH_OPTS = { delimiters: [{ left: "$$", right: "$$", display: true }, { left: "$", right: "$", display: false }], throwOnError: false };

  function renderMath(el) {
    if (typeof renderMathInElement === "function") {
      try { renderMathInElement(el, MATH_OPTS); } catch (e) { /* show raw text */ }
    }
  }
  window.QMath = {
    render: renderMath, chemFormat: chemFormat,
    attach: function (root) { root.querySelectorAll("textarea[data-math]").forEach(mountPreview); }   // for cards added later
  };

  function say(msg) { if (hint) { hint.textContent = msg; } }

  function insertText(text) {
    var fld = lastField;
    if (!fld) { say("⚠ আগে যে ঘরে লিখবেন সেখানে একবার ক্লিক করুন, তারপর বোতাম চাপুন।"); return; }
    var s = fld.selectionStart == null ? fld.value.length : fld.selectionStart;
    var e = fld.selectionEnd == null ? s : fld.selectionEnd;
    fld.value = fld.value.slice(0, s) + text + fld.value.slice(e);
    var pos = s + text.length;
    fld.focus();
    try { fld.setSelectionRange(pos, pos); } catch (_) { /* ignore */ }
    fld.dispatchEvent(new Event("input", { bubbles: true }));
    say("✓ যোগ হয়েছে");
  }

  function fillButtons(cat) {
    buttons.innerHTML = "";
    var list = SYMBOLS[cat] ? SYMBOLS[cat].map(function (c) { return [c, c]; }) : FORMULAS[cat];
    list.forEach(function (it) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "symbtn"; b.textContent = it[0]; b.title = it[1];
      b.addEventListener("mousedown", function (ev) { ev.preventDefault(); });
      b.addEventListener("click", function () { insertText(it[1]); });
      buttons.appendChild(b);
    });
  }

  function mountPreview(field) {
    var box = document.createElement("div");
    box.className = "math-preview";
    field.insertAdjacentElement("afterend", box);
    var timer = null;
    function update() {
      var t = field.value;
      if (t.indexOf("$") === -1) { box.style.display = "none"; return; }
      box.style.display = "block"; box.textContent = t; renderMath(box);
    }
    field.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(update, 250); });
    update();
  }

  function initToolbar() {
    var bar = document.getElementById("sym-toolbar");
    if (!bar) { return; }
    hint = document.getElementById("sym-hint");
    buttons = document.getElementById("sym-buttons");
    var sel = document.getElementById("sym-cat");
    Object.keys(SYMBOLS).concat(Object.keys(FORMULAS)).forEach(function (k) {
      var o = document.createElement("option"); o.value = o.textContent = k; sel.appendChild(o);
    });
    sel.addEventListener("change", function () { fillButtons(sel.value); });
    fillButtons(sel.value);

    document.getElementById("sym-chem").addEventListener("click", function () {
      var fld = lastField;
      if (!fld || fld.selectionStart === fld.selectionEnd) { say("⚠ আগে সূত্রটি সিলেক্ট করুন (যেমন H2SO4), তারপর এই বোতাম চাপুন।"); return; }
      var s = fld.selectionStart, e = fld.selectionEnd;
      var out = chemFormat(fld.value.slice(s, e));
      fld.value = fld.value.slice(0, s) + out + fld.value.slice(e);
      fld.focus(); fld.setSelectionRange(s, s + out.length);
      fld.dispatchEvent(new Event("input", { bubbles: true }));
      say("✓ ফরম্যাট হয়েছে");
    });

    // MathLive visual editor (needs the MathLive script; shows a message if it did not load)
    var overlay = document.getElementById("mf-overlay"), mf = document.getElementById("mf-field");
    document.getElementById("sym-math-editor").addEventListener("click", function () {
      if (!window.customElements || !customElements.get("math-field")) {
        say("⚠ সূত্র সম্পাদক লোড হয়নি (ইন্টারনেট দরকার)। তৈরি সূত্রের তালিকা ব্যবহার করুন।"); return;
      }
      if (!lastField) { say("⚠ আগে যে ঘরে সূত্র বসাবেন সেখানে ক্লিক করুন।"); return; }
      mf.value = ""; overlay.style.display = "flex";
      setTimeout(function () { mf.focus(); }, 50);
    });
    document.getElementById("mf-cancel").addEventListener("click", function () { overlay.style.display = "none"; });
    document.getElementById("mf-insert").addEventListener("click", function () {
      var latex = (mf.value || "").trim();
      overlay.style.display = "none";
      if (latex) { insertText("$" + latex + "$"); }
    });
  }

  document.addEventListener("focusin", function (ev) {
    var t = ev.target;
    if (t && t.matches && t.matches("[data-math]")) { lastField = t; }
  });

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-math]").forEach(function (fld) {
      if (fld.tagName === "TEXTAREA") { mountPreview(fld); }
    });
    document.querySelectorAll(".math-render").forEach(renderMath);
    initToolbar();
  });
})();
