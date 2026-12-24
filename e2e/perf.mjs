// Times the pages people use most, with a network of 7,000 people, against the throwaway copy (start it with
// KEEP=1 npm test, or see docs/runbook.md). Fails if a page's data takes longer than its limit.
const BASE = process.env.BASE ?? "http://localhost:8090";
const PEOPLE = 7000;
const CALLS = 20;
const LIMIT_MS = 1000; // for the slowest 5%

let cookie = "";
const call = async (method, path, body, headers = {}) => {
  const r = await fetch(`${BASE}/api/v1${path}`, { method, body, headers: { "X-Requested-With": "ConnectIQ", cookie, ...headers } });
  if (r.headers.get("set-cookie")) cookie = r.headers.get("set-cookie").split(";")[0];
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${text.slice(0, 200)}`);
  return { json: text ? JSON.parse(text) : null, bytes: text.length };
};
const json = (v) => [JSON.stringify(v), { "Content-Type": "application/json" }];

await call("POST", "/auth/register", ...json({ email: `perf-${Date.now()}@example.test`, password: "e2e-Password-123!" }));
const titles = ["Founder", "CTO", "Recruiter", "Software Engineer", "Product Manager", "Account Executive"];
const rows = Array.from({ length: PEOPLE }, (_, i) => `First${i},Last${i},https://www.linkedin.com/in/perf-${i},,Company ${i % 900},${titles[i % titles.length]},01 Mar 2024`);
const form = new FormData();
form.append("file", new Blob([`First Name,Last Name,URL,Email Address,Company,Position,Connected On\n${rows.join("\n")}\n`], { type: "text/csv" }), "Connections.csv");
const upload = (await call("POST", "/uploads", form)).json;
const started = Date.now();
let job = (await call("POST", `/uploads/${upload.id}/process`, ...json({ filters: {} }))).json;
while (!["completed", "failed"].includes(job.status)) {
  await new Promise((r) => setTimeout(r, 500));
  job = (await call("GET", `/jobs/${job.id}`)).json;
}
if (job.status !== "completed") throw new Error("the import failed");
console.log(`Import of ${PEOPLE} people: ${((Date.now() - started) / 1000).toFixed(1)} s`);

const today = "2026-12-24";
const paths = {
  Today: `/dashboard?today=${today}`,
  "People, first page": "/contacts?page=1&page_size=50",
  "People, search": "/contacts?page=1&page_size=50&q=Last42",
  "People, last page": "/contacts?page=140&page_size=50",
  "People, filter values": "/contacts/facets",
  Companies: "/companies?page=1&page_size=50",
  Tasks: `/work?today=${today}`,
  Insights: `/analytics?today=${today}`,
  "Content overview": `/content/overview?today=${today}`,
  Integrations: "/integrations/linkedin",
  "New events": "/events?after=1",
};
const table = [];
for (const [name, path] of Object.entries(paths)) {
  const times = [];
  let bytes = 0;
  for (let i = 0; i < CALLS; i++) {
    const t = performance.now();
    bytes = (await call("GET", path)).bytes;
    times.push(performance.now() - t);
  }
  times.sort((a, b) => a - b);
  table.push({ page: name, median_ms: Math.round(times[CALLS / 2]), p95_ms: Math.round(times[Math.ceil(CALLS * 0.95) - 1]), kB: Math.round(bytes / 1024) });
}
console.table(table);
const slow = table.filter((r) => r.p95_ms > LIMIT_MS);
if (slow.length) {
  console.error(`Over ${LIMIT_MS} ms: ${slow.map((r) => r.page).join(", ")}`);
  process.exit(1);
}
