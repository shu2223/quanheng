// One command for development: the Python service and the Vite dev server, sharing a token.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";

const env = {
  ...process.env,
  QUANHENG_TOKEN: randomBytes(24).toString("base64url"),
  QUANHENG_API_PORT: "8765",
};
const shell = process.platform === "win32";
const children = [
  spawn("uv", ["run", "--project", "..", "quanheng", "serve", "--dev", "--port", "8765"], {
    env,
    stdio: "inherit",
    shell,
  }),
  spawn("npx", ["vite"], { env, stdio: "inherit", shell }),
];

function stop(code = 0) {
  for (const child of children) child.kill();
  process.exit(code);
}
for (const child of children) child.on("exit", (code) => stop(code ?? 0));
process.on("SIGINT", () => stop(0));
process.on("SIGTERM", () => stop(0));
