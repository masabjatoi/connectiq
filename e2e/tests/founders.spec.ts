import { expect, test, type Page } from "@playwright/test";

import { importConnections, register } from "./helpers";

const save = (page: Page) => page.getByRole("dialog").getByRole("button", { name: "Save", exact: true }).click();

test("a founder found by title is researched, planned for, drafted and moved, and it all stays", async ({ page }) => {
  await register(page);
  await importConnections(page);

  // Only the person whose title says founder is listed, and as a claim, not a confirmed founder.
  await page.getByRole("menuitem", { name: "Founders" }).click();
  await expect(page.getByRole("heading", { name: "Founders", level: 1 })).toBeVisible();
  await page.getByRole("tab", { name: "Directory" }).click();
  const rows = page.locator(".ant-table-tbody tr.ant-table-row");
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("Not checked");
  await rows.first().getByRole("link", { name: "Ada Lovelace" }).click();
  await expect(page.getByRole("heading", { name: "Ada Lovelace", level: 1 })).toBeVisible();

  // A fact needs its page.
  await page.getByRole("button", { name: "Add finding" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("What you found").fill("They sell a calculating engine to shipping offices.");
  await save(page);
  await expect(dialog.getByText("A fact needs the page it comes from.")).toBeVisible();
  await dialog.getByLabel("Link to the page").fill("https://engines.example.com/product");
  await save(page);
  await expect(dialog).toBeHidden();
  await expect(page.locator(".founder-finding")).toContainText("They sell a calculating engine");

  await page.getByRole("button", { name: "Add idea" }).click();
  await dialog.getByLabel("In a few words").fill("Read shipping forms automatically");
  await dialog.getByLabel("What you would do").fill("Turn scanned forms into engine input.");
  await save(page);
  await expect(dialog).toBeHidden();
  await expect(page.locator(".founder-idea")).toContainText("None yet: this is a guess.");

  // A weak message is called out, a good one becomes a draft that nobody sent.
  await page.getByRole("button", { name: "Write approach" }).click();
  await dialog.getByLabel("First message").fill("Hi, I am an AI engineer. Are there any vacancies?");
  await save(page);
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Worth rewriting")).toBeVisible();
  const message = "Your engine takes typed input, but shipping offices still work from scanned forms. Who types those in today?";
  await page.getByRole("button", { name: "edit Edit", exact: true }).click();
  await dialog.getByLabel("First message").fill(message);
  await save(page);
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Worth rewriting")).toHaveCount(0);
  await page.getByRole("button", { name: "Prepare as a draft" }).click();
  await expect(page.getByText("Nothing was sent.", { exact: false })).toBeVisible();
  await page.getByRole("link", { name: "Contact page" }).click();
  await page.getByRole("tab", { name: "Conversations" }).click();
  await expect(page.getByText("Draft").first()).toBeVisible();

  // The same research is on the person's page, and the stage moves by hand.
  await page.getByRole("tab", { name: "Research" }).click();
  await expect(page.locator(".founder-finding")).toContainText("They sell a calculating engine");
  await page.goto("/founders?tab=pipeline");
  const card = page.locator(".founder-card", { hasText: "Ada Lovelace" });
  await card.locator(".ant-select").click();
  await page.locator(".ant-select-dropdown:visible .ant-select-item-option", { hasText: "Relationship started" }).click();
  const moved = page.getByRole("region", { name: "Relationship started" });
  await expect(moved).toContainText("Ada Lovelace");
  await page.reload();
  await expect(moved).toContainText("Ada Lovelace");
});

test("a founder outside the network stays out of People, isn't added twice, and can be removed", async ({ page }) => {
  await register(page);
  await importConnections(page);
  await page.goto("/founders?tab=directory");
  const add = async (name: string, url: string) => {
    await page.getByRole("button", { name: "Add founder" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name", { exact: true }).fill(name);
    await dialog.getByLabel("Company", { exact: true }).fill("Difference Works");
    await dialog.getByLabel("LinkedIn profile").fill(url);
    await dialog.getByRole("button", { name: "Add", exact: true }).click();
  };
  await add("Charles Babbage", "https://www.linkedin.com/in/charles-babbage");
  await expect(page.getByRole("heading", { name: "Charles Babbage", level: 1 })).toBeVisible();
  const own = page.url();

  await page.goto("/founders?tab=directory");
  await add("C. Babbage", "https://www.linkedin.com/in/CHARLES-BABBAGE/");
  await page.getByRole("dialog").getByRole("link", { name: "Open" }).click();
  await expect(page).toHaveURL(own);

  await page.goto("/founders?tab=directory&connected=false");
  await expect(page.locator(".ant-table-tbody tr.ant-table-row")).toHaveCount(1);
  await page.goto("/connections");
  await expect(page.locator(".ant-table-tbody tr.ant-table-row")).toHaveCount(3);

  await page.goto(own);
  await page.getByRole("button", { name: "Remove", exact: true }).click();
  await page.locator(".ant-popover").getByRole("button", { name: "Remove" }).click();
  await expect(page).toHaveURL(/\/founders\?tab=directory$/);
  await expect(page.getByText("Charles Babbage")).toHaveCount(0);
});

test("settings are kept and people at a company to leave out disappear from the lists", async ({ page }) => {
  await register(page);
  await importConnections(page);
  await page.goto("/founders");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("What you can offer").fill("Python, FastAPI and AI agents that run in production.");
  await dialog.getByLabel("Companies to leave out").fill("Elsewhere");
  await page.keyboard.press("Enter");
  await dialog.getByLabel("Companies to leave out").fill("Analytical Engines");
  await page.keyboard.press("Enter");
  await save(page);
  await expect(page.getByText("Founder settings saved.")).toBeVisible();
  await page.goto("/founders?tab=directory");
  await expect(page.getByText("No founders match these filters.")).toBeVisible();
  await page.getByRole("button", { name: "More filters" }).click();
  const leftOut = page.getByRole("checkbox", { name: "Show people left out" });
  await leftOut.click(); // the choice lives in the address, so the box is ticked a moment after the click
  await expect(leftOut).toBeChecked();
  await expect(page.locator(".ant-table-tbody tr.ant-table-row")).toHaveCount(1);
});
