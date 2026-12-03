"""Static checks on the web UI: one hire link, theme set before paint, module pages open inside the shell."""
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "opsdesk" / "web"
PAGES = sorted(WEB.glob("*.html"))
MODULES = [p for p in PAGES if p.name not in ("index.html", "app.html")]  # index.html is the portfolio, app.html the shell


def test_hire_url_lives_only_in_the_portfolio_and_the_shell():
    hits = {p.name for p in [*PAGES, *WEB.glob("*.js")] for line in p.read_text().splitlines() if "linkedin.com/in/" in line}
    assert hits == {"index.html", "app.html"}


def test_every_page_sets_the_theme_before_the_stylesheet():
    for p in [p for p in PAGES if p.name != "index.html"]:  # the portfolio home is always dark
        s = p.read_text()
        assert 'localStorage.getItem("opsdesk.theme")' in s, p.name
        assert s.index("opsdesk.theme") < s.index("/style.css"), p.name


def test_module_pages_opened_alone_go_to_the_shell():
    for p in MODULES:
        assert 'if (self === top) location.replace("/app.html#"' in p.read_text(), p.name


def test_no_page_hardcodes_a_colour_inline():
    for p in PAGES:
        assert 'style="color' not in p.read_text() and 'style="background' not in p.read_text(), p.name


def test_fmt_helpers_in_node():
    import os, shutil, subprocess
    import pytest
    if not shutil.which("node"):
        pytest.skip("node not installed")
    check = """
const a = require("assert");
const ago = new Date(Date.now() - 5 * 60e3).toISOString().replace("Z", "+00:00");
a.strictEqual(fmt.when(ago), "5m ago");
a.strictEqual(fmt.when(""), "-");
a.ok(!/PM|AM/.test(fmt.when("2027-06-15")), "a bare date shows no time");
a.strictEqual(fmt.label("out_of_office"), "Out of office");
a.strictEqual(fmt.label("sms"), "SMS");
a.strictEqual(fmt.money(425), "$425.00");
a.strictEqual(fmt.cost(0.0731), "$0.0731");
a.strictEqual(fmt.cost(0.00001), "<$0.0001");
a.strictEqual(fmt.secs(3400), "3.4s");
a.ok(fmt.pill("<b>").includes("&lt;b&gt;"));
"""
    src = (WEB / "fmt.js").read_text() + check
    for tz in ("UTC", "America/Los_Angeles", "Asia/Tokyo"):
        r = subprocess.run(["node", "-e", src], capture_output=True, text=True, env={**os.environ, "TZ": tz})
        assert r.returncode == 0, (tz, r.stderr)


def test_motion_is_one_token_system_and_reduced_motion_turns_it_off():
    import re
    css = (WEB / "style.css").read_text()
    for token in ("--dur-1: 120ms", "--dur-2: 180ms", "--dur-3: 240ms", "--ease: cubic-bezier(.2, .8, .2, 1)"):
        assert token in css, token
    block = css[css.index("@media (prefers-reduced-motion: reduce)"):]
    assert re.search(r"animation:\s*none\s*!important", block) and re.search(r"transition-property:[^;]*!important", block)
    # every transition goes through the duration tokens
    for line in css.splitlines():
        if "transition:" in line and "none" not in line:
            assert "var(--dur-" in line, line


