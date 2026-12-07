"""Imported issues in the viewer (2026-11-19, the papers round): load p3's
initial model through the numbered model-set button 3, and check the
"Imported Issues" category - an issue badge on every row, the measured vs
required line, and the metrics list that opens with the evidence. Refers one
issue (camera and colours only; no Accept/Reject) and saves a screenshot.

Skips (still exits 0) when the server has no model sets, or a0.ifc has no
issue_import records (run scripts/recognize_intents.py --categories
issue_import on it first).
"""
import json, os, sys, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import BASE_URL, CHROMIUM_ARGS
from playwright.sync_api import sync_playwright

API = BASE_URL.rstrip("/")
A0_KEY = "8a7a45c0dca2b889"
V = "#viewerContainer1"
SHOT = os.environ.get("BI2M_E2E_SHOT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "paper_issues_013.png"))
res = []
def check(n, ok, d=""):
    res.append(ok); print(f"  [{'PASS' if ok else 'FAIL'}] {n}" + (f" - {d}" if d else ""))
def done():
    print(f"\n{sum(res)}/{len(res)} checks passed"); sys.exit(0 if all(res) else 1)
def get_json(url):
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return r.status, json.loads(r.read()) if "json" in (r.headers.get("Content-Type") or "") else None
    except urllib.error.HTTPError as e:
        return e.code, None

status, sets = get_json(f"{API}/api/model-sets")
if status != 200 or not sets or not any(s["id"] == "3" for s in sets.get("sets", [])):
    print("  [SKIP] no model set 3 on this server"); done()
status, shard = get_json(f"{API}/res/intents/{A0_KEY}.json")
issues = [i for i in (shard or {}).get("intents", []) if i["provenance"]["detector"] == "issue_import"]
if not issues:
    print("  [SKIP] a0.ifc has no issue_import records"); done()

with sync_playwright() as p:
    b = p.chromium.launch(args=CHROMIUM_ARGS)
    pg = b.new_page(viewport={"width": 1500, "height": 950})
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: m.type == "error" and errs.append(m.text))
    pg.goto(BASE_URL, wait_until="networkidle")
    pg.wait_for_selector("#model-set-btn-3", timeout=20000)
    pg.click("#model-set-btn-3")
    pg.wait_for_selector(f'#model-sets-flyout .library-models-item[data-file-key="{A0_KEY}"]', timeout=120000)
    pg.click(f'#model-sets-flyout .library-models-item[data-file-key="{A0_KEY}"]')
    pg.wait_for_selector(f"{V}.has-model", timeout=240000)
    pg.wait_for_selector(f"{V} .intent-row", timeout=180000, state="attached")
    pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(1500)

    section = pg.locator(f"{V} details:has(> summary .intent-category-label:text-is('Imported Issues'))")
    check("an 'Imported Issues' category is listed", section.count() == 1)
    if section.count() != 1:
        b.close(); done()
    if not section.evaluate("el => el.open"):
        section.locator("> summary").click(); pg.wait_for_timeout(300)
    rows = section.locator(".intent-row")
    check("one row per imported issue", rows.count() == len(issues), f"{rows.count()} rows, {len(issues)} records")
    check("every row carries the issue badge", section.locator(".intent-issue-badge").count() == rows.count())
    row013 = section.locator(".intent-row:has(.intent-label:text-matches('Conference Room 013'))")
    measure = row013.locator(".intent-measure").text_content() if row013.count() else ""
    check("room 013 shows measured against required", measure == "number of exits: 1 (required 2)", measure)
    row013.locator(".intent-evidence").click(); pg.wait_for_timeout(200)
    metrics = row013.locator(".intent-metrics")
    check("its metrics open with the evidence and name the clause",
          metrics.is_visible() and "clause" in metrics.text_content() and "IBC 1006.2.1" in metrics.text_content(),
          (metrics.text_content() or "")[:80])

    # Lines (test) on, then Refer: the issue's neighbourhood segments
    # (views/intentLines.js NEIGHBOURHOOD_TYPES) are drawn under refer:.
    pg.click(f"{V} .viewer-lines-btn"); pg.wait_for_timeout(500)
    row013.locator(".intent-refer-btn").click()
    pg.wait_for_selector(f'{V} .intent-row[data-refer-status="done"]', timeout=60000)
    pg.wait_for_timeout(1500)
    mods = """
      const pick = (re, fallback) => performance.getEntriesByType('resource').map(e => e.name).filter(n => re.test(n)).pop() || fallback;
      const { viewerData } = await import(pick(/\\/viewerRegistry\\.js(\\?|$)/, '/viewerRegistry.js'));
      const lines = await import(pick(/\\/views\\/lines\\.js(\\?|$)/, '/views/lines.js'));
      const world = viewerData[0].world;"""
    segs = pg.evaluate("async () => {" + mods + """
      return lines.listLines(world).filter(l => l.id.startsWith('refer:') && l.spec.meta.shape === 'neighbour')
        .map(l => ({ role: l.spec.meta.role, color: l.spec.style.color })); }""")
    r013 = next(i for i in issues if "Conference Room 013" in i["label"])
    related = [m for m in r013["members"] if m["role"] in ("bounding", "hosted", "adjacent")]
    colours = {"bounding": "#f59e0b", "hosted": "#fcd34d", "adjacent": "#fde68a"}
    check("Refer with Lines on draws one segment per related member, in its role colour",
          len(segs) == len(related) and all(s["color"] == colours[s["role"]] for s in segs),
          f"{len(segs)} segments for {len(related)} members")
    os.makedirs(os.path.dirname(SHOT), exist_ok=True)
    pg.screenshot(path=SHOT)
    check("referring the issue settles", True, SHOT)
    known = lambda e: "shader" in e.lower() or "GL_INVALID" in e or "removeEntry" in e
    check("no console or page errors", not [e for e in errs if not known(e)], "; ".join(errs[:2]))
    b.close()
done()
