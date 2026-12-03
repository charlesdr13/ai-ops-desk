// Runs the ask bot in a real browser over question files and grades them by GRADING.md.
// usage: ASK_URL=http://127.0.0.1:8000/ PW=<path to playwright> node tests/ask_bot/eval.mjs <file.json>... [--perf] [--props] [--quiet]
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)(process.env.PW || "playwright");
const args = process.argv.slice(2), files = args.filter(a => !a.startsWith("--"));
const qs = files.flatMap(f => JSON.parse(readFileSync(f, "utf8")));
const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 3 });
await page.goto(process.env.ASK_URL || "http://127.0.0.1:8000/", { waitUntil: "networkidle" });
await page.waitForFunction(() => window.askCharles);
if (args.includes("--perf")) await (await page.context().newCDPSession(page)).send("Emulation.setCPUThrottlingRate", { rate: 4 });  // a mid-range phone
let reqs = 0; page.on("request", r => { if (!/\/api\//.test(r.url())) reqs++; });  // the embedded app polls /api on its own timer
const lc = s => s && s.toLowerCase();
const grade = r => {  // GRADING.md
  const hit = r.expect.map(lc).includes(lc(r.title)), idk = r.title === null;
  if (r.kind === "offtopic") return idk ? "correct" : "wrong";
  if (r.kind === "addressed") return hit || idk ? "correct" : "wrong";
  return hit ? "correct" : idk ? "missed" : "wrong";
};
let fail = false;
if (qs.length) {
  const res = (await page.evaluate(qs => qs.map(x => ({ ...x, ...window.askCharles(x.q) })), qs)).map(r => ({ ...r, kind: r.kind || (r.expect.length ? "rephrase" : "offtopic"), g: null }));
  res.forEach(r => r.g = grade(r));
  const n = g => res.filter(r => r.g === g).length, ans = res.filter(r => r.kind === "rephrase" || r.kind === "typo"), off = res.filter(r => r.kind === "offtopic");
  const kinds = [...new Set(res.map(r => r.kind))].map(k => { const ks = res.filter(r => r.kind === k); return `${k} ${ks.filter(r => r.g === "correct").length}/${ks.length}`; });
  const ms = res.map(r => r.ms).sort((a, b) => a - b), pct = p => ms[Math.min(ms.length - 1, Math.floor(ms.length * p))].toFixed(3);
  console.log(`${res.length} questions: correct ${n("correct")}, missed ${n("missed")}, WRONG ${n("wrong")} (= ${(n("wrong") / res.length * 200).toFixed(1)} per 200)`);
  console.log(`coverage ${ans.filter(r => r.g === "correct").length}/${ans.length} (${(100 * ans.filter(r => r.g === "correct").length / ans.length).toFixed(1)}%), off-topic refusal ${off.filter(r => r.g === "correct").length}/${off.length}; ${kinds.join(", ")}`);
  console.log(`answer time${args.includes("--perf") ? " at 4x CPU slowdown" : ""}: p50 ${pct(.5)} ms, p99 ${pct(.99)} ms, max ${ms.at(-1).toFixed(3)} ms; requests during asks: ${reqs}`);
  if (!args.includes("--quiet")) for (const r of res.filter(r => r.g !== "correct")) console.log(`${r.g.toUpperCase()} [${r.kind}] ${JSON.stringify(r.q)} -> ${r.title} (want ${r.expect.join(" | ") || "I don't know"})`);
  fail = n("wrong") > 0;
}
if (args.includes("--props")) {
  // 1. every sentence on the page, asked back, finds the fact it came from
  const self = await page.evaluate(() => window.askCharles.facts.flatMap(f => f.sents.filter(s => s.split(" ").length >= 5).map(s => [s, f.title, window.askCharles(s).title])));
  const bad = self.filter(([, want, got]) => want !== got);
  console.log(`self-retrieval: ${self.length - bad.length}/${self.length} page sentences find their own fact`);
  bad.forEach(([s, want, got]) => console.log(`  SELF-MISS ${JSON.stringify(s.slice(0, 70))} -> ${got} (want ${want})`));
  // 2. one random typo per question keeps answers right (seeded, so the run repeats)
  const base = JSON.parse(readFileSync(new URL("./questions2.json", import.meta.url))).concat(JSON.parse(readFileSync(new URL("./questions.json", import.meta.url)))).filter(x => x.expect.length && (x.kind || "rephrase") === "rephrase");  // clean questions only: one typo, not a typo on a typo
  const fuzz = await page.evaluate(base => {
    let seed = 42; const rnd = n => (seed = (seed * 1103515245 + 12345) % 2147483648) % n, abc = "abcdefghijklmnopqrstuvwxyz";
    const ok = base.filter(x => x.expect.includes(window.askCharles(x.q).title));
    let kept = 0, total = 0; const fails = [];
    for (let i = 0; i < 10000; i++) {
      const x = ok[rnd(ok.length)], ws = x.q.split(" "), idx = ws.map((w, j) => [w, j]).filter(([w]) => /^[a-z]{5,}$/i.test(w));
      if (!idx.length) continue;
      const [w, j] = idx[rnd(idx.length)], p = 1 + rnd(w.length - 1), op = rnd(4);
      ws[j] = op === 0 ? w.slice(0, p) + w.slice(p + 1) : op === 1 ? w.slice(0, p) + abc[rnd(26)] + w.slice(p) : op === 2 ? w.slice(0, p) + abc[rnd(26)] + w.slice(p + 1) : w.slice(0, p - 1) + w[p] + w[p - 1] + w.slice(p + 1);
      total++; const got = window.askCharles(ws.join(" ")).title; if (x.expect.includes(got)) kept++; else if (fails.length < 400) fails.push([w, ws.join(" "), got]);
    }
    return { kept, total, base: ok.length, fails };
  }, base);
  console.log(`typo fuzz: ${fuzz.kept}/${fuzz.total} one-typo variants still right (${(100 * fuzz.kept / fuzz.total).toFixed(1)}%), from ${fuzz.base} questions the bot gets right untouched`);
  if (process.env.FUZZ_FAILS) { const c = {}; for (const [w, m, got] of fuzz.fails) { const k = `${w} -> ${m} => ${got}`; c[k] = (c[k] || 0) + 1; } Object.entries(c).sort((a, b) => b[1] - a[1]).slice(0, 60).forEach(([k, n]) => console.log(`  ${n}x ${k}`)); }
}
await browser.close();
process.exit(fail ? 1 : 0);
