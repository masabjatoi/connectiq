import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium, expect, test as base, type BrowserContext, type Page } from "@playwright/test";

import { importConnections, register } from "./helpers";

const EXTENSION = fileURLToPath(new URL("../../extension/dist-e2e", import.meta.url));

/** A fresh browser profile with the extension installed, as "Load unpacked" does. */
const test = base.extend<{ context: BrowserContext; ext: string }>({
  // eslint-disable-next-line no-empty-pattern
  context: async ({}, use) => {
    const profile = mkdtempSync(join(tmpdir(), "connectiq-e2e-"));
    const context = await chromium.launchPersistentContext(profile, {
      channel: "chromium",
      baseURL: "http://localhost:8090",
      args: [`--disable-extensions-except=${EXTENSION}`, `--load-extension=${EXTENSION}`],
    });
    await use(context);
    await context.close();
    rmSync(profile, { recursive: true, force: true });
  },
  ext: async ({ context }, use) => {
    const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
    const origin = `chrome-extension://${new URL(worker.url()).host}`;
    // On install it opens its settings by itself; let that finish so it doesn't take over a tab the test uses.
    await expect.poll(() => context.pages().some((p) => p.url() === `${origin}/options.html`)).toBe(true);
    await use(origin);
  },
});

async function pair(context: BrowserContext, ext: string): Promise<{ settings: Page; app: Page }> {
  const settings = await context.newPage();
  await settings.goto(`${ext}/options.html`);
  await settings.getByRole("button", { name: "Connect", exact: true }).click();
  const code = (await settings.locator("#code").textContent())!;
  const [app] = await Promise.all([context.waitForEvent("page"), settings.getByRole("button", { name: "Open the approval page" }).click()]);
  await app.getByLabel("Code shown in the extension").fill("BBBB-BBBB");
  await app.getByRole("button", { name: "Approve" }).click();
  await expect(app.getByText(/doesn't match/)).toBeVisible();
  await app.getByLabel("Code shown in the extension").fill(code);
  await app.getByRole("button", { name: "Approve" }).click();
  await expect(settings.getByRole("heading", { name: "Connected" })).toBeVisible();
  return { settings, app };
}

test("installs, opens its settings, pairs with the code, and disconnects from either side", async ({ context, ext }) => {
  const page = await context.newPage();
  await register(page);
  const { settings, app } = await pair(context, ext);
  await app.goto("/integrations");
  await expect(app.getByText(/Chrome on/)).toBeVisible();

  // Disconnected in ConnectIQ: the extension notices and says so, then pairs again.
  await app.locator(".ant-list-item").getByRole("button", { name: "Disconnect" }).click();
  await app.locator(".ant-popconfirm").getByRole("button", { name: "Disconnect" }).click();
  await expect(app.getByText(/No browser is connected/)).toBeVisible();
  await settings.reload();
  await expect(settings.getByText("This browser was disconnected in ConnectIQ.", { exact: false })).toBeVisible();
  const again = await pair(context, ext);

  // Disconnected in the extension: ConnectIQ's list is empty again.
  await again.settings.getByRole("button", { name: "Disconnect this browser" }).click();
  await expect(again.settings.getByRole("heading", { name: "Connect to ConnectIQ" })).toBeVisible();
  await app.bringToFront(); // Chrome slows hidden tabs to several seconds a page
  await app.reload();
  await expect(app.getByText(/No browser is connected/)).toBeVisible();
});

test("finds a person, adds a note, and stays paired while ConnectIQ is unreachable", async ({ context, ext }) => {
  const page = await context.newPage();
  await register(page);
  await importConnections(page);
  const { settings } = await pair(context, ext);

  // The toolbar popup can't be opened by a test, so its page asks the background worker the same questions.
  const ask = (message: unknown) => settings.evaluate((m) => (globalThis as any).chrome.runtime.sendMessage(m), message);
  const found = await ask({ type: "lookup", url: "https://www.linkedin.com/in/grace-hopper/?trk=x" });
  expect(found).toMatchObject({ ok: true, value: { found: true, contact: { name: "Grace Hopper", company: "Navy" } } });
  expect(await ask({ type: "note", contactId: found.value.contact.id, text: "Met at the reunion" })).toMatchObject({ ok: true });
  expect(await ask({ type: "lookup", url: "https://www.linkedin.com/in/nobody" })).toEqual({ ok: true, value: { found: false } });
  expect(await ask({ type: "save", url: "https://www.linkedin.com/posts/someone_a-activity-1", notes: "" })).toMatchObject({ ok: true });
  await page.bringToFront();
  await page.goto("/saved-posts");
  await expect(page.locator('a[href*="someone_a-activity-1"]').first()).toBeVisible();

  await context.route("**/api/v1/extension/**", (route) => route.abort());
  await settings.reload();
  await expect(settings.getByRole("heading", { name: "ConnectIQ isn't answering" })).toBeVisible();
  await context.unroute("**/api/v1/extension/**");
  await settings.getByRole("button", { name: "Check again" }).click();
  await expect(settings.getByRole("heading", { name: "Connected" })).toBeVisible();
});

test("the popup opens and never runs on other pages", async ({ context, ext }) => {
  const popup = await context.newPage();
  await popup.goto(`${ext}/popup.html`);
  await expect(popup.getByRole("heading", { name: "Connect to ConnectIQ" })).toBeVisible();
  const granted = await popup.evaluate(() => (globalThis as any).chrome.permissions.getAll());
  expect(granted.origins).toEqual(["http://localhost:8090/*"]);
  expect(granted.permissions.sort()).toEqual(["activeTab", "alarms", "notifications", "storage"]);
});
