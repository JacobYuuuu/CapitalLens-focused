import { describe, expect, it } from "vitest";
import { GO } from "@/lib/shortcuts";
import { CATEGORIES, TERMS } from "@/lib/glossary";

describe("shortcuts and glossary data", () => {
  it("assigns each shortcut key and page once", () => {
    expect(new Set(GO.map((g) => g.key)).size).toBe(GO.length);
    expect(new Set(GO.map((g) => g.href)).size).toBe(GO.length);
  });
  it("has unique glossary ids in known categories, each with a definition", () => {
    expect(new Set(TERMS.map((t) => t.id)).size).toBe(TERMS.length);
    for (const t of TERMS) {
      expect(CATEGORIES).toContain(t.category);
      expect(t.definition.length).toBeGreaterThan(20);
      expect(t.id).toMatch(/^[a-z0-9-]+$/);
    }
  });
});
