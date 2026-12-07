// Ask about Charles: a search engine over this page's own text. No AI model, no network:
// BM25 ranking, a synonym and Taglish map, and typo repair by edit distance, all in the browser.
(() => {
  const STOP = new Set(("a an the is are was were be been am do does did doing done of in on at to for from by with and or but not no yes " +
    "i me my you your yours he him his she her they them their it its this that these those there here what whats which who whom whose " +
    "how when why can could would should will shall may might must where whether have has had having get got any some all about into over just " +
    "so very really much many more most also too than then if as tell show give list describe explain write say know " +
    "charles adriel del rosario charle mr sir kuya please pls thanks thank hey hi hello yo " +
    "ano anong mga nya niya siya sya ba ng sa ang yung si ni ko po naman kay na para ka mo nyo kayo ikaw ako ito yan dito pala lang din rin " +
    "may meron mayroon pano paano saan kailan sino bakit ilan ma mag nag pag pinag good best like thing things one system systems stuff see anything something everything anyone today nasaan gamit use uses using mong nyang niyang syang kinuha kumuha ginagawa kung malaman imbes gumagana wat wut wht anu r u ur ya ung po lol haha plz talaga eh kasi daw raw nga pa ba yo sana").split(" "));
  // intent words a visitor uses -> words the page uses (Taglish included)
  const SYN = {
    school: "education university", college: "education university", university: "education", uni: "education", study: "education university",
    degree: "education engineering", graduate: "education laude", grad: "education laude", course: "education engineering",
    education: "education", aral: "education", eskwela: "education", paaralan: "education", kurso: "education engineering", gpa: "laude rank",
    grade: "laude rank", honor: "laude awards", latin: "laude",
    job: "experience now employer", career: "experience", employ: "experience", employer: "experience agency", company: "experience agency",
    scraper: "scraper scrap", scrape: "scraper scrap", scraping: "scraper scrap", crawler: "scraper scrap", crawl: "scraper scrap", spider: "scraper scrap", scrapping: "scraper scrap", scrapper: "scraper scrap",
    intern: "intern internship", internship: "intern", experience: "experience", trabaho: "experience", role: "experience now",
    contact: "contact email", reach: "contact email", email: "contact email", mail: "email", hire: "contact hire", message: "contact email",
    touch: "contact", kontak: "contact", kontakin: "contact", makontak: "contact", connect: "contact linkedin", socials: "contact",
    skill: "skills", stack: "skills stack", tech: "skills", technology: "skills", language: "skills python typescript javascript", tool: "skills", framework: "skills",
    expertise: "skills", galing: "skills", magaling: "skills", kasanayan: "skills", program: "skills", code: "skills", coding: "skills",
    award: "awards", prize: "awards", achievement: "awards", won: "awards finalist", win: "awards finalist", competition: "hackathon awards",
    parangal: "awards", nanalo: "awards finalist", premyo: "awards",
    research: "research", paper: "research ieee", publication: "research ieee published", publish: "published ieee", thesis: "research",
    pananaliksik: "research", conference: "conference icics",
    project: "built work", portfolio: "built work", made: "built", build: "built", gawa: "built", ginawa: "built", proyekto: "built",
    based: "calamba laguna philippines", live: "calamba laguna philippines", location: "calamba laguna philippines", city: "calamba laguna", mandaluyong: "calamba laguna philippines",
    country: "philippines", taga: "calamba laguna philippines", nakatira: "calamba laguna philippines", tira: "calamba laguna philippines",
    who: "about developer", yourself: "about developer", introduce: "about developer", sino: "about developer",
    accuracy: "accuracy", accurate: "accuracy", cost: "costs", price: "costs", cheap: "costs", expensive: "costs", magkano: "costs",
    demo: "live demo desk", try: "live demo", app: "app demo", ml: "machine learning", audio: "sounds listens", sound: "sounds",
    mcu: "microcontrollers", farmer: "farmer fertilizer", farm: "farmer fertilizer", agriculture: "farmer fertilizer",
    current: "now", currently: "now", ngayon: "now", present: "now", title: "experience now", position: "experience now",
    database: "postgres supabase sql pgvector", db: "postgres supabase sql", frontend: "react next javascript typescript html css",
    front: "react next javascript html css", ui: "react next html css", backend: "fastapi node postgres", cloud: "cloudflare docker workers",
    hosting: "cloudflare docker server", deploy: "docker cloudflare", devops: "docker cloudflare infrastructure", model: "claude gemini deepseek",
    llm: "claude gemini deepseek", login: "portal client", portal: "portal client",
    separate: "walled", isolated: "walled", privacy: "walled", org: "organization chairman", organization: "organization chairman",
    club: "organization chairman", talk: "contact", usap: "contact", kausap: "contact", makausap: "contact", makakausap: "contact",
    dilim: "dark", gabi: "dark", tunog: "sounds", ingay: "sounds", magsasaka: "farmer", pataba: "fertilizer", abono: "fertilizer",
    lupa: "soil", pananim: "crop", tanim: "crop", kumpanya: "experience agency", kompanya: "experience agency", opisina: "experience",
    tapos: "education laude", nagtapos: "education laude", ugnay: "contact", teknolohiya: "skills", eskwelahan: "education",
    embed: "hardware microcontroller", embedded: "hardware microcontroller", pup: "polytechnic university", locate: "calamba laguna philippines",
    semiconductor: "microchip microcontroller", chip: "microchip microcontroller", chat: "slack telegram", messaging: "slack telegram",
    alma: "education university", mater: "education university", speak: "presented conference", spoke: "presented conference", spoken: "presented conference",
    metric: "number records", verified: "number records", verify: "number records", invented: "number records", fake: "number records",
    fb: "facebook contact", contak: "contact", link: "contact", provider: "claude gemini deepseek", apart: "walled", final: "finalist",
    klase: "specializing", nakikinig: "listens sounds", makinig: "listens sounds", pangalan: "name",
    living: "developer experience", kind: "specializing", linkedin: "contact linkedin", machine: "machine learning", learning: "machine learning", hardware: "hardware microcontroller", online: "contact github", handson: "live demo", real: "records own", number: "number records",
    cv: "experience", resume: "experience", background: "experience education",
  };
  const norm = s => s.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/out[ -]of[ -]office/g, "outofoffice")
    .replace(/\b(jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)(uary|ruary|ch|il|e|y|ust|tember|ober|ember)\b/g, "$1");
  const stem = w => w.length < 5 ? w : w.replace(/ies$/, "y").replace(/(s|x|ch|sh)es$/, "$1").replace(/([^s])s$/, "$1").replace(/(\w{4})(ing|ed)$/, "$1");
  const toks = s => (norm(s).replace(/'s\b/g, "").match(/[a-z0-9]+/g) || []).filter(t => !STOP.has(t)).map(stem).filter(t => !STOP.has(t));

  // facts: every block on the page that answers something, with the section it sits under
  const sectionOf = el => { let n = el; while (n && !(n.tagName === "H2")) n = n.previousElementSibling || (n.parentElement !== document.body && n.parentElement); return n ? n.getAttribute("aria-label") || n.textContent : ""; };
  const blocks = el => [...el.querySelectorAll(".when, p, li, dd")].filter(b => !b.querySelector("p, li")).map(b => b.textContent.replace(/\s+/g, " ").trim())
    .flatMap(t => t.split(/(?<=[a-z]{3}[.!?])\s+(?=[A-Z])/));
  const facts = [];
  const add = (el, title, section, sents) => facts.push({ el, title, section, sents });
  const about = document.querySelector(".about p");
  if (about) add(about, "About", "About me", [about.textContent.replace(/^\s*ABOUT\s*/, "").replace(/\s+/g, " ").trim()]);
  const lead = document.querySelector(".work .lead");
  if (lead) add(lead, "Work", "Work projects built", lead.textContent.trim().split(/(?<=\.)\s+/));
  const demo = document.querySelector(".demo-head");
  if (demo) add(demo, "AI ops desk", "Work live demo", [...demo.querySelectorAll("p:not(.tag)")].map(p => p.textContent.trim()));
  document.querySelectorAll(".case").forEach(c => add(c, c.querySelector("h3").textContent.trim(), sectionOf(c.parentElement) + (c.querySelector(".stack") ? " stack" : ""), blocks(c)));
  document.querySelectorAll("dl.also > div").forEach(d => add(d, d.querySelector("dt").textContent.trim(), sectionOf(d.parentElement), blocks(d)));
  const foot = document.querySelector(".foot"), mail = foot && foot.querySelector('a[href^="mailto:"]');
  const socials = [...document.querySelectorAll(".social a, .foot a:not([href^='mailto:'])")].map(a => a.getAttribute("aria-label") || a.textContent.replace(/^Hire me on /, ""));
  if (mail) add(foot, "Contact", "Contact email hire linkedin github", [`Email ${mail.href.slice(7)}, the fastest way to reach him.`, `He is also on ${[...new Set(socials)].join(", ").replace(/, ([^,]*)$/, " and $1")}.`]);
  if (!mail) return;  // no contact to fall back on: stay off the page

  // BM25 index: title and section words count double
  const df = new Map(), vocab = new Set(Object.keys(SYN).map(stem));
  for (const f of facts) {
    f.tokens = [...toks(f.title), ...toks(f.title), ...toks(f.section), ...toks(f.section), ...f.sents.flatMap(toks)];
    f.tf = new Map(); for (const t of f.tokens) f.tf.set(t, (f.tf.get(t) || 0) + 1);
    for (const t of f.tf.keys()) { df.set(t, (df.get(t) || 0) + 1); vocab.add(t); }
  }
  const N = facts.length, avg = facts.reduce((s, f) => s + f.tokens.length, 0) / N;
  const idf = t => Math.log(1 + (N - (df.get(t) || 0) + .5) / ((df.get(t) || 0) + .5));
  const synOf = {}; for (const k in SYN) synOf[stem(k)] = toks(SYN[k]);
  const dist = (a, b, max) => {  // Damerau-Levenshtein (adjacent swaps), gives up past max
    if (Math.abs(a.length - b.length) > max) return max + 1;
    let p2 = [], p = [...Array(b.length + 1).keys()];
    for (let i = 1; i <= a.length; i++) {
      const c = [i]; let lo = i;
      for (let j = 1; j <= b.length; j++) {
        c[j] = Math.min(p[j] + 1, c[j - 1] + 1, p[j - 1] + (a[i - 1] !== b[j - 1]));
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) c[j] = Math.min(c[j], p2[j - 2] + 1);
        lo = Math.min(lo, c[j]);
      }
      if (lo > max) return max + 1;
      p2 = p; p = c;
    }
    return p[b.length];
  };
  const known = t => vocab.has(t);
  const canon = new Map(); for (const f of facts) for (const w of norm(f.title + " " + f.sents.join(" ")).match(/[a-z]{3,}/g)) if (!STOP.has(w)) canon.set(w, stem(w));  // raw page words: "iics" is one slip from "icics", two from its stem
  // SymSpell: each word with one or two letters dropped -> the words it came from, so a typo is a lookup, not a scan
  const dels = (w, n) => { const out = new Set([w]); let cur = [w]; while (n--) cur = cur.flatMap(x => [...x].map((_, i) => x.slice(0, i) + x.slice(i + 1)).filter(y => !out.has(y) && out.add(y))); return out; };
  let del = null;
  const table = () => { del = new Map(); for (const v of new Set([...vocab, ...STOP, ...canon.keys()])) if (v.length > 2) for (const d of dels(v, v.length < 6 ? 1 : 2)) (del.get(d) || del.set(d, []).get(d)).push(v); return del; };
  const seen = new Map();
  const fix = (t, max = t.length < 8 ? 1 : 2) => seen.has(t + max) ? seen.get(t + max) : seen.set(t + max, fix1(t, max)).get(t + max);
  const fix1 = (t, max) => {  // closest known word (or filler word) for a typo
    if (t.length < 4 || /\d/.test(t)) return null;
    let best = null, bk;
    const cands = new Set(); for (const x of dels(t, max)) for (const v of (del || table()).get(x) || []) if (v[0] === t[0]) cands.add(v);  // typos keep their first letter
    for (const v of cands) { const d = dist(t, v, max); if (d > max) continue; const k = [d, -(v.length > t.length), -(STOP.has(v) ? 1e3 : df.get(v) || 0)];  // nearest, then a dropped letter (the commonest slip), then the commoner word
      if (!best || (k[0] - bk[0] || k[1] - bk[1] || k[2] - bk[2]) < 0) { bk = k; best = v; } }
    return best && (vocab.has(best) || STOP.has(best) ? best : canon.get(best));
  };
  const brk = w => {  // fewest-pieces split of a run-together word into known words, or null
    const ok = x => STOP.has(x) || x.length > 2 && (known(x) || canon.has(x)), best = [[]];
    for (let i = 1; i <= w.length; i++) for (let k = Math.max(0, i - 14); k < i; k++)
      if (best[k] && ok(w.slice(k, i)) && (!best[i] || best[k].length + 1 < best[i].length)) best[i] = [...best[k], w.slice(k, i)];
    return best[w.length] && best[w.length].length > 1 ? best[w.length] : null;
  };
  // sound-alike key: Taglish spellings of English words ("grumadweyt" -> "graduate") share their consonants
  const sound = w => w[0] + w.slice(1).replace(/ph/g, "f").replace(/[cq]/g, "k").replace(/x/g, "ks").replace(/v/g, "b").replace(/z/g, "s").replace(/[aeiouwyh]/g, "").replace(/(.)\1+/g, "$1");
  const pre6 = new Map(); for (const v of vocab) if (v.length > 6 && df.has(v)) pre6.set(v.slice(0, 6), v);
  const bySound = {}; for (const v of vocab) if (v.length > 4 && !bySound[sound(v)]) bySound[sound(v)] = v;
  // Tagalog affixes around an English or Tagalog root: "makakausap" -> "kausap", "macocontact" -> "contact", "pinag-aralan" -> "aral"
  const PRE = ["makaka", "nakaka", "pinaka", "maka", "naka", "naga", "mag", "nag", "pag", "pina", "ipa", "ma", "na", "pa", "ka", "i", ""];
  const SUF = ["han", "hin", "an", "in", "ng", ""];
  const tl = w => {
    for (const p of PRE) if (w.startsWith(p)) for (const x of SUF) if (w.endsWith(x) && w.length - p.length - x.length > 2) {
      let r = w.slice(p.length, w.length - x.length || undefined);
      r = r.replace(/^([^aeiou]?[aeiou])\1/, "$1");  // reduplication: "kakausap" -> "kausap"
      for (const c of [r, r.replace(/^([^aeiou]?[aeiou])\1/, "$1")]) if (known(stem(c))) return stem(c);
    }
    return null;
  };
  const resolve = w => {  // a word -> [[token, confidence]...], [] for a filler word, or null when nothing fits
    const s = stem(w);
    for (const c of [s, w, w.replace(/s$/, ""), w.length > 3 ? w.replace(/d$/, "") : w, w.replace(/ed$/, "e")]) if (known(c)) return [[c, 1]];
    const t = tl(w) || tl(s); if (t) return [[t, .9]];
    const f1 = fix(s, 1) || fix(w, 1); if (f1) return STOP.has(f1) ? [] : [[f1, .8]];  // one slip beats a split: "linkdin" is "linkedin", not "link din"
    const b = w.length > 5 && brk(w);  // run-together words before typo repair: "cumlaude" is "cum laude", not "claude"
    if (b && b.every(x => x.length > 2 || STOP.has(x))) return b.filter(x => !STOP.has(x) && !STOP.has(stem(x))).map(x => [stem(x), .9]);
    const f = fix(s) || fix(w); if (f) return STOP.has(f) ? [] : [[f, .8]];
    const p = w.length > 6 && pre6.get(w.slice(0, 6)); if (p) return [[p, .8]];
    const k = s.length > 4 && (bySound[sound(s)] || bySound[sound(s.replace(/^([^aeiou]+)um/, "$1"))]); if (k) return [[k, .7]];
    return null;
  };
  // what the question asks for; a fact can only answer the kinds its own text holds
  const MON = "(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*";
  const can = {
    duration: new RegExp(`\\b\\d+ months?\\b|\\bto now\\b|\\b${MON}( \\d{4})? to\\b|\\bsince\\b`, "i"),
    when: new RegExp(`\\b(19|20)\\d\\d\\b|\\b${MON}\\b`, "i"),
    count: /\d/,
    place: /\b(Philippines|City)\b/,
  };
  const slotOf = q =>
    /\bhow long\b|\byears? of\b|\bhow many (years|months)\b|\bilang (taon|buwan)\b|\bgaano (na )?katagal\b/.test(q) ? "duration" :
    /^(when|kailan|kelan)\b|\bwhen (did|was|is|were|will|does|do)\b|\b(what|which|anong) (year|date|exact date)\b|\banong taon\b/.test(q) ? "when" :
    /\bhow (many|much)\b|\bilan\b|\bilang\b|\bmagkano\b|\bnumber of\b/.test(q) ? "count" :
    /\bwhere (is|are|was|does|do) (he|you|charles)\b|\b(taga ?saan|nasaan|located|location|what city|which city|what country|hometown)\b|\bsaan\b.*\btira\b/.test(q) ? "place" : null;
  // names of the agency, its clients or the current employer: the page withholds them on purpose
  const orgName = q => !/\b(intern|internship|ojt|microchip)\b/.test(q) &&
    /\b(name|names|called|who|sino|pangalan)\b.*\b(agency|company|employer|clients?|customers?|boss|firm|kumpanya|kompanya|kliyente|pinagtrabahuhan|trabaho)\b|\b(company|clients?|agency) .*\b(name|pangalan)\b|\bwhich (agency|company|employer|firm|clients?|customers?)\b|\b(agency|company|client|employer)s? names?\b/.test(q);
  // topics the page never covers: named tools and world things not on it, and personal or hiring details
  const ABSENT = new Set(("aws azure gcp kubernetes k8s terraform ansible jenkins rust golang java kotlin swift php ruby rails laravel django flask spring vue vuejs angular svelte " +
    "flutter dart unity unreal csharp dotnet scala haskell elixir perl matlab mongodb mongo mysql redis graphql firebase heroku vercel netlify kafka spark hadoop tableau " +
    "powerbi excel figma photoshop blender wordpress shopify salesforce hubspot zapier oracle solidity blockchain crypto bitcoin ethereum nft web3 android ios xcode arduino " +
    "raspberry esp32 verilog vhdl fpga pcb autocad solidworks weather president capital nba nfl fifa olympics football basketball soccer recipe adobo movie netflix song " +
    "poem joke horoscope zodiac lottery stock forex covid election senator mayor presidente discord restaurant restaurants food followers subscribers golang langchain openai chatgpt gpt n8n phd doctorate masters permit stars star herb cooking cook gmail dollar peso probinsya province remix").split(" ").filter(w => !known(stem(w))));
  const PERSONAL = /\b(age|old|tall|height|weight|(is|are) (he|you|charles|sya|siya) single|single (ba|pa|na|or)|married|wife|husband|girlfriend|boyfriend|gf|bf|crush|jowa|salary|sweldo|hourly|birthday|born|religion|phone|mobile|cellphone|edad|relocat\w*|visa|remote|onsite|timezone|notice period|references?|hobb(y|ies)|family|parents|siblings|kapatid|magulang|high school|board exam|love life|meaning of life|(his|your|hourly|daily|day) rates?|rates? (nya|mo|niya)|magkano .*rates?|ilang taon na|ilang taon (ka|ba)|deliver|mvp|turnaround|availab\w*|start date|thesis advis[eo]r|mentor|part[ -]?time|full[ -]?time|for free|per hour|charge|cost me|quote|estimate|timeline|deadline|weeks?|end of the month|take to build|manag(e|ed|ing) (a )?team|speaks?\b(?! (at|in|to|on|before))|languages? .*\bspeak|professor|teammates?|groupmates?|username|years? (of|with|in|using) (?!experience|work)\w+|other (hackathons?|competitions?|awards?|papers?|publications?|degrees?|conferences?)|\d+ (times|plus|minus|divided by|multiplied by) \d+|(know|use|code in|write) go)\b/;
  const WORLD = /\b(better than|vs|versus|alternatives? (to|for)|difference between|compared? to|pricing|price of|per token|version|latest (model|version|release)|cheapest|fastest|most popular|ranked|population|held|needed|required)\b|\bhow much (does|do|is|are) an? \w|^(can|could|will|would) you (help|review|write|make|fix|check|translate|explain|build)\b|\bbest\b(?!.*\b(he|his|you|your)\b)/;
  const OTHER = /\b(who else|besides|the other \d+|last (week|month)|next (week|month)|yesterday|tomorrow|prize (money|for|of))\b|\bhow many \w+ (does|do|did|has|have) (?!(he|you|charles|it|they|the|his|this|that)\b)\w+ (have|allow|own|employ)/;  // other people, other times, other things' own numbers
  const GENERAL = /^\W*(how (do|can|should) i|how to|fix|debug|explain|write|translate|recommend|suggest|who (is|was|won|invented|created|founded) (the|a)?|what is an?|whats an?|what is the (best|capital|meaning|weather|time|price))\b/;
  const BUILT = /\b(tool|tracker|project|app|bot|system|device|dashboard|portal|platform|product|thing)s?\b/, CONTACT = /\b(reach|contact|profile|account|follow|connect|dm|message|hire|socials?|handle|online|email (him|you|address)|send (him|you)|an email)\b/, PURPOSE = /\b(what|wat|wut) for\b|\bused for\b|\bpara saan\b|\bpurpose\b/;
  const SKILL = /\b(good (at|with)|know|knows|familiar|proficient|skilled|work with|(does|do|can) (he|you) use|experience (with|in)|marunong|alam)\b/;
  for (const f of facts) { f.built = f.el.matches(".case, dl.also > div") && /work|also built|research/i.test(f.section); f.skill = /skill/i.test(f.section); f.head = new Set(toks(f.title)); }

  let last = null;
  const ask = q => {
    const t0 = performance.now(), nq = norm(q).replace(/'s\b/g, "").replace(/[^a-z0-9 ]+/g, " ").replace(/\s+/g, " ").trim().replace(/\bwork(ed|s)? with\b/g, "use").replace(/\b(on|in|of)? ?(this|the) (page|site|website|portfolio)\b/g, ""), ws = nq.split(" ").filter(Boolean);
    const out = (x) => ({ ...x, ms: performance.now() - t0 });
    let personal = /\b(he|him|his|you|your|u|ur|ka|mo|charles|siya|sya|niya|nya)\b/.test(nq);
    const absent = ws.find(w => ABSENT.has(w) || ABSENT.has(stem(w)));
    const mine = q => PERSONAL.test(q) && !/\bemail\b/.test(q) || OTHER.test(q);
    if (absent || mine(nq) || (GENERAL.test(nq) || WORLD.test(nq)) && !personal && !/\b(reach|contact|hire|demo|try)/.test(nq) || /^(can|could|will|would) you (help|review|write|make|fix|check|translate)\b/.test(nq)) return out({ idk: true, absent });  // cheap refusals first
    const cq = ws.map(w => STOP.has(w) || known(stem(w)) ? w : fix(w) || w).join(" ");  // typo-repaired, for the same checks
    personal ||= / (charles?|adriel|rosario) /.test(` ${cq} `);  // "Carles"
    if (mine(cq)) return out({ idk: true });
    const work = facts.find(f => f.title === "Work");
    if ((orgName(nq) || orgName(cq)) && work) return out({ f: work, fs: [work], words: ["name", "client", "employer"] });
    const slot = slotOf(nq), groups = []; let miss = 0;  // one group per meaningful word: its own token plus what its synonyms point to
    for (let i = 0; i < ws.length; i++) {
      const w = ws[i], j = ws[i + 1] && stem(w + ws[i + 1]);
      let hits = [];
      if (STOP.has(w) || STOP.has(stem(w)) || slot && /^(month|year|date|time|day|week|buwan|taon|araw)s?$/.test(w)) { if (!(j && known(j))) continue; }
      if (j && (known(j) || !known(stem(w)) && (fix(j) || "").length > 5 && !STOP.has(fix(j)))) { hits = [[known(j) ? j : fix(j), 1]]; i++; }  // "linked in", "git hub"
      else {
        hits = resolve(w);
        if (!hits) { if (w.length > 3) miss++; continue; }
      }
      for (const [t, c] of hits) {
        const g = new Map(); g.intent = !!synOf[t];
        if (df.has(t)) g.set(t, synOf[t] ? .5 * c : c);  // an intent word ("code", "school") leans to its section, not to where the word happens to appear
        if (synOf[t]) synOf[t].forEach(x => g.set(x, Math.max(g.get(x) || 0, .6 * c)));
        if (g.size) groups.push(g);
      }
    }
    const followup = /\b(it|that|this|its|those|they|there)\b/.test(nq) && last;
    const built = BUILT.test(nq), contact = CONTACT.test(nq), skill = SKILL.test(nq), gw = g => g.intent ? .5 : 1, total = groups.reduce((a, g) => a + gw(g), 0);
    const scored = facts.map(f => {
      let s = 0, got = 0, named = 0, content = 0;
      for (const g of groups) {
        let gs = 0, inHead = false;
        for (const [t, w] of g) { const n = f.tf.get(t); if (n) { gs += w * idf(t) * n * 2.2 / (n + 1.2 * (.25 + .75 * f.tokens.length / avg)); inHead ||= f.head.has(t); } }
        if (gs) { s += gs; got += gw(g); }
        if (!g.intent) { content++; if (inHead) named++; }
      }
      s *= total ? (got / total) ** 1.5 : 0;  // a fact matching every part of the question beats one that repeats a single word; intent words ("stack", "model") count half
      if (content && named === content) s *= 1.5;  // its title names every thing asked about
      if ((built || PURPOSE.test(nq)) && f.built || contact && f.title === "Contact" || skill && f.skill) s *= 1.4;
      if (followup && f === last) s *= 1.6;
      return { f, s };
    }).sort((a, b) => b.s - a.s);
    const why = { groups: groups.map(g => [...g]), miss, slot, top3: scored.slice(0, 3).map(x => [x.f.title, +x.s.toFixed(2)]) };
    if (!groups.length && !miss && personal) return out({ f: facts[0], fs: [facts[0]], words: [], why });  // "what does he do?"
    let top = scored[0];
    if (!top.s || groups.length < miss) return out({ idk: true, why });
    const n = slot === "count" && (nq.match(/\b(?:how many|ilan|ilang|number of) (\w{3,})/) || [])[1];  // "how many clients": a number next to the word "clients"
    const nn = n && !STOP.has(n) && known(stem(n)) && stem(n).slice(0, 5);
    can.count = nn ? new RegExp(`\\d\\S* (\\S+ ){0,2}${nn}|${nn}\\w* (\\S+ ){0,3}\\d`, "i") : /\d/;
    if (slot && can[slot] && !can[slot].test(top.f.sents.join(" "))) {  // asks for a number, date or place the best fact doesn't hold
      const alt = scored.find(x => can[slot].test(x.f.sents.join(" ")));
      if (!alt || alt.s < top.s * .8) return out({ idk: true, why, slot });
      top = alt;
    }
    const fs = scored.filter(x => x.f.section === top.f.section && x.s >= top.s * .8).slice(0, 4).map(x => x.f);
    return out({ f: top.f, fs: fs.length > 1 && !followup && !slot ? fs : [top.f], words: groups.flatMap(g => [...g.keys()]), why });
  };
  window.askCharles = (q, why) => { const r = ask(q); return { title: r.idk ? null : r.f.title, ms: r.ms, ...(why && { why: r.why }) }; };  // for the test script
  window.askCharles.facts = facts.map(f => ({ title: f.title, sents: f.sents }));
  (window.requestIdleCallback || setTimeout)(() => del || table());
  for (const q of ["warm up", "where did he studdy", "hw to contcat", "how many mailboxes", "makakausap", "emailreplyai automaticaly", "linkd in grumadweyt", "who are his clints"]) ask(q);  // compile the hot paths before a visitor asks

  // what to say: the best one or two sentences of the matching fact, in page order
  const pick = (f, words) => {
    if (f.sents.length <= 2) return f.sents;
    const sc = f.sents.map((s, i) => [i, toks(s).reduce((a, t) => a + (words.includes(t) ? idf(t) : 0), 0)]);
    const best = sc.filter(x => x[1] > 0).sort((a, b) => b[1] - a[1]).slice(0, 2).map(x => x[0]).sort((a, b) => a - b);
    return (best.length ? best : [0, 1]).map(i => f.sents[i]);
  };

  // the terminal
  const $ = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const btn = $("button", "ask-open"); btn.type = "button"; btn.setAttribute("aria-expanded", "false"); btn.setAttribute("aria-controls", "ask");
  btn.innerHTML = '<span class="ask-dot" aria-hidden="true"></span>Ask about me';
  const box = $("section", "ask"); box.id = "ask"; box.hidden = true; box.setAttribute("aria-label", "Ask about Charles");
  box.innerHTML = `<header><span class="bebas">ASK ABOUT ME</span><span class="ask-sub">No AI. Search runs in your browser on this page's ${N} facts.</span><button type="button" class="ask-x" aria-label="Close">×</button></header>
    <div class="ask-log" role="log" aria-live="polite"></div>
    <div class="ask-chips"></div>
    <form><label for="ask-q" class="ask-p" aria-hidden="true">&gt;</label><input id="ask-q" autocomplete="off" spellcheck="false" maxlength="200" placeholder="Where did he study?" aria-label="Your question"><button class="ask-go">Ask</button></form>`;
  document.body.append(btn, box);
  const log = box.querySelector(".ask-log"), input = box.querySelector("input"), chips = box.querySelector(".ask-chips");
  ["What does he build?", "Where did he study?", "Any awards?", "How do I reach him?"].forEach(c => { const b = $("button", "", c); b.type = "button"; b.onclick = () => run(c); chips.append(b); });
  let typing = null;
  const type = (el, text) => new Promise(done => {
    if (still) { el.textContent = text; return done(); }
    let i = 0; const step = () => { i = Math.min(text.length, i + 3); el.textContent = text.slice(0, i); log.scrollTop = log.scrollHeight; i < text.length ? (typing = requestAnimationFrame(step)) : done(); };
    step();
  });
  const pulse = () => { const r = box.getBoundingClientRect(); dispatchEvent(new CustomEvent("folio:ask", { detail: { x: r.left + r.width / 2, y: r.top + 40 } })); };
  const run = async q => {
    q = q.trim(); if (!q) return;
    cancelAnimationFrame(typing); input.value = "";
    log.append($("p", "ask-me", "> " + q));
    const r = ask(q), a = $("div", "ask-a"); log.append(a); pulse();
    const body = $("p");
    if (r.idk) {
      a.append(body); await type(body, "That's not on this page, so I won't guess. Ask him directly: ");
      const m = $("a", "", mail.href.slice(7)); m.href = mail.href; body.append(m);
    } else {
      last = r.f;
      a.append($("p", "ask-ms", "Closest thing on the page:"), $("p", "ask-t", r.fs.length > 1 ? r.f.section.split(" ")[0] : r.f.title), body);
      await type(body, r.fs.length > 1 ? r.fs.map(f => f.title + (f.sents[0] && f.sents[0] !== f.title ? ": " + f.sents[0] : "")).join("\n") : pick(r.f, r.words).join(" "));
      const go = $("button", "ask-go-to", "Show me on the page"); go.type = "button";
      go.onclick = () => { r.f.el.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "center" }); r.f.el.classList.add("ask-lit"); setTimeout(() => r.f.el.classList.remove("ask-lit"), 1600); };
      a.append(go);
    }
    a.append($("p", "ask-ms", `${r.ms < .1 ? "<0.1" : r.ms.toFixed(1)} ms · 0 network requests`));
    log.scrollTop = log.scrollHeight;
  };
  box.querySelector("form").onsubmit = e => { e.preventDefault(); run(input.value); };
  const toggle = open => { box.hidden = !open; btn.setAttribute("aria-expanded", open); if (open) { input.focus(); pulse(); } else btn.focus(); };
  btn.onclick = () => toggle(box.hidden);
  box.querySelector(".ask-x").onclick = () => toggle(false);
  box.addEventListener("keydown", e => { if (e.key === "Escape") toggle(false); });
})();
