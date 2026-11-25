// Time the ranking of the default villa with the real model and measure the first visit's download, and
// save results/web_speed.json (src/test/budget.test.ts, which also checks the budgets).
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const vitest = fileURLToPath(new URL("../node_modules/vitest/vitest.mjs", import.meta.url));
const run = spawnSync(process.execPath, [vitest, "run", "src/test/budget.test.ts"], {
  env: { ...process.env, WRITE_RESULTS: "1" },
  stdio: "inherit",
});
process.exit(run.status ?? 1);
