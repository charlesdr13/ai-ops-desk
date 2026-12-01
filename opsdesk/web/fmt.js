// Human formatting shared by the module pages: dates, labels, money, status pills.
const fmt = (() => {
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  const rel = new Intl.RelativeTimeFormat("en", {numeric: "auto", style: "short"});
  const abs = (d, withTime) => new Intl.DateTimeFormat("en", {
    month: "short", day: "numeric", ...(d.getFullYear() === new Date().getFullYear() ? {} : {year: "numeric"}),
    ...(withTime ? {hour: "numeric", minute: "2-digit"} : {}),
  }).format(d);
  // relative inside two days ("4 min ago", "in 3 days"), a short date beyond that; "-" when empty or unparseable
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
  const TONE = {
    ok: ["done", "approved", "sent", "handled", "accepted", "active", "completed"],
    wait: ["pending", "needs_answer", "waiting_approval", "viewed", "queued", "working", "requested", "snoozed"],
    bad: ["failed", "rejected", "declined", "error"],
  };
  const tone = s => Object.keys(TONE).find(k => TONE[k].includes(s)) || "";
  const pill = s => `<span class="pill ${tone(s)}">${esc(label(s))}</span>`;
  return {esc, when, day, label, money, pill};
})();
