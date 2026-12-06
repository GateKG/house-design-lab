// A test drive of the built site in a real browser, on a laptop-sized and a phone-sized screen: every option of every
// control, random combinations of them, every ranked change tried and undone, and typed messages. After each step the
// page must show sensible numbers (a positive heat, bill and AC size; heat per m² within a plausible range; the heat
// elements adding up to the total; no NaN, Infinity or undefined anywhere), raise no error, and fit the screen
// without sideways scrolling. Prints every problem found and saves a report.
// Usage: npm run build, then npm run qa:site [-- report.json]  (about ten minutes)
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { preview } from "vite";

const web = fileURLToPath(new URL("..", import.meta.url));
const dist = join(web, "dist");
const reportFile = process.argv[2];
const BROWSERS = [
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
];
const SCREENS = [
  { name: "laptop", width: 1440, height: 900, mobile: false, scale: 1 },
  { name: "phone", width: 390, height: 844, mobile: true, scale: 3 },
];
const WALKS = 25; // random combinations, each a walk of STEPS changes from the default villa
const STEPS = 8;
const cases = JSON.parse(readFileSync(join(web, "src", "assistant", "cases.json"), "utf-8"));
const MESSAGES = [
  ...cases.blind.filter((_, i) => i % 5 === 0).map((c) => c.text), // 20 of the blind messages, every fifth
  "",
  "hello",
  "What is the weather like?",
  "A villa in London with 20 floors and 90,000 square feet",
  "50 m2 villa, 1 floor",
  "فيلا في دبي من طابقين",
  "x".repeat(600),
  "Single-storey villa in Al Ain, 350 square metres, double glazing, white walls",
  "Why is my villa so hot?",
  "What can I change for free?",
];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const freePort = () =>
  new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address();
      probe.close(() => resolve(port));
    });
  });

// ---------- functions that run in the page ----------

/** The controls of the villa form, with the values to try for each. */
function listControls() {
  const form = document.getElementById("villa");
  const out = [];
  for (const el of form.querySelectorAll("select")) {
    out.push({ kind: "select", id: el.id, values: [...el.options].map((o) => o.value) });
  }
  for (const el of form.querySelectorAll('input[type="range"]')) {
    const step = Number(el.step) || 1;
    const mid = Math.round((Number(el.min) + Number(el.max)) / 2 / step) * step;
    out.push({ kind: "range", id: el.id, values: [el.min, el.max, String(mid)] });
  }
  form.querySelectorAll("fieldset").forEach((fs, index) => {
    const buttons = [...fs.querySelectorAll(":scope > div button, :scope > button")];
    if (buttons.length) {
      const label = fs.querySelector("legend")?.innerText.trim() ?? `group ${index}`;
      out.push({ kind: "buttons", index, label, values: buttons.map((_, i) => i) });
    }
  });
  return out;
}

/** Set one control to one value, the way a visitor would. */
function setControl(c, value) {
  const form = document.getElementById("villa");
  if (c.kind === "select" || c.kind === "range") {
    const el = document.getElementById(c.id);
    const proto = c.kind === "select" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return el.disabled ? "disabled" : "set";
  }
  const fs = form.querySelectorAll("fieldset")[c.index];
  const button = [...fs.querySelectorAll(":scope > div button, :scope > button")][value];
  if (!button || button.disabled) return "disabled";
  button.click();
  return "set";
}

/** Click a header button by its text (Undo, Start again). */
function clickHeader(text) {
  const button = [...document.querySelectorAll("header button")].find((b) => b.textContent.trim() === text);
  if (!button || button.disabled) return false;
  button.click();
  return true;
}

/** The summary's text, to see when the page has updated. */
function summaryText() {
  return document.getElementById("summary-title")?.closest("section")?.innerText ?? "";
}

