/**
 * Records the README's demo GIF (docs/screenshots/demo.gif) on the demo data: the DCF revaluing when an
 * input changes, the reverse DCF, and an AI research report with its grounding check. Skipped unless DEMO_GIF=1:
 *
 *   API_URL=http://127.0.0.1:8021 npm run build
 *   DEMO_GIF=1 PYTHON=../backend/.venv/bin/python npx playwright test demo-gif
 *
 * Playwright captures screenshots while it drives the pages, then e2e/make_demo_gif.py (Pillow, which the
 * backend already installs) turns them into an optimized GIF. Recording-only tweaks: a drawn cursor so
 * viewers can follow the clicks, and the ticker tape paused so it does not inflate the file.
 */
import { expect, type Locator, type Page, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

test.skip(!process.env.DEMO_GIF, "set DEMO_GIF=1 to record the README demo GIF");
test.setTimeout(180_000);

const OUT = path.resolve(__dirname, "../../docs/screenshots/demo.gif");

const CURSOR = `
  (() => {
    const style = document.createElement("style");
    style.textContent = ".tape-track { animation-play-state: paused !important; } * { caret-color: transparent; }";
    const c = document.createElement("div");
    c.innerHTML = '<svg width="22" height="22" viewBox="0 0 22 22"><path d="M3 2 L3 18 L7.5 13.8 L10.6 20.5 L13.4 19.2 L10.3 12.6 L16.5 12.4 Z" fill="#111" stroke="#fff" stroke-width="1.4" stroke-linejoin="round"/></svg>';
    Object.assign(c.style, { position: "fixed", left: "-40px", top: "-40px", zIndex: "2147483647", pointerEvents: "none" });
    const add = () => { document.head.appendChild(style); document.body.appendChild(c); };
    if (document.body) add(); else document.addEventListener("DOMContentLoaded", add);
    addEventListener("mousemove", (e) => { c.style.left = e.clientX - 3 + "px"; c.style.top = e.clientY - 2 + "px"; }, true);
  })();`;

/** Captures frames until stop() is called; each frame is named by its capture time in ms. */
function recorder(page: Page, dir: string) {
  let on = true;
  const start = Date.now();
  const loop = (async () => {
    while (on) {
      const t = Date.now() - start;
      try {
        await page.screenshot({ path: path.join(dir, `${String(t).padStart(7, "0")}.png`) });
      } catch {
        await page.waitForTimeout(50);   // mid-navigation; try again
      }
    }
  })();
  return async () => { on = false; await loop; };
}

async function glide(page: Page, target: Locator) {
  const box = await target.boundingBox();
  if (!box) return;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 18 });
  await page.waitForTimeout(250);
}

async function scrollBy(page: Page, dy: number, steps = 24) {
  for (let i = 0; i < steps; i++) {
    await page.evaluate((d) => window.scrollBy(0, d), dy / steps);
    await page.waitForTimeout(30);
  }
}

test("demo-gif", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("cl.tour.done", "true"));
  await page.addInitScript(CURSOR);
  await page.goto("/dcf");
  const value = page.getByTestId("dcf-value-per-share");
  await expect(value).toHaveText(/\$\d/, { timeout: 30_000 });
  await page.waitForLoadState("networkidle");
  await page.mouse.move(640, 420);
  await page.waitForTimeout(600);

  const frames = fs.mkdtempSync(path.join(os.tmpdir(), "capitallens-gif-"));
  const stop = recorder(page, frames);

  // 1. DCF: the value updates as soon as an assumption changes.
  await page.waitForTimeout(1800);
  const g = page.getByLabel("Terminal growth");
  await g.scrollIntoViewIfNeeded();
  await glide(page, g);
  await g.click({ clickCount: 3 });
  await page.keyboard.type("3.5", { delay: 180 });
  const before = await value.textContent();
  await expect(value).not.toHaveText(before ?? "", { timeout: 15_000 });
  await page.evaluate(() => window.scrollTo({ top: 0 }));
  await glide(page, value);
  await page.waitForTimeout(2600);

  // Back to the derived defaults, then the reverse DCF.
  const reset = page.getByRole("button", { name: "Reset to defaults" });
  await glide(page, reset);
  await reset.click();
  await page.waitForTimeout(1800);
  const reverse = page.getByText("Reverse DCF: growth implied by the price").first();
  const top = await reverse.evaluate((el) => el.getBoundingClientRect().top + window.scrollY - 140);
  await scrollBy(page, top, 14);
  await page.mouse.move(700, 430, { steps: 12 });
  await page.waitForTimeout(4200);

  // 2. AI analyst: a research report and its grounding check.
  await page.evaluate(() => window.scrollTo({ top: 0 }));
  const nav = page.getByRole("link", { name: "AI Analyst" }).first();
  await glide(page, nav);
  await nav.click();
  const task = page.getByRole("button", { name: /Equity research report/ }).first();
  await expect(task).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(1000);
  await glide(page, task);
  await task.click();
  await expect(page.getByText("matched their cited source").first()).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(1500);
  // The chip at the top of the answer links to the grounding card.
  const chip = page.locator('a[href="#grounding"]').first();
  await glide(page, chip);
  await page.waitForTimeout(1500);
  await chip.click();
  await page.locator("#grounding").evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 150));
  await page.waitForTimeout(1500);
  const where = page.getByText("Show where each number was found");
  await glide(page, where);
  await where.click();
  await page.waitForTimeout(1000);
  await page.mouse.move(820, 560, { steps: 12 });
  await page.waitForTimeout(4500);

  await stop();
  const python = process.env.PYTHON ?? "python";
  const log = execFileSync(python, [path.join(__dirname, "make_demo_gif.py"), frames, OUT], { encoding: "utf8" });
  console.log(log.trim());
  fs.rmSync(frames, { recursive: true, force: true });
});
