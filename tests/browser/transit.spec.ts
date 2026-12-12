import { test, expect } from "@playwright/test";
test("board, bilingual stop directory, permanent vehicle link and staff fleet", async ({
  page,
}) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Departure board" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Stops", exact: true }).click();
  await expect(
    page.getByText("Market Junction", { exact: true }).last(),
  ).toBeVisible();
  await page.getByRole("button", { name: "മലയാളം" }).click();
  await expect(
    page.getByRole("heading", { name: "സ്റ്റോപ്പ് പട്ടിക" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "English" }).click();
  await page.goto("/b/KL-DEMO-01");
  await expect(page.getByRole("heading", { name: "Bus 01" })).toBeVisible();
  await page.getByRole("link", { name: "Fleet console" }).click();
  await page.getByLabel("Login", { exact: true }).fill("admin1");
  await page.getByLabel("Password").fill("local-transit");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("heading", { name: "Vehicle status" }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "View bus ↗" })).toHaveAttribute(
    "href",
    "/b/KL-DEMO-01",
  );
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(
    page.getByRole("heading", { name: "Staff sign-in" }),
  ).toBeVisible();
});
