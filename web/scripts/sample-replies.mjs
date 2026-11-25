// Save ten replies from the shipped model for grading: results/assistant_reply_sample.json.
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const vitest = fileURLToPath(new URL("../node_modules/vitest/vitest.mjs", import.meta.url));
const run = spawnSync(process.execPath, [vitest, "run", "src/test/assistant-sample.test.ts"], {
  env: { ...process.env, WRITE_RESULTS: "1" },
  stdio: "inherit",
});
process.exit(run.status ?? 1);
