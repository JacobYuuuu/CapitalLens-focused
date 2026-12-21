import { describe, expect, it } from "vitest";
import { compact, fin, millions, mult, pct, signedPct, timeAxis, tone, usd } from "@/lib/format";

describe("number formatting", () => {
  it("formats percentages from fractions", () => {
    expect(pct(0.1234)).toBe("12.3%");
    expect(pct(-0.05, 2)).toBe("-5.00%");
    expect(signedPct(0.021)).toBe("+2.1%");
    expect(signedPct(-0.021)).toBe("-2.1%");
  });
  it("shows a dash or NM for missing values instead of a fake number", () => {
    expect(pct(null)).toBe("—");
    expect(pct(Number.NaN)).toBe("—");
    expect(usd(undefined)).toBe("—");
    expect(mult(null)).toBe("NM");
  });
  it("formats currency with sign before the symbol", () => {
    expect(usd(1234.5)).toBe("$1,234.50");
    expect(usd(-1234.5, 0)).toBe("-$1,235");
  });
  it("uses accounting parentheses for negative statement values", () => {
    expect(fin(-2500)).toBe("(2,500)");
    expect(fin(2500)).toBe("2,500");
  });
  it("scales USD millions to M / B / T", () => {
    expect(millions(950)).toBe("$950M");
    expect(millions(15233)).toBe("$15.2B");
    expect(millions(-2_400_000)).toBe("-$2.40T");
  });
  it("formats multiples and compact numbers", () => {
    expect(mult(20.555)).toBe("20.6x");
    expect(compact(348595)).toBe("348.6K");
  });
  it("maps sign to semantic tone classes", () => {
    expect(tone(0.1)).toBe("text-pos");
    expect(tone(-0.1)).toBe("text-neg");
    expect(tone(null)).toBe("text-muted");
  });
});

describe("timeAxis", () => {
  const days = (start: string, n: number) => Array.from({ length: n }, (_, i) => new Date(Date.parse(start) + i * 86400000).toISOString().slice(0, 10));
  it("uses unique, calendar-aligned month ticks for long ranges", () => {
    const { ticks, format } = timeAxis(days("2024-01-01", 730));
    expect(new Set(ticks.map(format)).size).toBe(ticks.length);
    expect(ticks.length).toBeLessThanOrEqual(7);
    expect(format("2026-08-03")).toBe("Aug '26");
  });
  it("labels days for short ranges", () => {
    const { ticks, format } = timeAxis(days("2026-11-01", 30));
    expect(ticks.length).toBeGreaterThan(3);
    expect(format("2026-11-05")).toBe("Nov 5");
  });
});
