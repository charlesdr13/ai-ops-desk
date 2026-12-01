"""Static checks on the web UI: one hire link, theme set before paint, module pages open inside the shell."""
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "opsdesk" / "web"
PAGES = sorted(WEB.glob("*.html"))
MODULES = [p for p in PAGES if p.name != "index.html"]


def test_hire_url_is_defined_once():
    hits = [p.name for p in [*PAGES, *WEB.glob("*.js")] for line in p.read_text().splitlines() if "github.com/charlesdr13" in line]
    assert hits == ["index.html"]


def test_every_page_sets_the_theme_before_the_stylesheet():
    for p in PAGES:
        s = p.read_text()
        assert 'localStorage.getItem("opsdesk.theme")' in s, p.name
        assert s.index("opsdesk.theme") < s.index("/style.css"), p.name


def test_module_pages_opened_alone_go_to_the_shell():
    for p in MODULES:
        assert 'if (self === top) location.replace("/#"' in p.read_text(), p.name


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
a.strictEqual(fmt.when(ago), "5 min. ago");
a.strictEqual(fmt.when(""), "-");
a.ok(!/PM|AM/.test(fmt.when("2027-06-15")), "a bare date shows no time");
a.strictEqual(fmt.label("out_of_office"), "Out of office");
a.strictEqual(fmt.label("sms"), "SMS");
a.strictEqual(fmt.money(425), "$425.00");
a.ok(fmt.pill("<b>").includes("&lt;b&gt;"));
"""
    src = (WEB / "fmt.js").read_text() + check
    for tz in ("UTC", "America/Los_Angeles", "Asia/Tokyo"):
        r = subprocess.run(["node", "-e", src], capture_output=True, text=True, env={**os.environ, "TZ": tz})
        assert r.returncode == 0, (tz, r.stderr)
