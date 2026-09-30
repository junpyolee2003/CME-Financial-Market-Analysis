import { expect, test } from "@playwright/test";

test("public snapshot uses official widgets with provenance and no LIVE claim", async ({ page, request }) => {
  // Network-independent widget fixture: do not make automated tests repeatedly load Telegram posts.
  await page.route("https://telegram.org/js/telegram-widget.js*", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: "(()=>{const p=document.currentScript;if(!p?.isConnected)return;const f=document.createElement('iframe');f.src='about:blank';p.after(f);})();",
    }),
  );
  const response = await request.get("/api/public-news");
  expect(response.status()).toBe(200);
  const snapshot = await response.json();
  expect(snapshot.discovery).toBe("manual-public-web");
  expect(
    (
      await request.get("/api/public-news", { headers: { "If-None-Match": response.headers().etag } })
    ).status(),
  ).toBe(304);
  await page.goto("/public-news");
  await expect(page.locator(".public-post")).toHaveCount(6);
  await expect(page.locator(".status-pill")).toHaveText("PUBLIC SNAPSHOT");
  await expect(page.locator(".public-widget-host iframe")).toHaveCount(6);
  await expect(page.locator(".public-freshness")).toContainText("공개 페이지 확인");
  await expect(page.locator(".public-affiliation")).toContainText("공식 서비스와 관계없는");
  await page.getByRole("button", { name: "NATGAS", exact: true }).click();
  await expect(page.locator(".public-post")).toHaveCount(2);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
  await page.getByRole("button", { name: "ALL", exact: true }).click();
  await expect(page.locator(".public-post")).toHaveCount(6);
});

test("blocked widget keeps original public links available", async ({ page }) => {
  await page.route("https://telegram.org/js/telegram-widget.js*", (route) => route.abort());
  await page.goto("/public-news");
  await expect(page.locator(".public-post")).toHaveCount(6);
  await expect(page.locator(".public-widget-status").first()).toContainText("차단");
  await expect(page.locator(".public-original-link").first()).toHaveAttribute(
    "href",
    "https://t.me/WalterBloomberg/36132",
  );
});
