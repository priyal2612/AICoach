// What one POC call costs on Sarvam Voice Agents, written to the session file and the usage log (usage/usage.jsonl).
//
// From docs.sarvam.ai/voice-agents/pricing, read 1 Dec 2026, excluding GST:
// * one end-to-end rate per agent minute (platform + speech recognition, language and voice models; no separate
//   model or token charge), by plan: payg 3.50, pro 3.25, growth 3.15, business 3.00 INR;
// * "each call is rounded up to whole pulses" of 60 s (45 s = 1 minute, 61 s = 2), and only calls that connect count;
// * telephony is billed on top per 30 s pulse - but this POC calls from the browser (no phone line), and the page
//   doesn't say how web calls are billed, so none is added. Plan minimums (prepaid credit) aren't per call either.
// The plan is SARVAM_PLAN (as the API's standalone/ai/pricing.py); rupees -> dollars at USD_INR (default 88).
// Change a rate here when Sarvam changes theirs.

export const VA_INR_PER_MIN = { payg: 3.5, pro: 3.25, growth: 3.15, business: 3.0 };
export const NOTE = "Sarvam Voice Agents agent-minutes, rounded up per call; excludes GST, telephony and plan minimums.";

export function plan(env) {
  const p = String(env.SARVAM_PLAN || "payg").toLowerCase();
  return p in VA_INR_PER_MIN ? p : "payg";
}

/** Usage and cost of one call. Times are ISO strings from the browser; a call that never connected costs nothing. */
export function callUsage(env, { connectedAt, endedAt, transcript = [], turns = 0 }) {
  const start = Date.parse(connectedAt || "");
  const end = Date.parse(endedAt || "") || Date.now();
  const connected = Number.isFinite(start);
  const seconds = connected ? Math.max(0, Math.round((end - start) / 1000)) : 0;
  const billed = seconds > 0 ? Math.ceil(seconds / 60) : 0;
  const p = plan(env);
  const rate = VA_INR_PER_MIN[p];
  const usdInr = Number(env.USD_INR) > 0 ? Number(env.USD_INR) : 88;
  const inr = Math.round(billed * rate * 10000) / 10000;
  const chars = (role) => transcript.filter((l) => (role === "user") === (l.role === "user"))
    .reduce((n, l) => n + String(l.content || "").length, 0);
  return {
    call_seconds: seconds,
    billed_minutes: billed,
    plan: p,
    rate_inr_per_min: rate,
    cost_inr: inr,
    cost_usd: Math.round((inr / usdInr) * 1e6) / 1e6,
    usd_inr: usdInr,
    agent_characters: chars("agent"), // for comparing with our own pipeline (TTS is priced per 1,000 characters)
    candidate_characters: chars("user"),
    turns,
    connected,
    note: NOTE,
  };
}
