// Run from the repository root with Playwright available to Node.js.
const { chromium } = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");

async function check() {
  const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL || "msedge" });
  try {
    const results = [];
    for (const width of [360, 768, 1280]) {
      const page = await browser.newPage({ viewport: { width, height: 800 } });
      const requests = [];
      page.on("request", r => requests.push(new URL(r.url()).origin));
      const response = await page.goto("http://127.0.0.1:8000/", { waitUntil: "networkidle" });
      assert.equal(response.status(), 200);
      assert.equal(await page.locator("h1").innerText(), "Система обмена учебными проектами");
      for (const selector of ["h1", "main p", 'a[href="/login/"]']) {
        assert(await page.locator(selector).isVisible(), selector);
      }
      const data = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        resources: [...performance.getEntriesByType("navigation"), ...performance.getEntriesByType("resource")]
          .map(e => ({ path: new URL(e.name).pathname, local: new URL(e.name).origin === location.origin,
            bytes: e.encodedBodySize }))
      }));
      assert(data.scrollWidth <= width);
      assert(requests.every(origin => origin === "http://127.0.0.1:8000"));
      assert(data.resources.every(r => r.local));
      assert(data.resources.some(r => r.path === "/static/web/site.css" && r.bytes > 0));
      const total = data.resources.reduce((sum, r) => sum + r.bytes, 0);
      assert(total > 0 && total <= 300000);
      results.push({ width, status: response.status(), visible: true, total, ...data });
      console.log(width, response.status(), data.scrollWidth, total);
      await page.close();
    }
    const report = { date: new Date().toISOString(), browser: browser.version(), results };
    fs.writeFileSync("docs/start-page-check.json", JSON.stringify(report, null, 2) + "\n");
  } finally {
    await browser.close();
  }
}
check().catch(error => { console.error(error); process.exitCode = 1; });
