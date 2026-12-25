import { crc32 } from "node:zlib";

import { expect, test, type Page } from "@playwright/test";

import { CONNECTIONS, PASSWORD, register } from "./helpers";

const MAILS = "http://localhost:8098/mails";

/** The link in the newest email to this address whose subject has these words. */
async function linkIn(page: Page, email: string, subject: string): Promise<string> {
  let link = "";
  await expect
    .poll(
      async () => {
        const mails: { text: string }[] = await (await page.request.get(MAILS, { params: { to: email } })).json();
        link = mails.filter((m) => m.text.includes(subject)).at(-1)?.text.match(/http\S+#token=\S+/)?.[0] ?? "";
        return link;
      },
      { timeout: 20_000 },
    )
    .not.toBe("");
  return link;
}

/** A ZIP with one uncompressed file, as small as the format allows. */
function zip(name: string, text: string): Buffer {
  const [file, data] = [Buffer.from(name), Buffer.from(text)];
  const common = Buffer.alloc(26);
  common.writeUInt16LE(20, 0);
  common.writeUInt32LE(crc32(data), 10);
  common.writeUInt32LE(data.length, 14);
  common.writeUInt32LE(data.length, 18);
  common.writeUInt16LE(file.length, 22);
  const local = Buffer.concat([Buffer.from("PK\x03\x04"), common, file, data]);
  const central = Buffer.concat([Buffer.from("PK\x01\x02"), Buffer.from([20, 0]), common, Buffer.alloc(14), file]);
  const end = Buffer.alloc(18);
  end.writeUInt16LE(1, 4);
  end.writeUInt16LE(1, 6);
  end.writeUInt32LE(central.length, 8);
  end.writeUInt32LE(local.length, 12);
  return Buffer.concat([local, central, Buffer.from("PK\x05\x06"), end]);
}

test("confirm an email address with the emailed link, once", async ({ page }) => {
  const email = await register(page);
  const notice = page.getByText("Confirm your email address");
  await expect(notice).toBeVisible();
  const link = await linkIn(page, email, "Confirm your email");
  await page.goto(link);
  await page.getByRole("button", { name: "Confirm my email" }).click();
  await expect(page.getByRole("heading", { name: "Your email is confirmed" })).toBeVisible();
  expect(page.url()).not.toContain("token");
  await page.getByRole("button", { name: "Go to ConnectIQ" }).click();
  await expect(page.getByRole("heading", { name: "Today", level: 1 })).toBeVisible();
  await expect(notice).toHaveCount(0);

  await page.goto("/settings?tab=account");
  await expect(page.getByText("Confirmed", { exact: true })).toBeVisible();
  await page.goto(link);
  await page.getByRole("button", { name: "Confirm my email" }).click();
  await expect(page.getByText("This link has expired or was already used.")).toBeVisible();
});

test("forgot the password: choose a new one from the email", async ({ page, browser }) => {
  const email = await register(page);
  const other = await (await browser.newContext()).newPage();
  await other.goto("/");
  await other.getByRole("button", { name: "Forgot your password?" }).click();
  await other.getByLabel("Email").fill(email);
  await other.getByRole("button", { name: "Send the link" }).click();
  await expect(other.getByRole("heading", { name: "Check your email" })).toBeVisible();

  await other.goto(await linkIn(other, email, "Choose a new ConnectIQ password"));
  await other.getByLabel("New password").fill("another-Password-456!");
  await other.getByLabel("The same password again").fill("something else entirely");
  await other.getByRole("button", { name: "Save and sign in" }).click();
  await expect(other.getByText("The two don't match.")).toBeVisible();
  await other.getByLabel("The same password again").fill("another-Password-456!");
  await other.getByRole("button", { name: "Save and sign in" }).click();
  await expect(other.getByRole("heading", { name: "Today", level: 1 })).toBeVisible();

  // The first browser is signed out, and the old password is gone.
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("That email and password don't match an account.")).toBeVisible();
  await other.context().close();
});

test("a made-up address doesn't get around the sign-in limit", async ({ page }) => {
  const email = `e2e-limit-${Date.now()}@example.test`;
  const statuses: number[] = [];
  for (let i = 0; i < 15; i++) {
    const r = await page.request.post("/api/v1/auth/login", {
      headers: { "X-Requested-With": "ConnectIQ", "X-Forwarded-For": `203.0.113.${i}` },
      data: { email, password: "not-the-password" },
    });
    statuses.push(r.status());
  }
  expect(statuses[0]).toBe(401);
  expect(statuses.at(-1)).toBe(429);
});

test("the setup guide leads from an empty account to a finished one", async ({ page }) => {
  await register(page);
  await expect(page.getByText("0 of 5 done")).toBeVisible();
  await expect(page.getByRole("link", { name: "Open LinkedIn's data page" })).toHaveAttribute("href", /linkedin\.com/);
  await page.getByRole("button", { name: "I have the file" }).click();
  await page.locator('input[type="file"][accept*=".zip"]').setInputFiles({ name: "export.zip", mimeType: "application/zip", buffer: zip("Connections.csv", CONNECTIONS) });
  await page.getByRole("button", { name: "Apply" }).click();

  // The people arrive by themselves, and Today says what's next.
  await expect(page.getByText("Your people are in")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("link", { name: "Continue setup" }).click();
  await expect(page.getByText("2 of 5 done")).toBeVisible();
  await expect(page.getByText("0 of your 3 people have a country so far", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Do this later" }).click();
  await expect(page.getByText("Not available on this ConnectIQ yet")).toBeVisible(); // no AI provider in the tests
  await page.getByRole("button", { name: "Upload the file" }).click(); // go back to an earlier step
  await expect(page.locator('input[type="file"][accept*=".zip"]')).toHaveCount(1);

  await page.getByRole("button", { name: "Finish setup" }).click();
  await expect(page.getByRole("heading", { name: "Today", level: 1 })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Due today and overdue")).toBeVisible();
  await expect(page.getByText("Your people are in")).toHaveCount(0);

  await page.getByRole("button", { name: "Account and settings" }).click();
  await page.getByText("Setup guide").click();
  await expect(page.getByText("2 of 5 done")).toBeVisible();
});

test("skipping the setup leaves the plain import page", async ({ page }) => {
  await register(page);
  await page.getByRole("button", { name: "Skip setup" }).click();
  await expect(page.getByText("Start by importing your LinkedIn data")).toBeVisible();
  await page.reload();
  await expect(page.getByText("Start by importing your LinkedIn data")).toBeVisible();
});

test("delete the account: the password is needed, and the address is free again", async ({ page }) => {
  const email = await register(page);
  await page.goto("/settings?tab=account");
  await page.getByRole("button", { name: "Delete my account" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Your password, to confirm").fill("not my password");
  await dialog.getByRole("button", { name: "Delete everything" }).click();
  await expect(dialog.getByText("That password isn't right.")).toBeVisible();
  await dialog.getByLabel("Your password, to confirm").fill(PASSWORD);
  await dialog.getByRole("button", { name: "Delete everything" }).click();
  await expect(page.getByText("Your account is closed and its data is being deleted.")).toBeVisible();

  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("That email and password don't match an account.")).toBeVisible();
  // Once the worker has deleted it, the same address can start again, empty.
  const again = () => page.request.post("/api/v1/auth/register", { headers: { "X-Requested-With": "ConnectIQ" }, data: { email, password: PASSWORD } });
  await expect.poll(async () => (await again()).status(), { timeout: 20_000 }).toBe(201);
});
