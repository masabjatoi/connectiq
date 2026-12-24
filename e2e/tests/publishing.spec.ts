import { expect, test } from "@playwright/test";

import { approvedPost, connectLinkedIn, nextPostWill, postsOnFakeLinkedIn, register } from "./helpers";

// The stand-in's "answer the next post like this" is shared, so these run one after another.
test.describe.configure({ mode: "serial" });

test("write, edit and approve a post, then publish it and see it confirmed without reloading", async ({ page, request }) => {
  const text = `Better text ${Date.now()}`; // the stand-in keeps posts of earlier runs when the copy is reused
  await register(page);
  await connectLinkedIn(page);
  await page.goto("/content");
  await page.getByRole("button", { name: "New post" }).click();
  const editor = page.locator(".ant-drawer-content");
  await editor.getByLabel("Topic or working title").fill("My first post");
  await editor.locator("textarea").first().fill("First text");
  await editor.getByRole("button", { name: "Create post" }).click();
  await expect(page.getByText("Post created")).toBeVisible();

  await editor.getByRole("tab", { name: "Publish" }).click();
  await expect(editor.getByText(/Only approved posts are sent/)).toBeVisible();

  await editor.getByRole("tab", { name: "Write" }).click();
  await editor.locator("textarea").first().fill(text);
  await editor.locator(".ant-form-item", { hasText: "Status" }).locator(".ant-select-selector").click();
  await page.locator(".ant-select-item-option", { hasText: "Approved" }).click();
  await editor.getByPlaceholder("Not scheduled").click();
  await page.locator(".ant-picker-now-btn, .ant-picker-today-btn").first().click();
  // Ant Design leaves "loading" in the name if the tab changes while the spinner fades out.
  await editor.getByRole("button", { name: /^(loading )?Save$/ }).click();
  await expect(page.locator(".ant-message").getByText("Saved", { exact: true })).toBeVisible();

  await editor.getByRole("tab", { name: "Publish" }).click();
  await editor.getByRole("button", { name: "Publish now" }).click();
  await page.locator(".ant-popconfirm").getByRole("button", { name: "Publish now" }).click();
  await expect(page.getByText("Published on LinkedIn")).toBeVisible({ timeout: 75_000 }); // pushed by the server
  await expect(editor.getByRole("link", { name: "See it on LinkedIn" })).toBeVisible();
  expect((await postsOnFakeLinkedIn(request)).filter((p) => p.commentary === text)).toHaveLength(1);
});

test("a refused post shows why and can be tried again", async ({ page, request }) => {
  await register(page);
  await connectLinkedIn(page);
  const id = await approvedPost(page, "Refused");
  await nextPostWill(request, "fail");
  await page.goto(`/content?open=${id}`);
  await page.getByRole("tab", { name: "Publish" }).click();
  await page.getByRole("button", { name: "Publish now" }).click();
  await page.locator(".ant-popconfirm").getByRole("button", { name: "Publish now" }).click();
  await expect(page.getByText("A post wasn't published")).toBeVisible({ timeout: 75_000 });
  await expect(page.getByText("Content is a duplicate of a recent post").first()).toBeVisible();
  await page.locator(".ant-drawer-content").getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("link", { name: "See it on LinkedIn" })).toBeVisible({ timeout: 75_000 });
});

test("an unconfirmed post is never sent again until you've checked", async ({ page, request }) => {
  await register(page);
  await connectLinkedIn(page);
  const id = await approvedPost(page, "Unclear", "Only once, please");
  await nextPostWill(request, "hang");
  await page.goto(`/content?open=${id}`);
  await page.getByRole("tab", { name: "Publish" }).click();
  await page.getByRole("button", { name: "Publish now" }).click();
  await page.locator(".ant-popconfirm").getByRole("button", { name: "Publish now" }).click();
  await expect(page.getByText("Is this post on your LinkedIn profile?")).toBeVisible({ timeout: 75_000 });
  await expect(page.getByRole("button", { name: "Publish now" })).toHaveCount(0);
  await page.getByRole("button", { name: "Yes, it's there" }).click();
  await expect(page.locator(".ant-drawer-content").getByText("Published", { exact: true }).first()).toBeVisible();
  expect((await postsOnFakeLinkedIn(request)).filter((p) => p.commentary === "Only once, please")).toHaveLength(0);
});

test("disconnecting LinkedIn cancels what was scheduled", async ({ page }) => {
  await register(page);
  await connectLinkedIn(page);
  const id = await approvedPost(page, "For later");
  const at = new Date(Date.now() + 86_400_000).toISOString();
  const r = await page.request.post(`/api/v1/content/posts/${id}/publications`, { headers: { "X-Requested-With": "ConnectIQ" }, data: { scheduled_for: at } });
  expect(r.status()).toBe(201);
  await page.goto("/integrations");
  await expect(page.getByText("Scheduled", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Disconnect", exact: true }).first().click();
  await page.locator(".ant-popconfirm").getByRole("button", { name: "Disconnect" }).click();
  await expect(page.getByText("Cancelled", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Connect LinkedIn" })).toBeVisible();
});
