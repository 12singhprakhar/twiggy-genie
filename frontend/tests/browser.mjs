import { chromium } from "playwright";
import { createServer } from "vite";
import { randomUUID } from "node:crypto";
import assert from "node:assert/strict";
import { existsSync } from "node:fs";

if (process.env.TWIGGY_BROWSER_TEST !== "isolated")
  throw Error("Use the isolated pytest browser_check.py runner.");
const executablePath =
  process.env.CHROME_PATH ||
  [
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  ].find(existsSync);
const server = await createServer({
  server: { host: "127.0.0.1", port: 5187, strictPort: true },
  logLevel: "error",
});
const browser = await chromium.launch({ executablePath, headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 930 } });
page.setDefaultTimeout(45000);
const email = "browser-" + randomUUID() + "@example.com";
const password = randomUUID();
const errors = [];
page.on("pageerror", (e) => errors.push(e.name));
const button = (name) => page.getByRole("button", { name, exact: true });
const input = (name) => page.locator('input[name="' + name + '"]');
const click = async (name) => button(name).click();
const see = async (text) =>
  page.getByText(text, { exact: true }).first().waitFor();
const snap = (name) => page.screenshot({ path: "../.tmp/" + name + ".png" });
try {
  await server.listen();
  await page.addInitScript(() => {
    window.spoken = [];
    window.speechSynthesis.speak = (utterance) =>
      window.spoken.push(utterance.text);
    window.SpeechRecognition = class {
      start() {
        window.liveMic = this;
      }
      stop() {
        this.onend();
      }
      abort() {
        this.onend();
      }
    };
  });
  // Simulate an unavailable backend before allowing the real cross-origin check.
  const coldRequests = [];
  const observe = (request) => {
    if (request.url().startsWith(process.env.VITE_API_URL + "/"))
      coldRequests.push([request.method(), new URL(request.url()).pathname]);
  };
  page.on("request", observe);
  await page.route("**/ready", (route) =>
    route.fulfill({
      status: 503,
      headers: { "Access-Control-Allow-Origin": "http://127.0.0.1:5187" },
      json: { status: "starting" },
    }),
  );
  await page.goto("http://127.0.0.1:5187/orders");
  await page.getByText(/Waking up Twiggy/).waitFor();
  await page.unroute("**/ready");
  await button("Sign in").waitFor();
  page.off("request", observe);
  assert.ok(coldRequests.length >= 2);
  for (const request of coldRequests)
    assert.deepEqual(request, ["GET", "/ready"]);
  await page.evaluate(() => document.fonts.ready);
  await snap("signin");
  await page.getByRole("link", { name: "Create account" }).click();
  await input("email").fill(email);
  await input("password").fill(password);
  await page.selectOption("select[name=city]", "Bengaluru");
  await page.selectOption("select[name=diet]", "veg");
  await input("address").fill("12 Test Road");
  await page.locator("input[value=peanut]").check();
  await click("Create account");
  await see("Your cart is empty");
  await page.evaluate(() => document.fonts.ready);
  await snap("welcome");
  const draft = page.getByLabel("Message Genie");
  let sent = 0;
  page.on("request", (req) => {
    if (req.url().endsWith("/api/chat") && req.method() === "POST") sent++;
  });
  await click("Dictate");
  await click("Stop listening");
  await click("Dictate");
  await page.evaluate(() => window.liveMic.onerror({ error: "not-allowed" }));
  await page.getByText(/Microphone blocked/).waitFor();
  await click("Dictate");
  await page.evaluate(() => {
    window.liveMic.onresult({
      results: [[{ transcript: "Haan, order kar do." }]],
    });
    window.liveMic.onend();
  });
  assert.equal(await draft.inputValue(), "Haan, order kar do.");
  assert.equal(sent, 0);
  await click("Read aloud");
  await draft.fill("Mera order kahan tak pahucha?");
  await click("Send message");
  await see("Aapne abhi tak koi order nahi kiya.");
  assert.equal(sent, 1);
  await page.waitForFunction(() => window.spoken.length > 0);
  assert.deepEqual(await page.evaluate(() => window.spoken), [
    "Aapne abhi tak koi order nahi kiya.",
  ]);
  await click("Read aloud");
  await click("Sign out");
  await input("email").fill(email);
  await input("password").fill(password);
  await click("Sign in");
  await click("Bengaluru");
  await input("budget").fill("500");
  await click("Save profile");
  await see("Profile saved");
  await page.getByRole("link", { name: "Genie", exact: true }).click();
  await button("Track my order Track my latest order").click();
  await see("You have no orders yet.");
  await page.locator(".trace summary").click();
  await page
    .getByText(/list_orders/)
    .first()
    .waitFor();
  console.log("Account, profile and streamed conversation verified");
  await page.getByRole("link", { name: "Explore", exact: true }).click();
  await page.selectOption("select[name=open_only]", "true");
  await click("Search");
  await page.locator(".meal button:enabled").first().click();
  await button("Review order").first().waitFor({ state: "visible" });
  await page.locator(".qty button").last().click();
  await page
    .locator(".qty")
    .getByText("2", { exact: true })
    .or(page.locator(".qty").filter({ hasText: "2" }))
    .first()
    .waitFor();
  await page.locator(".meal").first().waitFor();
  await snap("explore");
  await click("Review order");
  await page.locator("#approval").waitFor();
  await snap("review");
  await click("Reject");
  await page.getByText(/No order placed/).waitFor();
  for (let n = 3; n <= 6; n++) {
    await page.locator(".qty button").last().click();
    await page
      .locator(".qty")
      .filter({ hasText: String(n) })
      .waitFor();
  }
  await click("Review order");
  const high = (await page.locator("#approval .primary").innerText()).includes(
    "Continue",
  );
  await page.locator("#approval .primary").click();
  assert.ok(high, "Six seeded portions should require the second approval");
  if (high) {
    await page.getByText("Confirm high-value order").waitFor();
    assert.equal(await page.locator(".orderLink").count(), 0);
    await page.locator("#approval .primary").click();
  }
  await page.locator(".orderLink").first().click();
  await see("Order tracking");
  await clickAfterDialog("Cancel order");
  await page.locator("h2").filter({ hasText: "Cancelled" }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await click("Open navigation");
  await click("New chat");
  await page.locator(".welcome").waitFor();
  await snap("mobile");
  await click("Open cart");
  await see("Your cart is empty");
  await click("Close cart");
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  assert.deepEqual(errors, []);
  console.log(
    "Live cart edits, preview, rejection, confirmation, tracking, cancellation and mobile navigation verified",
  );
} catch (e) {
  await snap("failed").catch(() => {});
  console.error(
    "Browser failure at",
    new URL(page.url()).pathname,
    await page.locator("[role=alert]").allTextContents(),
    errors,
  );
  throw e;
} finally {
  await browser.close();
  await server.close();
}
async function clickAfterDialog(name) {
  page.once("dialog", (d) => d.accept());
  await click(name);
}
