"""The lost grid of the reference-grid paper's case 1 (2026-11-19, the papers
round): load case1_AR.ifc through the numbered model-set button 1, switch
Lines (test) on and check the 20 dashed "grid-lost:" lines from the line
sidecar; Refer one Grid Binding axis record and the off-axis record (camera and
colours only; no Accept/Reject) and save a screenshot.

Skips (still exits 0) when the server has no model set 1, or case 1 has no
grid_binding records (run scripts/recognize_intents.py --categories
grid_binding on it first).
"""
import json, os, sys, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import BASE_URL, CHROMIUM_ARGS
from playwright.sync_api import sync_playwright

API = BASE_URL.rstrip("/")
CASE1_KEY = "dbaad8fc39413bb6"
V = "#viewerContainer1"
SHOT = os.environ.get("BI2M_E2E_SHOT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "paper_grid_case1.png"))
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
if status != 200 or not sets or not any(s["id"] == "1" for s in sets.get("sets", [])):
    print("  [SKIP] no model set 1 on this server"); done()
status, shard = get_json(f"{API}/res/intents/{CASE1_KEY}.json")
records = [i for i in (shard or {}).get("intents", []) if i["provenance"]["detector"] == "grid_binding"]
if not records:
    print("  [SKIP] case 1 has no grid_binding records"); done()
axes = [r for r in records if r["type"] == "grid_axis_binding"]
off = [r for r in records if r["type"] == "grid_off_axis"]

MODS = """
  const pick = (re, fallback) => performance.getEntriesByType('resource').map(e => e.name).filter(n => re.test(n)).pop() || fallback;
  const { viewerData } = await import(pick(/\\/viewerRegistry\\.js(\\?|$)/, '/viewerRegistry.js'));
  const lines = await import(pick(/\\/views\\/lines\\.js(\\?|$)/, '/views/lines.js'));
  const world = viewerData[0].world;"""

with sync_playwright() as p:
    b = p.chromium.launch(args=CHROMIUM_ARGS)
    pg = b.new_page(viewport={"width": 1500, "height": 950})
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: m.type == "error" and errs.append(m.text))
    pg.goto(BASE_URL, wait_until="networkidle")
    pg.wait_for_selector("#model-set-btn-1", timeout=20000)
    pg.click("#model-set-btn-1")
    pg.wait_for_selector(f'#model-sets-flyout .library-models-item[data-file-key="{CASE1_KEY}"]', timeout=120000)
    pg.click(f'#model-sets-flyout .library-models-item[data-file-key="{CASE1_KEY}"]')
    pg.wait_for_selector(f"{V}.has-model", timeout=240000)
    pg.wait_for_selector(f"{V} .intent-row", timeout=180000, state="attached")
    pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(1500)

    pg.click(f"{V} .viewer-lines-btn"); pg.wait_for_timeout(1500)
    lost = pg.evaluate("async () => {" + MODS + """
      return lines.listLines(world).filter(l => l.id.startsWith('grid-lost:'))
        .map(l => ({ id: l.id, dashed: !!l.spec.style.dashed, family: l.spec.meta.family })); }""")
    check("Lines on draws the 20 lost-grid lines, dashed, family declared-lost",
          len(lost) == 20 and all(l["dashed"] and l["family"] == "declared-lost" for l in lost), f"{len(lost)} lines")

    section = pg.locator(f"{V} details:has(> summary .intent-category-label:text-is('Grid Binding'))")
    check("a 'Grid Binding' category is listed", section.count() == 1)
    if section.count() == 1:
        if not section.evaluate("el => el.open"):
            section.locator("> summary").click(); pg.wait_for_timeout(300)
        check("one row per axis record plus the off-axis record",
              section.locator(".intent-row").count() == len(axes) + len(off), f"{section.locator('.intent-row').count()} rows")
        check("the off-axis row carries the issue badge",
              section.locator(f'.intent-row[data-intent-id="{off[0]["id"]}"] .intent-issue-badge').count() == 1 if off else False)
        for record in (max(axes, key=lambda r: len(r["members"])), off[0] if off else None):
            if record is None:
                continue
            pg.evaluate("(id) => { const row = document.querySelector(`#viewerContainer1 .intent-row[data-intent-id=\"${id}\"]`); row?.scrollIntoView({ block: 'center' }); }", record["id"])
            pg.click(f'{V} .intent-row[data-intent-id="{record["id"]}"] .intent-refer-btn')
            pg.wait_for_selector(f'{V} .intent-row[data-intent-id="{record["id"]}"][data-refer-status="done"]', timeout=60000)
            pg.wait_for_timeout(800)
        check("Refer on an axis record and on the off-axis record settles", True)
    os.makedirs(os.path.dirname(SHOT), exist_ok=True)
    pg.screenshot(path=SHOT)
    known = lambda e: "shader" in e.lower() or "GL_INVALID" in e or "removeEntry" in e
    check("no console or page errors", not [e for e in errs if not known(e)], "; ".join(errs[:2]))
    b.close()
done()
