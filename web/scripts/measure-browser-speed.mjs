// Time the ranking in a real browser and save results/web_speed_browser.json. Headless Chrome (or Edge) opens the
// website's dev server, loads the model from the site's own files (download, decompression and sessions) and ranks
// the default villa (the design and all its single changes) 20 times after 3 warm-up runs, as the site does: the
// same code, single-threaded (a page that is not cross-origin isolated, as on GitHub Pages, gets one thread).
// Usage: npm run dev, then in another terminal: node scripts/measure-browser-speed.mjs [siteUrl]
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { cpus, tmpdir } from "node:os";
import { join } from "node:path";

const site = process.argv[2] ?? "http://localhost:5173/";
const BROWSERS = [
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
];
const exe = BROWSERS.find((b) => existsSync(b));
if (!exe) throw new Error("No Chrome or Edge found");

const PORT = 9334;
const profile = mkdtempSync(join(tmpdir(), "hdl-speed-"));
const browser = spawn(exe, [
  "--headless=new",
  `--remote-debugging-port=${PORT}`,
  `--user-data-dir=${profile}`,
  "--no-first-run",
  "about:blank",
]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// In the page: load the model from the site and time the ranking (the modules the dev server serves).
const TIMING = `(async () => {
  const { loadFromSite } = await import("/src/domain/model.ts");
  const { analyse } = await import("/src/domain/rank.ts");
  const { defaults } = await import("/src/domain/design.ts");
  const t0 = performance.now();
  const model = await loadFromSite();
  const loadMs = performance.now() - t0;
  const design = defaults();
  for (let i = 0; i < 3; i++) await analyse(model, design);
  const ms = [];
  for (let i = 0; i < 20; i++) {
    const start = performance.now();
    await analyse(model, design);
    ms.push(performance.now() - start);
  }
  ms.sort((a, b) => a - b);
  const options = (await analyse(model, design)).options.length;
  return { median: (ms[9] + ms[10]) / 2, p90: ms[17], loadMs, options, isolated: crossOriginIsolated };
})()`;

try {
  let page;
  for (let i = 0; i < 50 && !page; i++) {
    await sleep(200);
    try {
      const targets = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
      page = targets.find((t) => t.type === "page");
    } catch {
      // the browser is still starting
    }
  }
  if (!page) throw new Error("The browser did not start");
  const version = (await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json()).Browser;
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = reject;
  });
  let id = 0;
  const pending = new Map();
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (pending.has(msg.id)) {
      pending.get(msg.id)(msg);
      pending.delete(msg.id);
    }
  };
  const send = (method, params = {}) =>
    new Promise((resolve) => {
      pending.set(++id, resolve);
      ws.send(JSON.stringify({ id, method, params }));
    });
  const evaluate = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (r.result?.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails));
    return r.result?.result?.value;
  };
  await send("Page.navigate", { url: site });
  for (let i = 0; i < 100 && (await evaluate("document.readyState")) !== "complete"; i++) await sleep(100);
  const t = await evaluate(TIMING);
  const round = (x) => Math.round(10 * x) / 10;
  const doc = {
    description:
      `Speed of ranking the default villa (the design and its ${t.options} single changes) in headless ${version.split("/")[0]} ` +
      "with the website's code, median and 90th percentile of 20 runs after 3 warm-up runs, single-threaded; the " +
      "model's loading time from the local dev server (fetching, decompressing and starting the sessions) " +
      "(web/scripts/measure-browser-speed.mjs)",
    rank_ms_median: round(t.median),
    rank_ms_p90: round(t.p90),
    load_ms: Math.round(t.loadMs),
    cross_origin_isolated: t.isolated,
    browser: version,
    cpu: cpus()[0]?.model.trim(),
    date: new Date().toISOString().slice(0, 10),
  };
  writeFileSync(new URL("../../results/web_speed_browser.json", import.meta.url), `${JSON.stringify(doc, null, 1)}\n`);
  console.log(JSON.stringify(doc, null, 1));
  ws.close();
} finally {
  browser.kill();
  await sleep(500);
  rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
}
