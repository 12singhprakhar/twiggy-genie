import { spawnSync } from "node:child_process";
const result = spawnSync(
  "uv",
  ["run", "--locked", "pytest", "tests/browser_check.py", "-q", "--tb=short"],
  {
    cwd: "../backend",
    env: { ...process.env, CORS_ORIGINS: '["http://127.0.0.1:5187"]' },
    stdio: "inherit",
  },
);
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
