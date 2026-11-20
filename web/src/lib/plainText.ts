/**
 * Plain-text versions of things for screen readers and titles.
 */

/** "PHYSICS" -> "Physics", "jee_main" -> "Jee Main". */
export function titleCase(code: string): string {
  return code
    .toLowerCase()
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((w) => w[0].toUpperCase() + w.slice(1))
    .join(" ");
}

/** "JEE Main 2027 Physics", from the blueprint's target and subject. */
export function examTitle(target: string, subject: string): string {
  return `${target} ${titleCase(subject)}`;
}

/**
 * Rough readable text from Markdown-lite with LaTeX, for accessible names.
 * "$\dfrac{g}{4}$" -> "g/4", "$16\ \text{m s}^{-1}$" -> "16 m s^-1".
 */
export function plainMath(text: string): string {
  let s = text.replace(/\*\*/g, "").replace(/\$/g, "");
  for (let i = 0; i < 5; i++) {
    const before = s;
    s = s.replace(/\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}/g, "$1/$2").replace(/\\sqrt\{([^{}]*)\}/g, "root $1");
    s = s.replace(/\\(?:text|mathrm|mathbf|mathit|operatorname|hat|vec|bar|overline)\{([^{}]*)\}/g, "$1");
    if (s === before) break;
  }
  const words: Record<string, string> = {
    times: "×", cdot: "·", pi: "π", theta: "θ", alpha: "α", beta: "β", gamma: "γ", lambda: "λ",
    mu: "μ", omega: "ω", Omega: "Ω", Delta: "Δ", rho: "ρ", sigma: "σ", epsilon: "ε", varepsilon: "ε",
    phi: "φ", circ: "°", infty: "infinity", pm: "±", le: "≤", ge: "≥", leq: "≤", geq: "≥", approx: "≈",
    rightarrow: "→", to: "→", propto: "proportional to",
  };
  s = s.replace(/\\([A-Za-z]+)/g, (_, w: string) => words[w] ?? (w === "left" || w === "right" ? "" : ` ${w} `));
  s = s.replace(/\^\{([^{}]*)\}/g, "^$1").replace(/_\{([^{}]*)\}/g, "_$1");
  s = s.replace(/\\[,;:! ]/g, " ").replace(/[{}]/g, "").replace(/~/g, " ");
  return s.replace(/\s+/g, " ").trim();
}
