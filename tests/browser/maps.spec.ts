import { test, expect } from "@playwright/test";

test.describe("Local Kerala maps", () => {
  test.beforeEach(async ({ page, request }) => {
    const links = await (await request.get("/api/v1/public/links")).json();
    test.skip(
      !links.map_style?.endsWith("/tiles/styles/light/style.json"),
      "Local maps disabled",
    );
    const style = await (await request.get(links.map_style)).json();
    const origin = new URL(links.map_style).origin;
    for (const url of [
      style.glyphs,
      style.sprite,
      ...style.sources.protomaps.tiles,
    ]) {
      expect(new URL(url).origin).toBe(origin);
    }
    page.on("pageerror", (error) => {
      throw error;
    });
  });

  test("route preview loads roads and ordered stops", async ({ page }) => {
    await page.goto("/admin");
    await page.getByLabel("Login", { exact: true }).fill("admin1");
    await page.getByLabel("Password").fill("local-transit");
    await page.getByRole("button", { name: "Sign in" }).click();
    await page
      .locator("summary")
      .filter({ hasText: "Create directional route" })
      .click();
    const source = page.getByLabel("Source route");
    await expect(source.locator("option").nth(1)).toBeAttached();
    const tile = page.waitForResponse(
      (r) => r.url().endsWith(".mvt") && r.ok(),
    );
    await source.selectOption({ index: 1 });
    await tile;
    await expect(page.locator(".maplibregl-marker").first()).toBeVisible();
    await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  });

  test("live map loads a local road tile and a simulated bus", async ({
    page,
  }) => {
    await page.route("**/public/vehicles/KL-DEMO-01", (route) =>
      route.fulfill({
        json: {
          public_ref: "KL-DEMO-01",
          operator: "Demo",
          label: "Bus 01",
          trip_id: "demo",
        },
      }),
    );
    await page.route("**/public/trips/demo/status", (route) =>
      route.fulfill({
        json: {
          label: "Bus 01",
          route: "Demo",
          status: "LIVE",
          stops: [],
          latitude: 10.525,
          longitude: 76.2205,
          coordinates: [
            [76.229, 10.523],
            [76.2205, 10.525],
            [76.215, 10.531],
            [76.208, 10.535],
          ],
        },
      }),
    );
    await page.routeWebSocket("**/ws/public/trips/demo", () => {});
    const tile = page.waitForResponse(
      (r) => r.url().endsWith(".mvt") && r.ok(),
    );
    await page.goto("/b/KL-DEMO-01");
    await tile;
    await expect(page.locator(".maplibregl-marker")).toBeVisible();
    await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  });
});