/** Everything that must hold on the page, with what it shows. */
function check() {
  const problems = [];
  const section = (id) => document.getElementById(id)?.closest("section");
  const summary = section("summary-title")?.innerText ?? "";
  const num = (re) => {
    const m = summary.match(re);
    return m ? Number(m[1].replace(/,/g, "")) : null;
  };
  const heat = num(/Heat your AC removes in a year\s+([\d,.]+) kWh/);
  const perM2 = num(/([\d,.]+) kWh per m²/);
  const tons = num(/AC size about ([\d,.]+) tons/);
  const bill = num(/bill about AED ([\d,.]+)/);
  if (!(heat > 10_000 && heat < 3_000_000)) problems.push(`yearly heat ${heat}`);
  if (!(perM2 > 80 && perM2 < 2000)) problems.push(`heat per m² ${perM2}`);
  if (!(tons > 0.5 && tons < 100)) problems.push(`AC size ${tons} tons`);
  if (!(bill > 100 && bill < 500_000)) problems.push(`bill AED ${bill}`);
  const items = [...(section("where-title")?.querySelectorAll(".legend li") ?? [])].map((li) => li.innerText);
  if (items.length !== 6) problems.push(`${items.length} heat elements`);
  const kwh = items.map((t) => Number((t.match(/([\d,]+) kWh/) ?? [0, "0"])[1].replace(/,/g, "")));
  const pct = items.map((t) => Number((t.match(/([\d.]+)%/) ?? [0, "NaN"])[1]));
  const sumKwh = kwh.reduce((a, b) => a + b, 0);
  const sumPct = pct.reduce((a, b) => a + b, 0);
  if (heat && Math.abs(sumKwh - heat) / heat > 0.03) problems.push(`elements add to ${sumKwh} kWh, total ${heat}`);
  if (Math.abs(sumPct - 100) > 2.5) problems.push(`element shares add to ${sumPct.toFixed(1)}%`);
  const main = document.querySelector("main")?.innerText ?? document.body.innerText;
  for (const bad of ["NaN", "Infinity", "undefined", "[object Object]"]) {
    if (main.includes(bad)) problems.push(`page shows "${bad}"`);
  }
  const error = document.querySelector(".error")?.textContent;
  if (error) problems.push(`page error: ${error.slice(0, 120)}`);
  const tryIt = [...(section("changes-title")?.querySelectorAll("button") ?? [])].filter(
    (b) => b.textContent.trim() === "Try it",
  ).length;
  if (tryIt < 1) problems.push("no ranked change to try");
  const width = document.documentElement.clientWidth;
  if (document.documentElement.scrollWidth > width + 1) {
    const wide = [...document.querySelectorAll("body *")]
      .filter((el) => el.getBoundingClientRect().right > width + 1 && el.getClientRects().length)
      .slice(0, 3)
      .map((el) => `${el.tagName.toLowerCase()}.${String(el.className).split(" ")[0]}`);
    problems.push(
      `page scrolls sideways (${document.documentElement.scrollWidth}px on ${width}px: ${wide.join(", ")})`,
    );
  }
  return { problems, heat, perM2, tons, bill };
}

/** Open every collapsed list of changes; return how many "Try it" buttons there are. */
function openChanges() {
  const changes = document.getElementById("changes-title")?.closest("section");
  for (const b of changes?.querySelectorAll('button[aria-expanded="false"]') ?? []) b.click();
  return [...(changes?.querySelectorAll("button") ?? [])].filter((b) => b.textContent.trim() === "Try it").length;
}

/** Click the n-th "Try it" button. */
function tryChange(n) {
  const changes = document.getElementById("changes-title")?.closest("section");
  const buttons = [...(changes?.querySelectorAll("button") ?? [])].filter((b) => b.textContent.trim() === "Try it");
  const b = buttons[n];
  if (!b) return null;
  const label = b.closest("li")?.innerText.split("\n")[0] ?? "";
  b.click();
  return label;
}

/** Type a message into the assistant and send it; return the number of messages before sending. */
function sendMessage(text) {
  const box = document.querySelector("textarea[aria-label='Your message'], input[aria-label='Your message']");
  const proto = box.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(box, text);
  box.dispatchEvent(new Event("input", { bubbles: true }));
  const before = document.querySelectorAll(".message").length;
  document.querySelector("form.ask").requestSubmit();
  return before;
}

function lastReply() {
  const messages = [...document.querySelectorAll(".message")];
  return { count: messages.length, text: messages.at(-1)?.innerText ?? "" };
}

// ---------- the drive ----------

