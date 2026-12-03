"""Turns the LaTeX / \\ce{} formulas inside $...$ into readable Unicode text.
Used for the Word draft until real Word equations are added. It is a readable
approximation, not a full LaTeX engine."""
import re

GREEK = {n: c for n, c in zip(
    "alpha beta gamma delta epsilon varepsilon zeta eta theta lambda mu nu xi pi rho sigma tau phi varphi chi psi omega "
    "Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega".split(),
    "α β γ δ ε ε ζ η θ λ μ ν ξ π ρ σ τ φ φ χ ψ ω Γ Δ Θ Λ Ξ Π Σ Φ Ψ Ω".split())}
SYMBOLS = {
    "times": "×", "cdot": "·", "pm": "±", "mp": "∓", "div": "÷", "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥",
    "neq": "≠", "ne": "≠", "approx": "≈", "equiv": "≡", "sim": "∼", "cong": "≅", "infty": "∞",
    "rightarrow": "→", "to": "→", "leftarrow": "←", "leftrightarrow": "↔", "Rightarrow": "⇒", "Leftrightarrow": "⇔",
    "rightleftharpoons": "⇌", "circ": "°", "degree": "°", "angle": "∠", "triangle": "△", "perp": "⊥",
    "parallel": "∥", "sum": "∑", "prod": "∏", "int": "∫", "partial": "∂", "nabla": "∇", "propto": "∝",
    "therefore": "∴", "because": "∵", "in": "∈", "notin": "∉", "subset": "⊂", "supset": "⊃", "cup": "∪",
    "cap": "∩", "emptyset": "∅", "ldots": "…", "dots": "…", "cdots": "⋯", "hbar": "ħ", "ell": "ℓ",
    "mathbb{R}": "ℝ", "%": "%", "&": "&", "_": "_", "{": "{", "}": "}", "#": "#", "$": "$",
}
FUNCS = {"sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "lim", "exp", "min", "max", "det", "arcsin", "arccos", "arctan"}
SUP = str.maketrans("0123456789+-=()ni", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ")
SUB = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")
_SUP_OK, _SUB_OK = set("0123456789+-=()ni"), set("0123456789+-=()")
_MATH = re.compile(r"\$\$(.+?)\$\$|\$(.+?)\$", re.S)


def _group(s, i):
    """s[i] == '{'. Returns (inner, index after the matching '}')."""
    depth, j = 0, i
    while j < len(s):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
        j += 1
    return s[i + 1:], len(s)


def _arg(s, i):
    while i < len(s) and s[i] == " ":
        i += 1
    if i >= len(s):
        return "", i
    if s[i] == "{":
        return _group(s, i)
    if s[i] == "\\":
        m = re.match(r"\\[A-Za-z]+|\\.", s[i:])
        return m.group(0), i + len(m.group(0))
    return s[i], i + 1


def _script(text, table, ok, mark):
    if text and all(c in ok for c in text):
        return text.translate(table)
    return f"{mark}({text})" if len(text) > 1 else f"{mark}{text}"


def _simple(t):
    return bool(re.fullmatch(r"[\w.]+", t))


def convert(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+)|\\(.)", s[i:])
            name = m.group(1) or m.group(2)
            i += len(m.group(0))
            if name == "frac" or name == "dfrac":
                a, i = _arg(s, i); b, i = _arg(s, i)
                a, b = convert(a), convert(b)
                vulgar = {"1/2": "½", "1/3": "⅓", "2/3": "⅔", "1/4": "¼", "3/4": "¾"}.get(f"{a}/{b}")
                out.append(vulgar or (f"{a}/{b}" if _simple(a) and _simple(b) else f"({a})/({b})"))
            elif name == "sqrt":
                if i < len(s) and s[i] == "[":
                    j = s.find("]", i)
                    n, i = s[i + 1:j], j + 1
                    prefix = {"3": "∛", "4": "∜"}.get(n, f"{convert(n)}√")
                else:
                    prefix = "√"
                a, i = _arg(s, i); a = convert(a)
                out.append(prefix + (a if _simple(a) else f"({a})"))
            elif name == "ce":
                a, i = _arg(s, i); out.append(ce_to_text(a))
            elif name in ("text", "mathrm", "mathbf", "mathit", "textbf", "operatorname", "bar", "overline", "vec", "hat"):
                a, i = _arg(s, i); out.append(convert(a))
            elif name in ("left", "right"):
                if i < len(s):
                    out.append("" if s[i] == "." else s[i]); i += 1
            elif name == "begin":
                env, i = _arg(s, i)
                end = s.find("\\end{" + env + "}", i)
                body = s[i:end if end >= 0 else len(s)]
                i = (end + len("\\end{" + env + "}")) if end >= 0 else len(s)
                rows = [", ".join(convert(c.strip()) for c in r.split("&")) for r in body.split("\\\\") if r.strip()]
                out.append("[" + "; ".join(rows) + "]")
            elif name in GREEK:
                out.append(GREEK[name])
                if i + 1 < len(s) and s[i] == " " and s[i + 1].isalpha():      # LaTeX ignores the space after a command: \Delta T -> ΔT
                    i += 1
            elif name in SYMBOLS:
                out.append(SYMBOLS[name])
            elif name in FUNCS:
                out.append(name)
            elif name in (",", ";", ":", "!", " ", "quad", "qquad"):
                out.append(" " if name != "!" else "")
            else:
                out.append(name)
        elif c in "^_":
            a, i = _arg(s, i + 1)
            a = convert(a)
            out.append(_script(a, SUP, _SUP_OK, "^") if c == "^" else _script(a, SUB, _SUB_OK, "_"))
        elif c in "{}":
            i += 1
        else:
            out.append(c); i += 1
    return "".join(out)


def ce_to_text(s):
    """Chemistry: \\ce{2H2 + O2 -> 2H2O}  ->  2H₂ + O₂ → 2H₂O"""
    s = re.sub(r"<=>|<->", lambda m: "⇌" if m.group(0) == "<=>" else "↔", s)
    s = re.sub(r"->\[([^\]]*)\]", lambda m: "→(" + convert(m.group(1)) + ")", s)
    s = s.replace("->", "→").replace("<-", "←")
    s = re.sub(r"\^\{?(\d*[+-]?)\}?", lambda m: m.group(1).translate(SUP), s)           # SO4^2-  -> SO4²⁻
    s = re.sub(r"(?<=[A-Za-z\)\]])(\d*)([+-])(?=\s|$|\)|,)", lambda m: (m.group(1) + m.group(2)).translate(SUP), s)  # Na+
    s = re.sub(r"(?<=[A-Za-z\)\]])(\d+)", lambda m: m.group(1).translate(SUB), s)      # H2O -> H₂O
    return s


def latex_to_text(text):
    """Replace every $...$ / $$...$$ in a text by its readable form."""
    return _MATH.sub(lambda m: convert((m.group(1) or m.group(2)).strip()), text or "")
