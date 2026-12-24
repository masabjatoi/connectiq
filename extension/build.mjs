// Bundles the extension into dist/, ready for "Load unpacked". No minifying: what's installed stays readable.
// CONNECTIQ_SERVER=https://crm.example.com builds it for a ConnectIQ hosted elsewhere.
import { cpSync, readFileSync, rmSync, writeFileSync } from "node:fs";

import { build } from "esbuild";

const out = process.env.OUT_DIR ?? "dist";
const server = new URL(process.env.CONNECTIQ_SERVER ?? "http://localhost:8080").origin;
rmSync(out, { recursive: true, force: true });
cpSync("static", out, { recursive: true });
const { version } = JSON.parse(readFileSync("package.json", "utf8"));
const manifest = JSON.parse(readFileSync("static/manifest.json", "utf8"));
writeFileSync(`${out}/manifest.json`, JSON.stringify({ ...manifest, version, host_permissions: [`${server}/*`] }, null, 2));
await build({
  entryPoints: { background: "src/background.ts", popup: "src/popup.ts", options: "src/options.ts" },
  outdir: out,
  define: { __SERVER__: JSON.stringify(server) },
  bundle: true,
  format: "esm",
  target: "chrome120",
  logLevel: "info",
});
