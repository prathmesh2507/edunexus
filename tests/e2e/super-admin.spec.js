const { test, expect } = require("@playwright/test");
const crypto = require("crypto");

function totp(secret) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const char of secret.toUpperCase()) {
    if (!alphabet.includes(char)) continue;
    bits += alphabet.indexOf(char).toString(2).padStart(5, "0");
  }
  const bytes = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) {
    bytes.push(parseInt(bits.slice(i, i + 8), 2));
  }
  const counter = Buffer.alloc(8);
  counter.writeUInt32BE(Math.floor(Date.now() / 30000), 4);
  const hmac = crypto.createHmac("sha1", Buffer.from(bytes)).update(counter).digest();
  const offset = hmac[hmac.length - 1] & 15;
  return ((hmac.readUInt32BE(offset) & 0x7fffffff) % 1000000).toString().padStart(6, "0");
}

const platformRoles = [
  ["SUPER_MANAGER", "super_manager"],
  ["OPERATIONS_MANAGER", "operations_manager"],
  ["LICENSE_MANAGER", "license_manager"],
  ["SUPPORT_MANAGER", "support_manager"],
  ["RELEASE_MANAGER", "release_manager"],
];

for (const [role, slug] of platformRoles) {
  test(`${role} valid platform login reaches dashboard and logout`, async ({ page }) => {
    await page.goto("http://127.0.0.1:5522/");
    await expect(page.getByText("Platform sign in")).toBeVisible();
    await page.fill('input[name="email"]', `${slug}@platform.test`);
    await page.fill('input[name="password"]', "SuperAdmin-Role-Password-2026");
    await page.fill('input[name="totp_code"]', totp("JBSWY3DPEHPK3PXP"));
    await page.click('button[type="submit"]');
    await expect(page.getByText("Platform overview")).toBeVisible({ timeout: 10000 });
    await expect(page.locator(".sidebar")).toContainText(role);

    await page.click("#logout");
    await expect(page.getByText("Platform sign in")).toBeVisible({ timeout: 10000 });
  });
}

test("Super Admin invalid platform login is rejected", async ({ page }) => {
  await page.goto("http://127.0.0.1:5522/");
  await page.fill('input[name="email"]', "invalid@platform.test");
  await page.fill('input[name="password"]', "invalid-password");
  await page.fill('input[name="totp_code"]', "000000");
  await page.click('button[type="submit"]');
  await expect(page.locator(".error")).toContainText(/Invalid|credentials|MFA/i);
});

test("non-Super platform roles cannot manage platform users", async ({ page }) => {
  const login = await page.request.post("http://127.0.0.1:5522/api/v1/auth/login", {
    data: {
      email: "operations_manager@platform.test",
      password: "SuperAdmin-Role-Password-2026",
      totp_code: totp("JBSWY3DPEHPK3PXP"),
    },
  });
  expect(login.status()).toBe(200);
  const payload = await login.json();
  const forbidden = await page.request.get("http://127.0.0.1:5522/api/v1/platform-users", {
    headers: { Authorization: `Bearer ${payload.access_token}` },
  });
  expect(forbidden.status()).toBe(403);
});

test("Super Manager browser creates an institution", async ({ page }) => {
  await page.goto("http://127.0.0.1:5522/");
  await page.fill('input[name="email"]', "super_manager@platform.test");
  await page.fill('input[name="password"]', "SuperAdmin-Role-Password-2026");
  await page.fill('input[name="totp_code"]', totp("JBSWY3DPEHPK3PXP"));
  await page.click('button[type="submit"]');
  await expect(page.getByText("Platform overview")).toBeVisible({ timeout: 10000 });
  await page.click('[data-nav="institutions"]');
  await expect(page.getByText("Institution registry")).toBeVisible({ timeout: 10000 });
  const form = page.locator('form[data-form="institution-create"]');
  const suffix = Date.now().toString().slice(-8);
  await form.locator('input[name="institution_code"]').fill(`BROWSER-${suffix}`);
  await form.locator('input[name="name"]').fill(`Browser Test College ${suffix}`);
  await form.locator('input[name="institution_type"]').fill("college");
  await form.locator('input[name="official_email"]').fill("browser-college@platform.test");
  await form.locator('button[type="submit"]').click();
  await expect(page.getByText(`Browser Test College ${suffix}`)).toBeVisible({ timeout: 10000 });
});
