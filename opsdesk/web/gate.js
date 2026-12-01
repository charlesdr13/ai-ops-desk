const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const api = (path, opts) => fetch("/api/gate" + path, opts).then(async r => {
  if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
  return r.json();
});

function card(a) {
  const btns = a.status === "pending"
    ? `<button data-do="approve" data-id="${a.id}">Approve</button><button class="secondary" data-do="reject" data-id="${a.id}">Reject</button>`
    : a.undo ? `<button class="secondary" data-do="rollback" data-id="${a.id}">Roll back</button>` : "";
  return `<div class="card"><b>${esc(a.tool)}</b> <span class="muted">#${a.id}, asked by ${esc(a.actor)}, ${esc(fmt.when(a.created_at))}</span> ${fmt.pill(a.status)}
    <pre>${esc(JSON.stringify(a.args, null, 2))}</pre><div class="row">${btns}</div></div>`;
}

async function refresh() {
  try {
    const [p, ap, au] = await Promise.all([api("/pending"), api("/approved"), api("/audit")]);
    $("pending").innerHTML = p.map(card).join("") || '<p class="muted">Nothing waiting.</p>';
    $("approved").innerHTML = ap.map(card).join("") || '<p class="muted">Nothing approved yet.</p>';
    $("audit").innerHTML = "<tr><th>When</th><th>Action</th><th>Event</th><th>By</th><th>Detail</th></tr>" +
      au.map(e => `<tr><td class="nowrap">${esc(fmt.when(e.created_at))}</td><td>#${e.action_id}</td><td>${fmt.pill(e.event)}</td><td>${esc(e.actor)}</td><td>${esc(JSON.stringify(e.detail))}</td></tr>`).join("");
    $("err").textContent = "";
  } catch (e) { $("err").textContent = "Error: " + e.message; }
}

document.addEventListener("click", async ev => {
  const b = ev.target.closest("button[data-do]");
  if (!b) return;
  const opts = {method: "POST"};
  if (b.dataset.do === "reject") {
    const reason = prompt("Reason for rejecting?");
    if (reason === null) return;
    Object.assign(opts, {headers: {"Content-Type": "application/json"}, body: JSON.stringify({reason})});
  }
  try { await api(`/${b.dataset.id}/${b.dataset.do}`, opts); } catch (e) { alert(e.message); }
  refresh();
});

refresh();
setInterval(refresh, 3000);
