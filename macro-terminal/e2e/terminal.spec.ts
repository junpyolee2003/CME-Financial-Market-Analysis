import { expect, test } from "@playwright/test";
test("demo feed, merged originals, search, settings, generation and asset pages", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Macro news intelligence." })).toBeVisible();
  await expect(page.locator(".news-card")).not.toHaveCount(0);
  await expect(page.locator(".status-pill")).toHaveText("DEMO");
  await expect(page.locator(".confirmed").first()).toContainText("2 SOURCES REPORTING");
  await page.getByRole("textbox", { name: "Search news" }).fill("CPI");
  await expect(page.locator(".news-card")).toHaveCount(1);
  await page.locator(".news-card").click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.locator(".original-item")).toHaveCount(2);
  await expect(page.locator(".detail-content")).toContainText("UST2Y yield");
  await page.getByRole("button", { name: "Close detail" }).click();
  await page.getByRole("button", { name: "Clear search" }).click();
  await page.getByRole("button", { name: "Open settings", exact: true }).click();
  await page.getByRole("spinbutton", { name: "Numeric alert threshold" }).fill("75");
  await page.getByRole("textbox", { name: "New watchlist keyword" }).fill("TestSignal");
  await page.getByRole("button", { name: "ADD", exact: true }).click();
  await page.getByRole("button", { name: "ADD RULE", exact: true }).click();
  await page.getByLabel("Rule name").fill("Gold alert");
  await page.getByRole("button", { name: "SAVE PREFERENCES" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.locator(".watch-panel")).toContainText("testsignal");
  await expect(page.locator(".stat-card").last()).toContainText("75");
  await page.getByRole("button", { name: "GENERATE DEMO EVENT" }).click();
  await expect(page.locator(".alert-toast")).toBeVisible();
  await page.getByRole("link", { name: "Gold", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Gold macro drivers." })).toBeVisible();
  await expect(page.locator(".drivers")).toContainText("Central Bank Buying");
  await page.goto("/news-debug");
  await expect(page.getByRole("heading", { name: "Inside the signal." })).toBeVisible();
  await expect(page.locator(".debug-card").first()).toContainText("IMPORTANCE");
  expect(errors).toEqual([]);
});
test("mobile layout fits viewport and details remain usable", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.locator(".news-card").first()).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);
  await page.locator(".news-card").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Close detail" }).click();
});
test("API validation and demo source provenance", async ({ request }) => {
  expect((await request.get("/api/events?asset=INVALID")).status()).toBe(400);
  expect((await request.get("/api/events?minimum=NaN")).status()).toBe(400);
  expect(
    (
      await request.put("/api/settings", { headers: { origin: "https://example.invalid" }, data: {} })
    ).status(),
  ).toBe(403);
  const data = await (await request.get("/api/events")).json();
  expect(data.events.length).toBeGreaterThan(0);
  for (const event of data.events)
    for (const item of event.items) expect(["Walter Bloomberg", "FinancialJuice"]).toContain(item.source);
  const market = await (await request.get("/api/market")).json();
  expect(market.quotes.every((q: { isMock: boolean }) => q.isMock)).toBe(true);
});

test("SSE browser alerts respect thresholds and suppress repeated event notifications", async ({
  page,
  request,
}) => {
  await request.put("/api/settings", {
    headers: { origin: "http://localhost:3000" },
    data: { threshold: 100, keywords: [], rules: [] },
  });
  await page.addInitScript(() => {
    const state = window as unknown as { notices: string[] };
    state.notices = [];
    class TestNotification {
      static permission = "granted";
      static async requestPermission() {
        return "granted";
      }
      constructor(title: string) {
        state.notices.push(title);
      }
      close() {}
    }
    Object.defineProperty(window, "Notification", { value: TestNotification });
  });
  await page.goto("/");
  await expect(page.locator(".feed-footer")).toContainText("SSE CONNECTED");
  await expect(page.locator(".news-card")).not.toHaveCount(0);
  const first = await (
    await request.post("/api/demo", { headers: { origin: "http://localhost:3000" } })
  ).json();
  // The detail must reflect the SSE update before changing the threshold.
  await page.locator(".news-card").filter({ hasText: first.event.headline }).click();
  await expect(page.locator(".original-item")).toHaveCount(first.event.items.length);
  await page.getByRole("button", { name: "Close detail" }).click();
  await expect(page.locator(".alert-toast")).toHaveCount(0);
  expect(await page.evaluate(() => (window as unknown as { notices: string[] }).notices)).toEqual([]);
  await request.put("/api/settings", {
    headers: { origin: "http://localhost:3000" },
    data: { threshold: 0, keywords: [], rules: [] },
  });
  await request.post("/api/demo", { headers: { origin: "http://localhost:3000" } });
  await expect
    .poll(() => page.evaluate(() => (window as unknown as { notices: string[] }).notices.length))
    .toBe(1);
  expect((await page.evaluate(() => (window as unknown as { notices: string[] }).notices))[0]).toContain(
    "CRITICAL",
  );
  const duplicate = await (
    await request.post("/api/demo", { headers: { origin: "http://localhost:3000" } })
  ).json();
  await page.locator(".news-card").filter({ hasText: duplicate.event.headline }).click();
  await expect(page.locator(".original-item")).toHaveCount(duplicate.event.items.length);
  expect(await page.evaluate(() => (window as unknown as { notices: string[] }).notices.length)).toBe(1);
  await request.put("/api/settings", {
    headers: { origin: "http://localhost:3000" },
    data: { threshold: 80, keywords: ["Powell", "Iran", "OPEC", "Freeport LNG"], rules: [] },
  });
});
