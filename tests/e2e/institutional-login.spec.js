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
  const code = ((hmac.readUInt32BE(offset) & 0x7fffffff) % 1000000).toString().padStart(6, "0");
  return code;
}

test("institution login page renders and rejects invalid credentials", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveTitle(/EduNexus/i);
  await page.fill("#email", "invalid@example.test");
  await page.fill("#password", "invalid-password");
  await page.click("#loginBtn");
  await expect(page.locator("#errorMsg")).toContainText(/Invalid|credentials|failed/i);
});

test("institution login page exposes responsive navigation shell", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.locator("body")).toBeVisible();
  await expect(page.locator("#email")).toBeVisible();
  await expect(page.locator("#password")).toBeVisible();
});

for (const role of ["manager", "admin", "teacher", "student", "librarian"]) {
  test(`${role} dashboard redirects unauthenticated browser to login`, async ({ page }) => {
    await page.goto(`/${role}/index.html`);
    await expect(page).toHaveURL(/\/(index\.html)?$/, { timeout: 10000 });
  });
}

for (const role of ["admin", "teacher", "student", "librarian"]) {
  test(`${role} valid institutional login reaches its dashboard and logout`, async ({ page }) => {
    await page.goto("/");
    await page.fill("#email", `${role}@root.test`);
    await page.fill("#password", "EduNexus-Role-Password-2026");
    await page.click("#loginBtn");
    await expect(page).toHaveURL(new RegExp(`/${role}/index\\.html`), { timeout: 10000 });
    await expect(page.locator("body")).toContainText(/Dashboard|System|Welcome|Profile|Student|Teacher|Admin/i);
    const authorizedApi = await page.evaluate(async (roleName) => {
      const token = localStorage.getItem("ed_access");
      const response = await fetch(`/${roleName}/dashboard`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      return { status: response.status, ok: response.ok };
    }, role);
    expect(authorizedApi.status).toBe(200);
    const unauthorized = await page.evaluate(async (roleName) => {
      const token = localStorage.getItem("ed_access");
      const forbiddenRole = roleName === "admin" ? "manager" : "admin";
      const response = await fetch(`/${forbiddenRole}/dashboard`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      return response.status;
    }, role);
    expect(unauthorized).toBe(403);
    const accessToken = await page.evaluate(() => localStorage.getItem("ed_access"));
    const logoutResponse = page.waitForResponse((response) =>
      response.url().endsWith("/auth/logout")
    );
    await page.click("#logoutBtn");
    const logout = await logoutResponse;
    expect(logout.status()).toBe(200);
    await expect(page).toHaveURL(/\/(index\.html)?$/, { timeout: 10000 });
    const postLogout = await page.request.get("/auth/me", {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    expect(postLogout.status()).toBe(401);
  });
}

test("manager valid login requires and accepts MFA", async ({ page }) => {
  await page.goto("/");
  await page.fill("#email", "manager@root.test");
  await page.fill("#password", "EduNexus-Role-Password-2026");
  await page.click("#loginBtn");
  await expect(page.locator("#mfaInputGroup")).toBeVisible();
  await page.fill("#totpCode", totp("JBSWY3DPEHPK3PXP"));
  await page.click("#loginBtn");
  await expect(page).toHaveURL(/\/manager\/index\.html/, { timeout: 10000 });
  await expect(page.locator("body")).toContainText(/Dashboard|System|Manager/i);
  const accessToken = await page.evaluate(() => localStorage.getItem("ed_access"));
  const logoutResponse = page.waitForResponse((response) =>
    response.url().endsWith("/auth/logout")
  );
  await page.click("#logoutBtn");
  const logout = await logoutResponse;
  expect(logout.status()).toBe(200);
  await expect(page).toHaveURL(/\/(index\.html)?$/, { timeout: 10000 });
  const postLogout = await page.request.get("/auth/me", {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  expect(postLogout.status()).toBe(401);
});
