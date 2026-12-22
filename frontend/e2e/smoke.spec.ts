import { expect, test } from "@playwright/test";

const dollars = (s: string | null) => Number((s ?? "").replace(/[^0-9.-]/g, ""));

test("dashboard loads, the DCF opens, and changing an input revalues the company", async ({ page }) => {
  const failed: string[] = [];
  page.on("response", (r) => { if (r.url().includes("/api/") && r.status() >= 500) failed.push(`${r.status()} ${r.url()}`); });

  await page.goto("/");
  // First visit shows the guided tour; a visitor can dismiss it.
  const skip = page.getByRole("button", { name: "Skip tour" });
  if (await skip.waitFor({ state: "visible", timeout: 8_000 }).then(() => true, () => false)) {
    await skip.click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
  }
  await expect(page.getByRole("heading", { name: "Market Overview" })).toBeVisible();

  await page.getByRole("link", { name: "DCF Valuation" }).first().click();
  await expect(page).toHaveURL(/\/dcf/);
  const value = page.getByTestId("dcf-value-per-share");
  await expect(value).toHaveText(/\$\d/, { timeout: 30_000 });
  const before = dollars(await value.textContent());
  expect(before).toBeGreaterThan(0);

  // A higher terminal growth rate must raise the value (WACC stays above g).
  const g = page.getByLabel("Terminal growth");
  const g0 = Number(await g.inputValue());
  await g.fill(String(g0 + 1));
  await expect.poll(async () => dollars(await value.textContent()), { timeout: 15_000 }).toBeGreaterThan(before);

  // Reverse DCF is shown alongside: the growth the market price implies.
  await expect(page.getByText("Reverse DCF", { exact: false }).first()).toBeVisible();
  expect(failed).toEqual([]);
});
