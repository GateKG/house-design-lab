// Smoke test of the built site in a real browser (CI runs it after npm run build). Vite's preview server serves dist/
// on a free port, headless Chrome opens it over the DevTools protocol (as scripts/measure-browser-speed.mjs does) and,
// once the page has loaded the real ONNX model, the page must show the default villa's yearly heat, the six heat
// elements and its 20 ranked changes. Usage: npm run build, then npm run smoke:site
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { preview } from "vite";

const web = fileURLToPath(new URL("..", import.meta.url));
const dist = join(web, "dist");
const ELEMENTS = 6; // windows, walls, roof, ground, outside air, people and appliances
const CHANGES = 20; // the default villa's single changes (the API's smoke test in .github/workflows/ci.yml expects 20)
const MODEL_WAIT_S = 60;
const BROWSERS = [
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fail = (message) => {
  throw new Error(message);
};

/** A port nothing listens on, for Chrome's DevTools. */
const freePort = () =>
  new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address();
      probe.close(() => resolve(port));
    });
  });

/** Runs in the page: whether the results show yet, or the error the page shows instead. */
function pageState() {
  return {
    error: document.querySelector(".results .error")?.textContent,
    ready: Boolean(document.getElementById("summary-title")),
  };
}

/** Runs in the page: what it shows for the villa, with every list of changes opened. */
async function readPage() {
  const section = (titleId) => document.getElementById(titleId)?.closest("section");
  const heat = section("summary-title")?.innerText.match(/Heat your AC removes in a year\s+(\d[\d,]*(?:\.\d+)?) kWh/);
  const legend = [...(section("where-title")?.querySelectorAll(".legend li") ?? [])];
  const changes = section("changes-title");
  for (const button of changes?.querySelectorAll('button[aria-expanded="false"]') ?? []) button.click();
  await new Promise((r) => setTimeout(r, 300)); // React shows the opened lists
  return {
    heat: heat?.[1] ?? null,
    elements: legend.map((li) => li.innerText.replace(/\s+/g, " ").trim()),
    tryIt: [...(changes?.querySelectorAll("button") ?? [])].filter((b) => b.textContent.trim() === "Try it").length,
    fetched: performance.getEntriesByType("resource").map((e) => new URL(e.name).pathname.split("/").pop()),
  };
}

