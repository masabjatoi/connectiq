import { expect, test, type Page } from "@playwright/test";

import { register } from "./helpers";

const HEADERS = { "X-Requested-With": "ConnectIQ" };
const addTask = (page: Page, title: string) =>
  page.request.post("/api/v1/activities?today=2026-12-24", { headers: HEADERS, data: { kind: "task", title, due_on: "2020-01-01" } });

test("a change made while a page is still loading shows up", async ({ page }) => {
  await register(page);
  // The server answers the first load before the change, but the answer reaches the page after it.
  let arrive = () => {};
  const held = new Promise<void>((done) => (arrive = done));
  let loads = 0;
  await page.route("**/api/v1/work?*", async (route) => {
    const first = ++loads === 1;
    const response = await route.fetch();
    if (first) await held;
    await route.fulfill({ response });
  });
  const connected = page.waitForResponse((r) => r.url().includes("/events/stream"));
  await page.goto("/?tab=tasks");
  await connected;
  await expect.poll(() => loads).toBe(1);
  await page.evaluate(async () => {
    const me = (await (await fetch("/api/v1/auth/me")).json()) as { id: string };
    new BroadcastChannel(`connectiq-changes-${me.id}`).onmessage = ({ data }) => {
      if (data.event) document.body.dataset.heard = "yes";
    };
  });
  await addTask(page, "Added while loading");
  await expect(page.locator("body")).toHaveAttribute("data-heard", "yes", { timeout: 20_000 });
  arrive();
  await expect(page.getByText("Added while loading").first()).toBeVisible();
});

test("moving between pages keeps the live connection", async ({ page }) => {
  let streams = 0;
  page.on("request", (r) => {
    if (r.url().includes("/events/stream")) streams += 1;
  });
  await register(page);
  await expect.poll(() => streams).toBe(1);
  for (const name of ["People", "Saved", "Opportunities", "Today"]) {
    await page.getByRole("menuitem", { name }).click();
    await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
  }
  expect(streams).toBe(1);
});

test("many tabs share one live connection, and another tab takes over when it closes", async ({ context, page }) => {
  let streams = 0;
  context.on("request", (r) => {
    if (r.url().includes("/events/stream")) streams += 1;
  });
  await register(page); // the first tab, so it holds the connection
  const tabs: Page[] = [];
  for (let i = 0; i < 8; i++) {
    // A browser allows six connections to a site: with one per tab, the seventh would never load.
    const tab = await context.newPage();
    await tab.goto("/?tab=tasks", { timeout: 20_000 });
    await expect(tab.getByRole("heading", { level: 1 })).toBeVisible();
    tabs.push(tab);
  }
  expect(streams).toBe(1);

  await addTask(page, "Seen in every tab");
  // Chrome slows hidden tabs, so on a busy computer the last one can take over half a minute. None may miss it.
  for (const tab of tabs) await expect(tab.getByText("Seen in every tab").first()).toBeVisible({ timeout: 60_000 });

  await page.close();
  await expect.poll(() => streams).toBe(2);
  await addTask(tabs[0]!, "After the first tab closed");
  for (const tab of tabs) await expect(tab.getByText("After the first tab closed").first()).toBeVisible({ timeout: 60_000 });
});