def test_morph_leaver_is_not_an_anchor_and_enter_ends():
    import shutil, subprocess
    import pytest
    if not shutil.which("node"):
        pytest.skip("node not installed")
    check = """
const a = require("assert");
globalThis.matchMedia = () => ({matches: false});
class N {
  constructor(k, leave) { this.dataset = {k}; this.childNodes = []; this.attributes = []; this.leave = leave; this.parentNode = null; this.nodeType = 1; this.nodeName = "LI"; this.cls = new Set(); this.l = []; this.moves = 0; }
  get classList() { const c = this.cls; return {add: x => c.add(x), remove: x => c.delete(x), contains: x => c.has(x)}; }
  get children() { return this.childNodes; }
  get firstChild() { return this.childNodes[0] ?? null; }
  get nextSibling() { const c = this.parentNode.childNodes; return c[c.indexOf(this) + 1] ?? null; }
  hasAttribute(n) { return n === "data-leave" && !!this.leave; }
  querySelector() { return this.childNodes.find(c => c.dataset.k != null) ?? null; }
  addEventListener(t, f) { this.l.push(f); }
  remove() { if (this.parentNode) this.parentNode.childNodes.splice(this.parentNode.childNodes.indexOf(this), 1); this.parentNode = null; }
  insertBefore(n, ref) { n.remove(); n.moves++; const c = this.childNodes; c.splice(ref ? c.indexOf(ref) : c.length, 0, n); n.parentNode = this; }
  append(n) { this.insertBefore(n, null); }
}
const list = (leave, ...ks) => { const n = new N("root", leave); ks.forEach(k => n.append(new N(k))); n.childNodes.forEach(c => (c.moves = 0)); return n; };
const keys = n => n.childNodes.map(c => c.dataset.k).join("");
const box = list(true);
fmt.morph(box, list(true, "A", "B", "C"));
a.ok(box.childNodes.every(n => !n.cls.has("enter")), "the first fill enters nothing");
box.childNodes.forEach(n => (n.moves = 0));
fmt.morph(box, list(true, "B", "C", "D"));  // A leaves, D arrives
a.strictEqual(keys(box), "ABCD");  // the leaver stays in place while it fades
a.strictEqual(box.childNodes.slice(1, 3).map(n => n.moves).join(), "0,0", "kept rows are not moved past the leaver");
const d = box.childNodes[3];
a.ok(d.cls.has("enter"));
d.l.forEach(f => f({target: new N("inner")}));
a.ok(d.cls.has("enter"), "a child's animationend does not end the row's enter");
d.l.forEach(f => f({target: d}));
a.ok(!d.cls.has("enter"), "enter is removed once it has played");
"""
    r = subprocess.run(["node", "-e", (WEB / "fmt.js").read_text() + check], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_no_page_uses_a_native_dialog():
    for p in [*PAGES, *WEB.glob("*.js")]:
        s = p.read_text()
        assert not any(d in s for d in ("alert(", "prompt(", "confirm(")), p.name


def test_every_module_page_has_a_main_landmark_and_the_woff2_preload():
    for p in MODULES:
        s = p.read_text()
        assert "<main" in s, p.name
        assert "Figtree.ttf" not in s, p.name


def test_desk_queue_shows_only_seed_and_own_tickets():
    s = (WEB / "desk.html").read_text()
    assert 't.source === "seed" || mine.has(t.id)' in s  # the board
    assert 't.source !== "seed" && !mine.has(t.id)' in s  # a stored or clicked id is checked too
    assert 'localStorage.setItem("desk.mine"' in s


def test_home_is_the_portfolio_with_the_live_app_inside():
    from fastapi.testclient import TestClient
    from opsdesk.app import create_app

    c = TestClient(create_app())
    home = c.get("/").text
    assert 'src="/app.html"' in home  # the whole app runs in the page, same origin, so visitor privacy is unchanged
    assert 'aria-label="Full stack developer"' in home
    assert "linkedin.com/in/charlesadrieldelrosario" in home
    for fact in ("Microchip Technology", "Cum laude", "SAGE_sample-code", "mailto:"):  # facts carried over from the 2024 portfolio
        assert fact in home, fact
    assert 'location.replace("/app.html" + location.hash)' in home  # links shared as /#gate.html still reach the module
    assert "/api/modules" in c.get("/app.html").text  # the shell still builds its nav from the modules
    ask = c.get("/ask.js")
    assert 'src: "/ask.js"' in home and ask.status_code == 200
    assert "fetch(" not in ask.text and "XMLHttpRequest" not in ask.text  # the ask bot never sends a question anywhere
