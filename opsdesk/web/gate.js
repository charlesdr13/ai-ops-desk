const $ = id => document.getElementById(id);
const esc = fmt.esc;
const api = (path, opts) => fetch("/api/gate" + path, opts).then(async r => {
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
});
const TOOL = {"desk.create_note": "Save a note"}, AGENT = {ops: "Operations", copy: "Copy", research: "Research", support: "Support"};
const who = a => String(a).startsWith("desk:") ? (AGENT[a.slice(5)] || fmt.label(a.slice(5))) + " agent" : fmt.label(a);
const val = v => typeof v === "object" ? JSON.stringify(v) : v;
const LIMIT = {approved: 5, audit: 20};
// page state the 3s poll must not lose: the card in a confirm step, the busy card, the list toggles, opened details
const ask = new Map(), busy = new Set(), all = {approved: false, audit: false}, raw = new Set();
let pollFailed = false, sampleSent = 0;  // when the sample went out; 0 = not sent
// one click to something to approve: a real Desk request whose draft lands here (a new visitor has nothing waiting)
const SAMPLE = "We run 3 dental clinics and about 20% of patients no-show. Make a plan to fix it and save it as a note.";

function card(a) {
  const id = a.id, dis = busy.has(id) ? ' disabled aria-busy="true"' : "", btn = (d, cls, text) => `<button${cls ? ` class="${cls}"` : ""} data-do="${d}" data-id="${id}"${dis}>${text}</button>`;
  if ((ask.get(id) === "reject" && a.status !== "pending") || (ask.get(id) === "rollback" && a.status !== "approved")) ask.delete(id);  // decided elsewhere meanwhile
  const row = ask.get(id) === "reject"
    ? `<input class="reason" aria-label="Reason (optional)" placeholder="Reason (optional)…"${dis}>${btn("reject-confirm", "danger", "Confirm reject")}${btn("cancel", "secondary", "Cancel")}`
    : ask.get(id) === "rollback"
      ? `<span>Undo #${id}? This removes the saved change.</span>${btn("rollback", "danger", "Undo")}${btn("cancel", "secondary", "Cancel")}`
      : a.status === "pending" ? btn("approve", "", "Approve") + btn("reject", "secondary", "Reject")
      : a.undo ? btn("rollback-ask", "danger", "Undo") : "";
  const args = a.args || {}, rest = Object.entries(args).filter(([k, v]) => k !== "text" && v != null);
  return `<div class="card" data-k="${id}"><div class="head"><b>${esc(TOOL[a.tool] || fmt.label(String(a.tool).split(".").pop()))}</b>${fmt.pill(a.status)}</div>
    <p class="muted">#${id} · asked by ${esc(who(a.actor))} · ${esc(fmt.when(a.created_at))}</p>
    ${args.text ? `<div class="doc">${esc(args.text)}</div>` : ""}${rest.length ? `<dl>${rest.map(([k, v]) => `<dt>${esc(fmt.label(k))}</dt><dd>${esc(val(v))}</dd>`).join("")}</dl>` : ""}
    <details data-id="${id}"${raw.has(id) ? " open" : ""}><summary>Technical details</summary><pre>${esc(JSON.stringify(a.args, null, 2))}</pre></details><div class="row">${row}</div></div>`;
}

// the first LIMIT rows, then a button that shows the rest
function more(list, n) {
  const b = $("more-" + list), text = n > LIMIT[list] ? (all[list] ? "Show fewer" : `Show all (${n})`) : "";
  if (b.hidden !== !text) b.hidden = !text;
  if (text && b.textContent !== text) b.textContent = text;
}
const part = (list, rows) => (all[list] ? rows : rows.slice(0, LIMIT[list]));
const flat = d => Object.entries(d || {}).flatMap(([k, v]) => v == null ? [] : typeof v === "object" ? flat(v) : [[k, v]]);
const detail = d => flat(d).map(([k, v]) => k === "tool" ? "Wants to: " + (TOOL[v] || fmt.label(String(v).split(".").pop())) : fmt.label(k) + ": " + v).join(" · ") || "-";

