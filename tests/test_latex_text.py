import pytest

from app.services.latex_text import latex_to_text as L


@pytest.mark.parametrize("src, expected", [
    (r"$\frac{1}{2}at^2$", "½at²"),
    (r"$x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}$", "x = (-b ± √(b² - 4ac))/(2a)"),
    (r"$\ce{H2SO4}$", "H₂SO₄"),
    (r"$\ce{2H2 + O2 -> 2H2O}$", "2H₂ + O₂ → 2H₂O"),
    (r"$\ce{N2 + 3H2 <=> 2NH3}$", "N₂ + 3H₂ ⇌ 2NH₃"),
    (r"$\ce{SO4^2-}$ ও $\ce{Na+}$", "SO₄²⁻ ও Na⁺"),
    (r"$\ce{CaCO3 ->[\Delta] CaO + CO2}$", "CaCO₃ →(Δ) CaO + CO₂"),
    (r"$\sin^2\theta + \cos^2\theta = 1$", "sin²θ + cos²θ = 1"),
    (r"$\log_{10} x$", "log₁₀ x"),
    (r"$\begin{pmatrix} a & b \\ c & d \end{pmatrix}$", "[a, b; c, d]"),
    (r"$E = mc^2$ এবং $\Delta T$", "E = mc² এবং ΔT"),
    ("দাম $5 টাকা", "দাম $5 টাকা"),          # a lone dollar sign is left alone
    ("সাধারণ লেখা", "সাধারণ লেখা"),
    ("", ""),
])
def test_latex_to_text(src, expected):
    assert L(src) == expected
