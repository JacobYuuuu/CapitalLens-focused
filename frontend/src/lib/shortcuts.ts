/** Keyboard shortcuts: press g, then a letter, to go to a page. "?" lists them. */
export const GO: { key: string; href: string; label: string }[] = [
  { key: "d", href: "/", label: "Dashboard" },
  { key: "s", href: "/screener", label: "Stock screener" },
  { key: "m", href: "/macro", label: "Macro dashboard" },
  { key: "r", href: "/research", label: "Company research" },
  { key: "v", href: "/dcf", label: "DCF valuation" },
  { key: "c", href: "/comps", label: "Comparables" },
  { key: "x", href: "/compare", label: "Company comparison" },
  { key: "e", href: "/earnings", label: "Earnings center" },
  { key: "t", href: "/thesis", label: "Thesis builder" },
  { key: "a", href: "/assistant", label: "AI analyst" },
  { key: "b", href: "/backtest", label: "Backtester" },
  { key: "f", href: "/factors", label: "Factor analysis" },
  { key: "k", href: "/risk", label: "Monte Carlo" },
  { key: "o", href: "/options", label: "Options" },
  { key: "3", href: "/model", label: "Three-statement model" },
  { key: "l", href: "/lbo", label: "LBO model" },
  { key: "n", href: "/merger", label: "M&A model" },
  { key: "u", href: "/fpa", label: "FP&A workspace" },
  { key: "p", href: "/portfolio", label: "Portfolio" },
  { key: "z", href: "/optimizer", label: "Optimizer" },
  { key: "w", href: "/alerts", label: "Alerts" },
  { key: "h", href: "/reports", label: "Reports" },
  { key: "i", href: "/glossary", label: "Glossary" },
];
export const keyFor = (href: string) => GO.find((g) => g.href === href)?.key;

/** True when the keypress belongs to a text field or a modified shortcut (⌘, Ctrl, Alt), not to us. */
export function isTyping(e: KeyboardEvent) {
  if (e.metaKey || e.ctrlKey || e.altKey) return true;
  const t = e.target as HTMLElement | null;
  if (!t) return false;
  return t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName);
}
