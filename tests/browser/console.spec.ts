import { expect, test } from "@playwright/test";

for (const profile of [
  {
    login: "platform",
    heading: "Institutions",
    section: "Onboard institution",
    field: "Institution name",
  },
  {
    login: "admin3",
    heading: "School transport",
    section: "Import students",
    field: "CSV with reference,display_name columns",
  },
]) {
  test(
    profile.login +
      " can open the correct management forms on a narrow display",
    async ({ page }) => {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto("/admin");
      await page.getByLabel("Login", { exact: true }).fill(profile.login);
      await page.getByLabel("Password").fill("local-transit");
      await page.getByRole("button", { name: "Sign in" }).click();
      await expect(
        page.getByRole("heading", { name: profile.heading, exact: true }),
      ).toBeVisible();
      const summary = page
        .locator("summary")
        .filter({ hasText: profile.section })
        .first();
      await summary.focus();
      await page.keyboard.press("Enter");
      await expect(
        page.getByLabel(profile.field, { exact: true }),
      ).toBeVisible();
      if (profile.login === "platform") {
        await page
          .locator("summary")
          .filter({ hasText: "School delivery" })
          .first()
          .click();
        await expect(
          page.getByLabel("Platform-managed Meta phone number ID").first(),
        ).toBeVisible();
      }
      if (profile.login === "admin3") {
        await page
          .locator("summary")
          .filter({ hasText: "Guardian alerts" })
          .click();
        await expect(page.getByText(/School ID ·/)).toBeVisible();
        await expect(
          page.getByLabel("Platform-managed Meta phone number ID"),
        ).toHaveCount(0);
        await expect(
          page.getByRole("heading", { name: "Institutions", exact: true }),
        ).toHaveCount(0);
      }
    },
  );
}

test("school staff can manage transport while billing is offline and refresh billing after reconnection", async ({
  page,
}) => {
  const endpoint = "**/api/v1/admin/billing/usage";
  await page.route(endpoint, (route) => route.abort("connectionfailed"));
  await page.goto("/admin");
  await page.getByLabel("Login", { exact: true }).fill("admin3");
  await page.getByLabel("Password").fill("local-transit");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("heading", { name: "School transport", exact: true }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("alert")
      .filter({ hasText: "Message activity update failed" }),
  ).toBeVisible();
  await expect(page.getByText("Bus 03", { exact: true }).first()).toBeVisible();
  await page.unroute(endpoint);
  const recovered = page.waitForResponse(
    (r) => r.url().endsWith("/admin/billing/usage") && r.ok(),
  );
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await recovered;
  await expect(
    page
      .getByRole("alert")
      .filter({ hasText: "Message activity update failed" }),
  ).toHaveCount(0);
});

test("operator can preview a route revision and import a verified line", async ({
  page,
}) => {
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
  await source.selectOption({ index: 1 });
  const points = page.getByRole("textbox", {
    name: "Road coordinates [longitude, latitude] in travel order",
    exact: true,
  });
  await expect(points).not.toHaveValue("");
  await expect(
    page.getByRole("img", { name: "Route geometry and ordered stops" }),
  ).toBeVisible();
  const imported = [
    [76.229, 10.523],
    [76.226, 10.524],
    [76.2205, 10.525],
  ];
  const picker = page.getByLabel("Import verified GeoJSON");
  await picker.setInputFiles({
    name: "trace.geojson",
    mimeType: "application/geo+json",
    buffer: Buffer.from(
      JSON.stringify({
        type: "Feature",
        geometry: { type: "LineString", coordinates: imported },
      }),
    ),
  });
  await expect(points).toHaveValue(JSON.stringify(imported));
  await picker.setInputFiles({
    name: "invalid.geojson",
    mimeType: "application/geo+json",
    buffer: Buffer.from('{"type":"Point","coordinates":[1,1]}'),
  });
  await expect(
    page.getByRole("alert").filter({ hasText: "single GeoJSON LineString" }),
  ).toBeVisible();
  await expect(points).toHaveValue(JSON.stringify(imported));
});

test("school admin can preview stop files and cancel assignment removal", async ({
  page,
}) => {
  await page.goto("/admin");
  await page.getByLabel("Login", { exact: true }).fill("admin3");
  await page.getByLabel("Password").fill("local-transit");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page
    .locator("summary")
    .filter({ hasText: "Current assignments" })
    .click();
  const remove = page
    .getByRole("button", { name: /Remove assignment for Asha/ })
    .first();
  await expect(remove).toBeVisible();
  const confirmation = page.waitForEvent("dialog");
  const click = remove.click();
  const dialog = await confirmation;
  const prompt = dialog.message();
  await dialog.dismiss();
  await click;
  expect(prompt).toContain("SYN-001");
  await expect(remove).toBeVisible();

  await page
    .locator("summary")
    .filter({ hasText: "Import stops from CSV" })
    .click();
  const text =
    "reference,name,name_ml,locality,latitude,longitude\nUI-A,Bridge,പാലം,Kochi,10,76";
  await page
    .getByLabel("Choose stops file")
    .setInputFiles({
      name: "stops.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(text),
    });
  const preview = page.getByRole("button", { name: "Preview stops" });
  const commit = page.getByRole("button", {
    name: "Import stops",
    exact: true,
  });
  await preview.click();
  await expect(commit).toBeEnabled();
  await page
    .getByRole("textbox", { name: "Stop CSV" })
    .fill(text + "\nUI-A,Park,പാർക്ക്,Kochi,10,76");
  await expect(commit).toBeDisabled();
  await preview.click();
  await expect(page.getByText(/Row 3 · Duplicate reference/)).toBeVisible();
  await expect(commit).toBeDisabled();
});
