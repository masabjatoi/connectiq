// Starts a throwaway copy of ConnectIQ, runs the end-to-end tests against it, and removes it again.
// Your own ConnectIQ, its data and its .env are not used. KEEP=1 leaves the copy running (http://localhost:8090).
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const here = fileURLToPath(new URL(".", import.meta.url));
const root = fileURLToPath(new URL("..", import.meta.url));
const run = (cmd, args, cwd, env = {}) => {
  const r = spawnSync(cmd, args, { cwd, stdio: "inherit", shell: process.platform === "win32", env: { ...process.env, ...env } });
  return r.status ?? 1;
};
const compose = (...args) =>
  run("docker", ["compose", "-p", "connectiq-e2e", "--env-file", "e2e/e2e.env", "-f", "docker-compose.yml", "-f", "e2e/compose.yml", ...args], root);

let status = 1;
try {
  if (compose("up", "-d", "--build", "--wait") === 0 && run("npm", ["run", "build"], `${root}/extension`, { CONNECTIQ_SERVER: "http://localhost:8090", OUT_DIR: "dist-e2e" }) === 0)
    status = run("npx", ["playwright", "test", ...process.argv.slice(2)], here);
  if (status !== 0) compose("logs", "--no-color", "--tail=60", "api", "publisher");
} finally {
  if (!process.env.KEEP) compose("down", "-v");
}
process.exit(status);
