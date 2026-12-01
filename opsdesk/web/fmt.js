// Human formatting shared by the module pages: dates, labels, money, status pills.
const fmt = (() => {
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  const rel = new Intl.RelativeTimeFormat("en", {numeric: "auto", style: "narrow"});
  const abs = (d, withTime) => new Intl.DateTimeFormat("en", {
    month: "short", day: "numeric", ...(d.getFullYear() === new Date().getFullYear() ? {} : {year: "numeric"}),
    ...(withTime ? {hour: "numeric", minute: "2-digit"} : {}),
  }).format(d);
  // relative inside two days ("4m ago", "in 3d"), a short date beyond that; "-" when empty or unparseable
  const when = (iso, withTime = true) => {
    if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) return day(iso);  // a bare date is a day, not UTC midnight
    const d = new Date(iso);
    if (!iso || isNaN(d)) return "-";
    const s = (d - Date.now()) / 1000, a = Math.abs(s);
    if (a < 60) return "just now";
    if (a < 3600) return rel.format(Math.round(s / 60), "minute");
    if (a < 86400) return rel.format(Math.round(s / 3600), "hour");
    if (a < 172800) return rel.format(Math.round(s / 86400), "day");
    return abs(d, withTime);
  };
  const day = s => { const d = new Date(s + "T00:00"); return isNaN(d) ? String(s) : abs(d, false); };
  const label = s => { const t = String(s ?? "").replace(/_/g, " ").trim(); return (t.charAt(0).toUpperCase() + t.slice(1)).replace(/\bsms\b/i, "SMS"); };
  const money = (n, cur = "USD") => n == null || n === "" ? "-" : new Intl.NumberFormat("en", {style: "currency", currency: cur}).format(n);
  const usd4 = new Intl.NumberFormat("en", {style: "currency", currency: "USD", minimumFractionDigits: 4, maximumFractionDigits: 4});
  const cost = n => n == null ? "-" : n > 0 && n < 0.0001 ? "<$0.0001" : usd4.format(n);
  const secs = (ms, d = 1) => new Intl.NumberFormat("en", {style: "unit", unit: "second", unitDisplay: "narrow", maximumFractionDigits: d}).format(ms / 1000);
  const TONE = {
    ok: ["done", "approved", "sent", "handled", "accepted", "active", "completed"],
    wait: ["pending", "needs_answer", "waiting_approval", "viewed", "queued", "working", "requested", "snoozed"],
    bad: ["failed", "rejected", "declined", "error"],
  };
  const tone = s => Object.keys(TONE).find(k => TONE[k].includes(s)) || "";
  const pill = s => `<span class="pill ${tone(s)}">${esc(label(s))}</span>`;
  // morph(a, b): make a's subtree equal b's and touch only what differs, so a poll that brings nothing new mutates nothing.
  // Children carrying data-k are matched by key (new ones enter, gone ones fade out when a has data-leave, otherwise leave at once);
  // all other children are matched by position. Event handlers stay on the node they were set on: a handler may depend on the key only.
  const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const nextLive = n => { while (n && n._gone) n = n.nextSibling; return n; };
  function morph(a, b) {
    const want = [...b.childNodes];
    for (const {name, value} of [...b.attributes]) {
      if (name === "class") { const had = a.classList.contains("enter"); if (a.className.replace(/\s*\benter\b/, "") !== value) a.className = value + (had ? " enter" : ""); }
      else if (a.getAttribute(name) !== value) a.setAttribute(name, value);
    }
    for (const {name} of [...a.attributes]) if (!b.hasAttribute(name)) a.removeAttribute(name);
    if (want[0]?.dataset?.k != null) {
      const first = !a.querySelector(":scope > [data-k]");  // a fresh fill is not news: nothing enters
      const live = new Map([...a.children].filter(n => !n._gone).map(n => [n.dataset.k, n]));
      const keep = new Set(want.map(w => w.dataset.k));
      for (const n of live.values()) if (!keep.has(n.dataset.k)) n._gone = true;  // leavers are skipped as anchors below
      let cur = nextLive(a.firstChild);
      for (const w of want) {
        let n = live.get(w.dataset.k);
        live.delete(w.dataset.k);
        if (n) morph(n, w); else {
          n = w;
          if (!first) {
            n.classList.add("enter");  // target check: .answer and .gatebar inside fire their own animationend
            n.addEventListener("animationend", e => { if (e.target === n) n.classList.remove("enter"); });
          }
        }
        if (n === cur) cur = nextLive(cur.nextSibling); else a.insertBefore(n, cur);
      }
      for (const n of live.values()) {
        if (!a.hasAttribute("data-leave") || reduced()) { n.remove(); continue; }
        n._gone = true; n.classList.add("leave"); setTimeout(() => n.remove(), 240);
      }
      return;
    }
    const have = [...a.childNodes];
    for (let i = 0; i < Math.max(have.length, want.length); i++) {
      const x = have[i], w = want[i];
      if (!w) x.remove();
      else if (!x) a.append(w);
      else if (x.nodeName !== w.nodeName) x.replaceWith(w);
      else if (x.nodeType === 3) { if (x.nodeValue !== w.nodeValue) x.nodeValue = w.nodeValue; }
      else morph(x, w);
    }
  }
  const patch = (a, html) => { const b = a.cloneNode(false); b.innerHTML = html; morph(a, b); };
  return {esc, when, day, label, money, cost, secs, pill, morph, patch};
})();
