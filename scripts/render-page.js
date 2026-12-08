// Render a frontend page as a logged-in user and print its HTML.
// Usage (inside zenika/alpine-chrome:*-with-puppeteer): node render-page.js <url> <sessionid>
const puppeteer = require("puppeteer");

const [url, session] = process.argv.slice(2);

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-gpu"] });
  try {
    const page = await browser.newPage();
    if (session) await page.setCookie({ name: "sessionid", value: session, url });
    await page.goto(url, { waitUntil: "networkidle0", timeout: 30000 });
    await new Promise((resolve) => setTimeout(resolve, 1000));
    process.stdout.write(await page.content());
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
