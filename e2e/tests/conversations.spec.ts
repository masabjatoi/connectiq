import { expect, test } from "@playwright/test";

import { importConnections, register } from "./helpers";

const HEADERS = { "X-Requested-With": "ConnectIQ" };
const TODAY = "2026-12-24";

test("a logged message shows as a chat, and writing again needs a reason", async ({ page }) => {
  await register(page);
  await importConnections(page);
  const people = await (await page.request.get("/api/v1/contacts?q=Grace&page=1&page_size=5")).json();
  const grace = people.items[0].id;
  const logged = await page.request.post(`/api/v1/outreach/log?today=${TODAY}`, {
    headers: HEADERS,
    data: { contact_id: grace, channel: "linkedin", direction: "outbound", purpose: "networking", body: "Which compiler do you use?", occurred_at: "2026-12-20T10:00:00Z", response: "neutral" },
  });
  expect(logged.ok(), await logged.text()).toBe(true);

  await page.goto("/outreach");
  await page.getByRole("button", { name: /Grace Hopper/ }).click();
  await expect(page.locator(".thread-messages")).toContainText("Which compiler do you use?");
  await expect(page.getByText("You wrote last. Write again only if you have a real reason.")).toBeVisible();

  // The outreach never set a date by itself, and doesn't offer another message.
  await page.getByRole("link", { name: "Open the outreach" }).click();
  const drawer = page.locator(".ant-drawer");
  await expect(drawer.getByRole("button", { name: "I have a reason to write again" })).toBeVisible();
  await expect(drawer.getByRole("button", { name: /Draft/ })).toHaveCount(0);
  await drawer.getByRole("button", { name: "I have a reason to write again" }).click();
  await page.getByLabel("Your reason").fill("The Navy opened a role I'm asking about");
  await page.locator(".ant-modal").getByRole("button", { name: "Save" }).click();
  await expect(drawer.getByRole("button", { name: "Draft the message" })).toBeVisible();

  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto("/outreach");
  await page.getByRole("button", { name: /Grace Hopper/ }).click();
  await expect(page.locator(".thread-messages")).toBeVisible();
  await page.getByRole("button", { name: "Back to the list" }).click();
  await expect(page.getByRole("button", { name: /Grace Hopper/ })).toBeVisible();
});

test("the old follow-ups address opens the chats, and links to one outreach still open it", async ({ page }) => {
  await register(page);
  await page.goto("/follow-ups");
  await expect(page).toHaveURL(/\/outreach\?show=theirs/);
  await page.goto("/outreach?status=awaiting_approval");
  await expect(page).toHaveURL(/tab=outreach/);
});

test("a saved post is a card in the feed and can become an opportunity", async ({ page }) => {
  await register(page);
  const url = "https://www.linkedin.com/feed/update/urn:li:activity:7000000000000000001";
  const saved = await page.request.post("/api/v1/saved-items", { headers: HEADERS, data: { kind: "post", url, notes: "Ask about the team" } });
  expect(saved.ok(), await saved.text()).toBe(true);
  await page.goto("/saved-posts");
  const card = page.locator(".post-card");
  await expect(card).toContainText("Ask about the team");
  await expect(card.getByRole("link", { name: "Open on LinkedIn" })).toHaveAttribute("href", url);
  await card.getByRole("button", { name: "Track as opportunity" }).click();
  await page.getByLabel("Role or opportunity").fill("AI Engineer");
  await page.locator(".ant-modal").getByRole("button", { name: "Add" }).click();
  await expect(page).toHaveURL(/\/opportunities\?open=/);
  await page.goto("/saved-posts");
  await expect(card.getByRole("link", { name: "In Opportunities" })).toBeVisible();
});
