// What the POC's Sarvam Voice Agents calls used and cost, from usage/usage.jsonl (one line per call, written by
// server.mjs when an interview ends). Same idea as the API's `manage.py usage_report`.
//
//   npm run usage                      # today, one row per call
//   npm run usage -- --days 7          # the last 7 days
//   npm run usage -- --days 30 --by day
//   npm run usage -- --session va_xxx  # one interview
//
// Reads the same store as the server (GCS bucket from AICoach/.env, else data/). Costs exclude GST and telephony.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { openStore } from "../store.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");

function loadEnv(file) {
  const out = {};
  if (!fs.existsSync(file)) return out;
  for (const line of fs.readFileSync(file, "utf8").split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/);
    if (m) out[m[1]] = m[2].trim().replace(/^["']|["']$/g, "").trim();
  }
  return out;
}

function args(argv) {
  const o = { days: 1, by: "session", session: "" };
  for (let i = 0; i < argv.length; i++) {
    const [k, v] = [argv[i], argv[i + 1]];
    if (k === "--days") { o.days = Math.max(1, Number(v) || 1); i++; }
    else if (k === "--by") { o.by = ["session", "day", "plan"].includes(v) ? v : "session"; i++; }
    else if (k === "--session") { o.session = String(v || ""); i++; }
  }
  return o;
}

const env = { ...loadEnv(path.resolve(root, "../../.env")), ...process.env };
const store = await openStore({
  bucket: env.POC_GCS_BUCKET || env.OBJECT_STORE_BUCKET || "",
  prefix: env.POC_GCS_PREFIX || "sarvam-poc",
  project: env.GCS_PROJECT || "",
  localDir: path.join(root, "data"),
});
const opt = args(process.argv.slice(2));
const raw = await store.read("usage/usage.jsonl");
const all = raw ? raw.toString("utf8").split("\n").filter(Boolean).map((l) => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean) : [];

const today = new Date();
today.setHours(0, 0, 0, 0);
const since = new Date(today.getTime() - (opt.days - 1) * 86400000);
const rows = opt.session ? all.filter((r) => r.session === opt.session) : all.filter((r) => Date.parse(r.at) >= since.getTime());
const day = (iso) => { const d = new Date(iso); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const key = (r) => (opt.by === "day" ? day(r.at) : opt.by === "plan" ? r.plan : r.session);
const mmss = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

const scope = opt.session ? `session ${opt.session}` : `since ${day(since)}`;
console.log(`Sarvam Voice Agents (POC) usage, ${scope}, by ${opt.by}. Store: ${store.where}. Costs exclude GST and telephony.\n`);
if (!rows.length) {
  console.log("No calls recorded.");
  process.exit(0);
}
const groups = new Map();
for (const r of rows) {
  const g = groups.get(key(r)) || { calls: 0, secs: 0, mins: 0, turns: 0, chars: 0, inr: 0, usd: 0, at: r.at };
  g.calls += 1; g.secs += r.call_seconds || 0; g.mins += r.billed_minutes || 0; g.turns += r.turns || 0;
  g.chars += r.agent_characters || 0; g.inr += r.cost_inr || 0; g.usd += r.cost_usd || 0;
  groups.set(key(r), g);
}
const head = `${opt.by.padEnd(26)} ${"calls".padStart(5)} ${"talk".padStart(7)} ${"billed".padStart(7)} ${"answers".padStart(7)} ${"agent chars".padStart(11)} ${"INR".padStart(9)} ${"USD".padStart(8)}`;
const line = (k, g) => `${String(k).slice(0, 26).padEnd(26)} ${String(g.calls).padStart(5)} ${mmss(g.secs).padStart(7)} ${(g.mins + " min").padStart(7)} ${String(g.turns).padStart(7)} ${String(g.chars).padStart(11)} ${g.inr.toFixed(2).padStart(9)} ${g.usd.toFixed(4).padStart(8)}`;
console.log(head);
console.log("-".repeat(head.length));
const total = { calls: 0, secs: 0, mins: 0, turns: 0, chars: 0, inr: 0, usd: 0 };
for (const [k, g] of [...groups].sort((a, b) => (opt.by === "session" ? Date.parse(a[1].at) - Date.parse(b[1].at) : String(a[0]).localeCompare(String(b[0]))))) {
  console.log(line(k, g));
  for (const f of Object.keys(total)) total[f] += g[f];
}
console.log("-".repeat(head.length));
console.log(line("TOTAL", total));
const plans = [...new Set(rows.map((r) => `${r.plan} Rs ${r.rate_inr_per_min}/min`))].join(", ");
console.log(`\nRate: ${plans}; each call rounded up to whole minutes. USD at ${rows[0].usd_inr} INR.`);
