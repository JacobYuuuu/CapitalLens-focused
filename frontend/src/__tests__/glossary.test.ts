import { existsSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { CATEGORIES, TERMS } from "@/lib/glossary";

describe("glossary", () => {
  it("has unique ids and terms", () => {
    expect(new Set(TERMS.map((t) => t.id)).size).toBe(TERMS.length);
    expect(new Set(TERMS.map((t) => t.term.toLowerCase())).size).toBe(TERMS.length);
  });

  it("links only to pages that exist", () => {
    const appDir = path.resolve(__dirname, "../app");
    for (const t of TERMS) for (const p of t.pages ?? []) {
      expect(existsSync(path.join(appDir, p.href.replace(/^\//, ""), "page.tsx")), `${t.id} -> ${p.href}`).toBe(true);
    }
  });

  it("uses every category and writes definitions as sentences", () => {
    expect(new Set(TERMS.map((t) => t.category))).toEqual(new Set(CATEGORIES));
    for (const t of TERMS) expect(t.definition.trim().endsWith("."), t.id).toBe(true);
  });

  it("covers the flagship concepts", () => {
    const ids = new Set(TERMS.map((t) => t.id));
    for (const id of ["dcf", "wacc", "terminal-value", "mid-year", "reverse-dcf", "variance", "volume-rate", "arpu", "grounding"]) expect(ids.has(id), id).toBe(true);
  });
});