const started = Date.now();
const pageErrors = [];
let server;
let browser;
let ws;
let profile;
try {
  if (!existsSync(join(dist, "index.html"))) fail("no built site in web/dist: run npm run build first");
  const info = JSON.parse(readFileSync(join(dist, "model", "inputs.json"), "utf-8"));
  const modelFiles = [...info.elements, ...(info.peak ? [info.peak] : [])].map((e) => `${e}.onnx.gz`);
  const exe = BROWSERS.find((b) => existsSync(b)) ?? fail(`no Chrome found (looked for ${BROWSERS.join(", ")})`);

  server = await preview({ root: web, logLevel: "warn", preview: { host: "127.0.0.1", port: 0, strictPort: true } });
  const site = `http://127.0.0.1:${server.httpServer.address().port}/`;

  const port = await freePort();
  profile = mkdtempSync(join(tmpdir(), "hdl-smoke-"));
  const flags = [
    "--headless=new",
    `--remote-debugging-port=${port}`,
    `--user-data-dir=${profile}`,
    "--no-first-run",
    "--no-default-browser-check",
    // CI's Linux runners may not allow Chrome's sandbox; the browser only opens this local build
    ...(process.platform === "linux" ? ["--no-sandbox"] : []),
    "about:blank",
  ];
  browser = spawn(exe, flags, { stdio: ["ignore", "ignore", "pipe"] });
  let browserLog = "";
  let browserError;
  browser.stderr.on("data", (chunk) => {
    browserLog = (browserLog + chunk).slice(-2000);
  });
  browser.on("error", (e) => {
    browserError = e;
  });

  let target;
  for (let i = 0; i < 100 && !target; i++) {
    if (browserError || browser.exitCode !== null) {
      fail(`Chrome did not start (${browserError?.message ?? `exit code ${browser.exitCode}`}): ${browserLog.trim()}`);
    }
    await sleep(200);
    try {
      target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page");
    } catch {
      // the browser is still starting
    }
  }
  if (!target) fail(`Chrome did not open its DevTools port within 20 s: ${browserLog.trim()}`);
  const version = (await (await fetch(`http://127.0.0.1:${port}/json/version`)).json()).Browser;

  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = () => reject(new Error("could not connect to Chrome's DevTools"));
  });
  let id = 0;
  const pending = new Map();
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (pending.has(msg.id)) {
      pending.get(msg.id)(msg);
      pending.delete(msg.id);
    } else if (msg.method === "Runtime.exceptionThrown") {
      const d = msg.params.exceptionDetails;
      pageErrors.push(d.exception?.description ?? d.text);
    } else if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") {
      pageErrors.push(msg.params.args.map((a) => a.value ?? a.description).join(" "));
    }
  };
  const send = (method, params = {}) =>
    new Promise((resolve, reject) => {
      const n = ++id;
      const timer = setTimeout(() => {
        pending.delete(n);
        reject(new Error(`Chrome did not answer ${method} within 30 s`));
      }, 30_000);
      pending.set(n, (msg) => {
        clearTimeout(timer);
        if (msg.error) reject(new Error(`${method}: ${msg.error.message}`));
        else resolve(msg.result);
      });
      ws.send(JSON.stringify({ id: n, method, params }));
    });
  const evaluate = async (fn) => {
    const r = await send("Runtime.evaluate", { expression: `(${fn})()`, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) fail(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
    return r.result.value;
  };

  await send("Runtime.enable");
  const nav = await send("Page.navigate", { url: `${site}#details` });
  if (nav.errorText) fail(`Chrome could not open ${site}: ${nav.errorText}`);

  // the results appear once the page has fetched the model, started its ONNX sessions and ranked the villa
  const end = Date.now() + MODEL_WAIT_S * 1000;
  let state = {};
  while (Date.now() < end && !state.ready && !state.error) {
    await sleep(250);
    state = await evaluate(pageState).catch(() => ({})); // the page may still be navigating
  }
  if (state.error) fail(`the page could not load the model: ${state.error}`);
  if (!state.ready) fail(`the page showed no results within ${MODEL_WAIT_S} s of opening ${site}`);

  const page = await evaluate(readPage);
  const missing = modelFiles.filter((f) => !page.fetched.includes(f));
  if (missing.length) fail(`the page did not fetch the model files ${missing.join(", ")}`);
  if (!page.heat) fail('the page does not show "Heat your AC removes in a year" followed by a number of kWh');
  if (page.elements.length !== ELEMENTS || !page.elements.every((e) => / kWh/.test(e))) {
    const listed = `${page.elements.length} (${page.elements.join("; ")})`;
    fail(`"Where the heat comes in" should list ${ELEMENTS} elements with their kWh; it lists ${listed}`);
  }
  if (page.tryIt !== CHANGES) {
    fail(`the page shows ${page.tryIt} ranked changes ("Try it" buttons) for the default villa, expected ${CHANGES}`);
  }
  const seconds = ((Date.now() - started) / 1000).toFixed(1);
  console.log(
    `Smoke test passed: ${page.heat} kWh a year, ${page.elements.length} heat elements, ${page.tryIt} ranked changes ` +
      `(${modelFiles.length} ONNX files, ${version}, ${seconds} s)`,
  );
} catch (e) {
  console.error(`Smoke test failed: ${e.message}`);
  if (pageErrors.length) console.error(`Errors in the page:\n  ${pageErrors.slice(-5).join("\n  ")}`);
  process.exitCode = 1;
} finally {
  ws?.close();
  if (browser && browser.exitCode === null) {
    await new Promise((resolve) => {
      const timer = setTimeout(resolve, 5000);
      browser.once("exit", () => {
        clearTimeout(timer);
        resolve();
      });
      browser.kill();
    });
  }
  await server?.close();
  try {
    if (profile) rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
  } catch {
    // a leftover temporary profile is not a failure
  }
}
