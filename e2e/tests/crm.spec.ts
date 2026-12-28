import { expect, test } from "@playwright/test";

import { importConnections, PASSWORD, register } from "./helpers";

test("sign in, wrong password, sign out", async ({ page }) => {
  const email = await register(page);
  await page.getByRole("button", { name: "Account and settings" }).click();
  await page.getByText("Sign out").click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("not the password");
  await page.locator('button[type="submit"]').click();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.getByLabel("Password").fill(PASSWORD);
  await page.locator('button[type="submit"]').click();
  await expect(page.getByRole("heading", { name: "Today", level: 1 })).toBeVisible();
});

test("import people, import them again without duplicates, filter, open a person and a company", async ({ page }) => {
  await register(page);
  await importConnections(page);
  await page.goto("/connections");
  const rows = page.locator(".ant-table-tbody tr.ant-table-row");
  await expect(rows).toHaveCount(3); // Ada appears twice in the file, once here

  await importConnections(page, "Again.csv", "Edsger,Dijkstra,https://www.linkedin.com/in/edsger-dijkstra,,Eindhoven,Professor,11 Nov 2023");
  await page.goto("/connections");
  await expect(rows).toHaveCount(4);

  await page.getByPlaceholder("Name, company or position").fill("Hopper");
  await expect(rows).toHaveCount(1);
  await rows.first().getByText("Grace Hopper").click();
  await expect(page.getByRole("heading", { name: "Grace Hopper", level: 1 })).toBeVisible();

  await page.goto("/companies");
  await page.getByText("Bletchley").first().click();
  await expect(page.getByText("Alan Turing").first()).toBeVisible();
});

test("record a conversation from the person's page, and plan a task for them", async ({ page }) => {
  await register(page);
  await importConnections(page);
  await page.goto("/connections");
  await page.getByText("Grace Hopper").first().click();
  await expect(page.getByRole("heading", { name: "Grace Hopper", level: 1 })).toBeVisible();

  await page.getByRole("button", { name: "Log message" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Message or summary").fill("Asked about the reunion");
  await dialog.locator(".ant-modal-footer .ant-btn-primary").click();
  await expect(page.getByText("Logged", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Task", exact: false }).last().click();
  await page.getByLabel("Title").fill("Send Grace the notes");
  // Something else changes meanwhile and the page behind the form refreshes: what was typed stays.
  const id = page.url().split("/").pop()?.split("?")[0];
  const added = await page.request.post("/api/v1/activities?today=2026-12-28", {
    headers: { "X-Requested-With": "ConnectIQ" },
    data: { kind: "note", title: "Met at the reunion", contact_id: id },
  });
  expect(added.status()).toBe(201);
  await expect(page.getByText("Met at the reunion").first()).toBeVisible();
  await expect(page.getByLabel("Title")).toHaveValue("Send Grace the notes");
  await page.getByRole("button", { name: "Save", exact: true }).last().click();
  await expect(page.getByText("Send Grace the notes").first()).toBeVisible();

  await page.goto("/outreach");
  await expect(page.getByText("Grace Hopper").first()).toBeVisible();
});

test("a page that can't load says so and recovers", async ({ page }) => {
  await register(page);
  await page.route("**/api/v1/integrations/linkedin", (route) => route.abort());
  await page.goto("/integrations");
  await expect(page.getByText("LinkedIn's status couldn't be loaded.")).toBeVisible();
  await page.unroute("**/api/v1/integrations/linkedin");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("What ConnectIQ can do with it")).toBeVisible();
});

for (const width of [1280, 375]) {
  test(`every page opens without errors or sideways scrolling at ${width}px`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await register(page);
    await page.setViewportSize({ width, height: 800 });
    for (const path of ["/", "/priorities", "/outreach", "/connections", "/companies", "/opportunities", "/saved-posts", "/content", "/analytics", "/integrations", "/settings", "/settings?tab=account", "/setup"]) {
      await page.goto(path);
      await expect(page.locator("h1").first()).toBeVisible();
      const over = await page.evaluate(() => {
        const main = document.getElementById("app-main")!;
        return Math.max(main.scrollWidth - main.clientWidth, document.documentElement.scrollWidth - window.innerWidth);
      });
      expect(over, path).toBeLessThanOrEqual(1);
    }
    expect(errors).toEqual([]);
  });
}
