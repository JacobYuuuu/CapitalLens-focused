/**
 * Regenerates docs/screenshots at a 1280 x 800 laptop window on the demo data. Skipped unless SCREENSHOTS=1:
 *
 *   API_URL=http://127.0.0.1:8021 npm run build
 *   SCREENSHOTS=1 PYTHON=../backend/.venv/bin/python npx playwright test screenshots
 */
import { expect, type Page, test } from "@playwright/test";
import path from "node:path";

test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to regenerate the README screenshots");

const OUT = path.resolve(__dirname, "../../docs/screenshots");

async function open(page: Page, url: string, ready: string, opts: { dark?: boolean } = {}) {
  await page.addInitScript((dark) => {
    localStorage.setItem("cl.tour.done", "true");
    localStorage.setItem("cl.theme", dark ? "dark" : "light");
  }, !!opts.dark);
  await page.goto(url);
  const escaped = ready.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  await expect(page.getByText(new RegExp(escaped, "i")).first()).toBeVisible({ timeout: 30_000 });
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(600);   // let charts finish their entry animation
}

async function shot(page: Page, name: string) {
  await page.screenshot({ path: path.join(OUT, `${name}.jpg`), type: "jpeg", quality: 82 });
}

async function scrollTo(page: Page, text: string) {
  await page.getByText(text, { exact: false }).first().evaluate((el) => {
    const top = el.getBoundingClientRect().top + window.scrollY - 150;   // clear the sticky header
    window.scrollTo(0, top);
  });
  await page.waitForTimeout(400);
}

test("dashboard", async ({ page }) => { await open(page, "/", "Market Overview"); await shot(page, "dashboard"); });
async function statements(page: Page) {
  await page.getByRole("tab", { name: "Financial statements" }).click();
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(500);
}
test("research", async ({ page }) => { await open(page, "/research", "Business profile"); await shot(page, "research"); });
test("research-dark", async ({ page }) => { await open(page, "/research", "Business profile", { dark: true }); await statements(page); await shot(page, "research-dark"); });
test("dcf", async ({ page }) => { await open(page, "/dcf", "Value per share"); await shot(page, "dcf"); });
test("dcf-reverse", async ({ page }) => {
  await open(page, "/dcf", "Value per share");
  await scrollTo(page, "Reverse DCF: growth implied by the price");
  await shot(page, "dcf-reverse");
});
test("dcf-sensitivity", async ({ page }) => {
  await open(page, "/dcf", "Value per share");
  await scrollTo(page, "Sensitivity: WACC");
  await shot(page, "dcf-sensitivity");
});
test("comps", async ({ page }) => { await open(page, "/comps", "Implied"); await shot(page, "comps"); });
test("compare", async ({ page }) => { await open(page, "/compare", "Company comparison"); await shot(page, "compare"); });
test("screener", async ({ page }) => { await open(page, "/screener", "Stock screener"); await shot(page, "screener"); });
test("macro", async ({ page }) => { await open(page, "/macro", "Macro"); await shot(page, "macro"); });
test("portfolio", async ({ page }) => { await open(page, "/portfolio", "Time-weighted"); await shot(page, "portfolio"); });
test("three-statement", async ({ page }) => { await open(page, "/model", "Balance sheet"); await shot(page, "three-statement"); });
test("lbo", async ({ page }) => { await open(page, "/lbo", "IRR"); await shot(page, "lbo"); });
test("fpa", async ({ page }) => { await open(page, "/fpa", "Budget vs actual"); await shot(page, "fpa"); });
test("fpa-volume-rate", async ({ page }) => {
  await open(page, "/fpa", "Budget vs actual");
  await scrollTo(page, "Volume and rate");
  await shot(page, "fpa-volume-rate");
});
test("assistant", async ({ page }) => {
  await open(page, "/assistant", "Research tasks");
  await page.getByRole("button", { name: /Equity research report/ }).first().click();
  await expect(page.getByText("matched their cited source").first()).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(400);
  await shot(page, "assistant");
  await page.locator("#grounding").scrollIntoViewIfNeeded();
  await page.getByText("Show where each number was found").click();
  await page.locator("#grounding").evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 150));
  await page.waitForTimeout(300);
  await shot(page, "assistant-grounding");
});