const found = [];
const note = (screen, step, problems) => {
  for (const p of problems) found.push({ screen, step, problem: p });
};
let server;
let browser;
let ws;
let profile;
let actions = 0;
try {
  if (!existsSync(join(dist, "index.html"))) throw new Error("no built site in web/dist: run npm run build first");
  const exe = BROWSERS.find((b) => existsSync(b));
  if (!exe) throw new Error("no Chrome found");
  server = await preview({ root: web, logLevel: "warn", preview: { host: "127.0.0.1", port: 0, strictPort: true } });
  const site = `http://127.0.0.1:${server.httpServer.address().port}/`;
  const port = await freePort();
  profile = mkdtempSync(join(tmpdir(), "hdl-qa-"));
  browser = spawn(
    exe,
    [
      "--headless=new",
      `--remote-debugging-port=${port}`,
      `--user-data-dir=${profile}`,
      "--no-first-run",
      ...(process.platform === "linux" ? ["--no-sandbox"] : []),
      "about:blank",
    ],
    { stdio: "ignore" },
  );
  let target;
  for (let i = 0; i < 100 && !target; i++) {
    await sleep(200);
    try {
      target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page");
    } catch {
      // still starting
    }
  }
  if (!target) throw new Error("Chrome did not start");
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = reject;
  });
  let id = 0;
  const pending = new Map();
  let screenName = "";
  let stepName = "load";
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (pending.has(msg.id)) {
      pending.get(msg.id)(msg);
      pending.delete(msg.id);
    } else if (msg.method === "Runtime.exceptionThrown") {
      const d = msg.params.exceptionDetails;
      note(screenName, stepName, [`exception: ${(d.exception?.description ?? d.text).split("\n")[0]}`]);
    } else if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") {
      note(screenName, stepName, [`console error: ${msg.params.args.map((a) => a.value ?? a.description).join(" ")}`]);
    }
  };
  const send = (method, params = {}) =>
    new Promise((resolve, reject) => {
      const n = ++id;
      pending.set(n, (m) => (m.error ? reject(new Error(`${method}: ${m.error.message}`)) : resolve(m.result)));
      ws.send(JSON.stringify({ id: n, method, params }));
    });
  const run = async (fn, ...args) => {
    const expression = `(${fn})(${args.map((a) => JSON.stringify(a)).join(",")})`;
    const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
    return r.result.value;
  };
  /** Wait until the summary stops changing (the ranking runs after each change). */
  const settle = async (before) => {
    let last = before;
    let stable = 0;
    for (let i = 0; i < 40 && stable < 2; i++) {
      await sleep(100);
      const now = await run(summaryText);
      stable = now === last && now !== "" ? stable + 1 : 0;
      last = now;
    }
    return last;
  };
  await send("Runtime.enable");

  let seed = 2026;
  const rand = (n) => {
    seed = (seed * 1103515245 + 12345) % 2147483648;
    return seed % n;
  };

  for (const screen of SCREENS) {
    screenName = screen.name;
    stepName = "load";
    await send("Emulation.setDeviceMetricsOverride", {
      width: screen.width,
      height: screen.height,
      deviceScaleFactor: screen.scale,
      mobile: screen.mobile,
    });
    await send("Emulation.setTouchEmulationEnabled", { enabled: screen.mobile });
    await send("Page.navigate", { url: `${site}#details` });
    for (let i = 0; i < 240; i++) {
      await sleep(250);
      const ready = await run(() => Boolean(document.getElementById("summary-title"))).catch(() => false);
      if (ready) break;
    }
    await settle("");
    note(screen.name, "default villa", (await run(check)).problems);
    const controls = await run(listControls);

    // every option of every control, from the default villa
    for (const c of controls) {
      for (const v of c.values) {
        stepName = `${c.kind} ${c.id ?? c.label} = ${v}`;
        const before = await run(summaryText);
        if ((await run(setControl, c, v)) === "disabled") continue;
        actions++;
        await settle(before);
        note(screen.name, stepName, (await run(check)).problems);
      }
      await run(clickHeader, "Start again");
      await settle("");
    }

    // random combinations
    for (let w = 0; w < WALKS; w++) {
      const steps = [];
      for (let s = 0; s < STEPS; s++) {
        const c = controls[rand(controls.length)];
        const v = c.values[rand(c.values.length)];
        steps.push(`${c.id ?? c.label}=${v}`);
        stepName = `walk ${w + 1}: ${steps.join(", ")}`;
        const before = await run(summaryText);
        if ((await run(setControl, c, v)) === "disabled") continue;
        actions++;
        await settle(before);
        note(screen.name, stepName, (await run(check)).problems);
      }
      await run(clickHeader, "Start again");
      await settle("");
    }

    // every ranked change, tried and undone
    const total = await run(openChanges);
    for (let n = 0; n < total; n++) {
      await run(openChanges);
      const before = await run(summaryText);
      const label = await run(tryChange, n);
      if (label === null) continue;
      stepName = `try "${label}"`;
      actions++;
      const after = await settle(before);
      note(screen.name, stepName, (await run(check)).problems);
      if (after === before) note(screen.name, stepName, ["trying the change did not change the summary"]);
      await run(clickHeader, "Undo");
      const undone = await settle(after);
      if (undone !== before) note(screen.name, `undo after ${stepName}`, ["Undo did not restore the villa"]);
    }

    // typed messages
    for (const text of MESSAGES) {
      stepName = `message "${text.slice(0, 60)}"`;
      const before = await run(sendMessage, text);
      actions++;
      let reply = { count: before };
      for (let i = 0; i < 30 && reply.count < before + 2 && text !== ""; i++) {
        await sleep(150);
        reply = await run(lastReply);
      }
      await settle("");
      if (text !== "" && reply.count < before + 2) note(screen.name, stepName, ["no reply"]);
      for (const bad of ["NaN", "Infinity", "undefined"]) {
        if (reply.text?.includes(bad)) note(screen.name, stepName, [`reply shows "${bad}"`]);
      }
      note(screen.name, stepName, (await run(check)).problems);
    }
    await run(clickHeader, "Start again");
    await settle("");
  }

  const unique = [...new Map(found.map((f) => [`${f.screen}|${f.problem}`, f])).values()];
  console.log(`${actions} actions on ${SCREENS.length} screens; ${found.length} problems (${unique.length} distinct)`);
  for (const f of unique) console.log(`- [${f.screen}] ${f.problem}  (at: ${f.step})`);
  if (reportFile) writeFileSync(reportFile, `${JSON.stringify({ actions, found }, null, 1)}\n`);
  if (found.length) process.exitCode = 1;
} catch (e) {
  console.error(`QA drive stopped: ${e.message}`);
  process.exitCode = 2;
} finally {
  ws?.close();
  browser?.kill();
  await sleep(500);
  await server?.close();
  try {
    if (profile) rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
  } catch {
    // a leftover temporary profile is not a failure
  }
}