async function refresh() {
  try {
    const [p, ap, au] = await Promise.all([api("/pending"), api("/approved"), api("/audit")]);
    // keyed by id: a poll that brings nothing new changes nothing, a new card enters, a decided one fades out
    if (p.length) sampleSent = 0;
    else if (sampleSent && Date.now() - sampleSent > 90e3) { sampleSent = 0; $("err").textContent = "The sample request has not reached approval yet. See it on the Desk, or try again."; }
    fmt.patch($("pending"), p.map(card).join("") || (sampleSent
      ? '<p class="muted" data-k="sent" role="status">An AI agent is drafting a plan for the dental clinic. It shows up here in a few seconds.</p>'
      : '<div class="card try" data-k="none"><p>Nothing is waiting. Send a sample request and an AI agent drafts a plan for a dental clinic with too many no-shows. It lands here for you to approve or reject.</p><button data-do="sample">Send a sample request</button></div>'));
    fmt.patch($("approved"), part("approved", ap).map(card).join("") || '<p class="muted" data-k="none">Nothing approved yet.</p>');
    more("approved", ap.length);
    fmt.patch($("audit"), "<thead><tr><th>When</th><th>Request</th><th>What happened</th><th>By</th><th>Detail</th></tr></thead><tbody>" +
      (part("audit", au).map(e => `<tr data-k="${e.id}"><td class="nowrap">${esc(fmt.when(e.created_at))}</td><td>#${e.action_id}</td><td>${fmt.pill(e.event)}</td><td>${esc(who(e.actor))}</td><td>${esc(detail(e.detail))}</td></tr>`).join("")
        || '<tr data-k="none"><td class="muted" colspan="5">Nothing yet. Every request, approval, rejection and undo is recorded here.</td></tr>') + "</tbody>");
    more("audit", au.length);
    document.querySelectorAll("[data-late]").forEach(n => n.hidden = false);  // the sections under the waiting list appear with it, so nothing visible is pushed down
    if (pollFailed) { pollFailed = false; $("err").textContent = ""; }
  } catch (e) { pollFailed = true; $("err").textContent = "Could not reach the server (" + e.message + "). Retrying every 3 seconds."; }
}

document.addEventListener("toggle", e => { const id = Number(e.target.dataset?.id); if (id) e.target.open ? raw.add(id) : raw.delete(id); }, true);
document.addEventListener("keydown", e => {
  if (!e.target.matches?.("input.reason")) return;
  if (e.key === "Enter") e.target.closest(".card").querySelector('[data-do="reject-confirm"]').click();
  else if (e.key === "Escape") e.target.closest(".card").querySelector('[data-do="cancel"]').click();
});
document.addEventListener("click", async ev => {
  const b = ev.target.closest("button[data-do]");
  if (!b) return;
  const d = b.dataset.do, id = Number(b.dataset.id), c = b.closest(".card");
  if (d === "more") { all[b.dataset.list] = !all[b.dataset.list]; return refresh(); }
  if (d === "sample") {
    if (sampleSent) return;
    sampleSent = Date.now(); b.disabled = true; b.setAttribute("aria-busy", "true");  // set first: a poll repaint during the POST shows the waiting line, not a fresh button
    try {
      const r = await fetch("/api/desk/requests", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({text: SAMPLE})});
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
      const {ticket_id} = await r.json();
      try { const m = JSON.parse(localStorage.getItem("desk.mine") || "[]"); localStorage.setItem("desk.mine", JSON.stringify([...m, ticket_id].slice(-50))); } catch {}  // the Desk lists it as this visitor's own
      $("err").textContent = "";
    } catch (e) { $("err").textContent = "Could not send the sample request (" + e.message + "). Try again."; sampleSent = 0; b.disabled = false; b.removeAttribute("aria-busy"); }
    return refresh();
  }
  if (d === "reject" || d === "rollback-ask" || d === "cancel") {  // inline steps: no dialog
    d === "cancel" ? ask.delete(id) : ask.set(id, d === "reject" ? "reject" : "rollback");
    await refresh();
    c.querySelector(d === "reject" ? "input" : d === "cancel" ? '[data-do="reject"], [data-do="rollback-ask"]' : '[data-do="cancel"]')?.focus();
    return;
  }
  const verb = d === "reject-confirm" ? "reject" : d, opts = {method: "POST"};
  if (verb === "reject") Object.assign(opts, {headers: {"Content-Type": "application/json"}, body: JSON.stringify({reason: c.querySelector("input.reason").value})});
  busy.add(id);
  c.querySelectorAll("button, input").forEach(x => x.disabled = true);  // no second click while the request is out
  let failed = false;
  try { await api(`/${id}/${verb}`, opts); ask.delete(id); $("err").textContent = ""; }
  catch (e) { failed = true; $("err").textContent = e.message + ". Nothing changed. Try again."; }
  busy.delete(id);
  await refresh();
  // the clicked button is gone: focus the next waiting card, else the heading
  (failed ? c.querySelector("button, input") : $("pending").querySelector(".card:not(.leave) button") || $("h-pending"))?.focus();
});

refresh();
setInterval(refresh, 3000);
