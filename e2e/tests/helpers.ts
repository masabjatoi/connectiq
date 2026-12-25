import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const PASSWORD = "e2e-Password-123!";
const FAKE = "http://localhost:8099";

export const CONNECTIONS = [
  "First Name,Last Name,URL,Email Address,Company,Position,Connected On",
  "Ada,Lovelace,https://www.linkedin.com/in/ada-lovelace,ada@example.com,Analytical Engines,Co-Founder & CEO,02 Dec 2026",
  "Grace,Hopper,https://www.linkedin.com/in/grace-hopper,,Navy,Talent Acquisition Specialist,15 Jan 2025",
  "Alan,Turing,https://www.linkedin.com/in/alan-turing,,Bletchley,Senior Software Engineer,01 Mar 2024",
  "Ada,Lovelace,https://www.linkedin.com/in/ADA-LOVELACE/,,Elsewhere,Founder,03 Dec 2026", // the same person again
].join("\n");

/** Every test has its own account, so tests can run side by side. */
export async function register(page: Page): Promise<string> {
  const email = `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.test`;
  await page.goto("/");
  await page.getByText("Create account").first().click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.locator('button[type="submit"]').click();
  await expect(page.getByRole("heading", { name: "Today", level: 1 })).toBeVisible();
  return email;
}

export async function importConnections(page: Page, name = "Connections.csv", extra = ""): Promise<void> {
  await page.goto("/settings?tab=imports&import=csv");
  await page.locator('input[type="file"][accept=".csv"]').setInputFiles({ name, mimeType: "text/csv", buffer: Buffer.from(`${CONNECTIONS}\n${extra}`) });
  await page.getByRole("button", { name: "Process file" }).click();
  await expect(page.getByText(/connections from \d+ rows/)).toBeVisible({ timeout: 30_000 });
}

export async function connectLinkedIn(page: Page): Promise<void> {
  await page.goto("/integrations");
  await page.getByRole("button", { name: "Connect LinkedIn" }).click();
  await expect(page.getByText("LinkedIn is connected")).toBeVisible();
}

const HEADERS = { "X-Requested-With": "ConnectIQ" };

/** Setup that isn't what the test is about goes through the API, signed in as the page's own user. */
export async function approvedPost(page: Page, title: string, body = `Text of ${title}`): Promise<string> {
  const day = new Date(Date.now() + 86_400_000).toISOString().slice(0, 10);
  const r = await page.request.post("/api/v1/content/posts", { headers: HEADERS, data: { title, body, status: "approved", planned_for: day } });
  expect(r.status(), await r.text()).toBe(201);
  return (await r.json()).id;
}

export const nextPostWill = (request: APIRequestContext, next: "fail" | "hang" | "limit") => request.post(`${FAKE}/control`, { data: { next } });
export const postsOnFakeLinkedIn = async (request: APIRequestContext): Promise<{ commentary: string }[]> => (await request.get(`${FAKE}/posts`)).json();
