"""Numbered model sets (2026-11-19): one sidebar button per set the server
configures (BI2M_MODEL_SETS -> sets.json, server/modelSets.mjs), labelled with
the set's id, its title as the tooltip, placed right under Examples and
Library. Each opens a popover listing that set's models grouped by subfolder,
with a filter box; picking one loads it like a library model. Read-only: no
upload, tiling, recognition, Accept or Reject.

Skips (still exits 0) when the server has no model sets, so the suite stays
green on a machine without them.
"""
import os, re, sys, json, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import BASE_URL, CHROMIUM_ARGS

API = BASE_URL.rstrip("/")
from playwright.sync_api import sync_playwright

V = "#viewerContainer1"
res = []
def check(n, ok, d=""):
    res.append(ok); print(f"  [{'PASS' if ok else 'FAIL'}] {n}" + (f" - {d}" if d else ""))

def get(url):
    try:
        with urllib.request.urlopen(url, timeout=600) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()

def done():
    print(f"\n{sum(res)}/{len(res)} checks passed"); sys.exit(0 if all(res) else 1)

status, hdrs, body = get(f"{API}/api/model-sets")
if "json" not in (hdrs.get("Content-Type") or ""):
    print("  [SKIP] /api/model-sets is not served by this server (restart needed?)"); done()
if status == 404:
    print("  [SKIP] no model sets configured on this server"); done()
sets = json.loads(body)["sets"]
check("route lists the configured sets", status == 200 and len(sets) > 0, str([(s["id"], s["title"]) for s in sets]))

# Every set's list. The first listing hashes a set once (minutes for GBs),
# so it is fetched here, before the browser, with a long timeout.
listed = {}
for s in sets:
    st, _, b = get(f"{API}/api/model-sets?set={s['id']}")
    listed[s["id"]] = json.loads(b)
    files = [f for g in listed[s["id"]]["groups"] for f in g["files"]]
    check(f"set {s['id']} lists content-keyed models",
          st == 200 and files and all(re.fullmatch(r"[0-9a-f]{16}", f["fileKey"]) and f["fileName"].endswith(".ifc") and f["sizeBytes"] > 0 for f in files),
          f"{len(files)} models in groups {[g['label'] or '(flat)' for g in listed[s['id']]['groups']]}")

first = sets[0]; target = listed[first["id"]]["groups"][0]["files"][0]
st, h, data = get(f"{API}/api/model-sets?set={first['id']}&fileKey={target['fileKey']}")
check("route streams a model by content key and confirms the key",
      st == 200 and len(data) == target["sizeBytes"] and h.get("X-Content-Key") == target["fileKey"], f"{target['fileName']} {len(data)} bytes")
check("route refuses a malformed key", get(f"{API}/api/model-sets?set={first['id']}&fileKey=../../etc/passwd")[0] == 400)
check("route refuses a key that is not in the set", get(f"{API}/api/model-sets?set={first['id']}&fileKey=0000000000000000")[0] == 404)
check("route refuses an unknown set", get(f"{API}/api/model-sets?set=nope")[0] == 404)
if len(sets) > 1:
    other = listed[sets[1]["id"]]["groups"][0]["files"][0]["fileKey"]
    if other not in {f["fileKey"] for g in listed[first["id"]]["groups"] for f in g["files"]}:
        check("route refuses another set's model", get(f"{API}/api/model-sets?set={first['id']}&fileKey={other}")[0] == 404)

with sync_playwright() as p:
    b = p.chromium.launch(args=CHROMIUM_ARGS)
    pg = b.new_page(viewport={"width": 1400, "height": 900})
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: m.type == "error" and errs.append(m.text))
    pg.goto(BASE_URL, wait_until="networkidle")
    pg.wait_for_selector("#model-sets-group:not([hidden]) .model-set-btn", timeout=20000)

    btns = pg.locator("#model-sets-group .model-set-btn")
    check("one button per set, labelled with its id, titled with its title",
          [(x.inner_text().strip(), x.get_attribute("title")) for x in btns.all()] == [(s["id"], s["title"]) for s in sets],
          str([(x.inner_text().strip(), x.get_attribute("title")) for x in btns.all()]))
    order = pg.eval_on_selector_all(".sidebar-buttons-group", "els => els.map(e => e.id || [...e.querySelectorAll('button')].map(b => b.id).join(','))")
    check("the group sits right under Examples and Library", order[2] == "model-sets-group" and order[1] == "example-models-btn,library-models-btn", str(order))
    check("popover hidden until clicked", pg.locator("#model-sets-flyout").is_hidden())

    for s in sets:
        pg.click(f"#model-set-btn-{s['id']}")
        pg.wait_for_selector("#model-sets-flyout .library-models-item", timeout=60000)
        groups = [g for g in listed[s["id"]]["groups"] if g["files"]]
        n = sum(len(g["files"]) for g in groups)
        items = pg.locator("#model-sets-flyout .library-models-item")
        # textContent, not inner_text: the library's subhead style upper-cases them on screen.
        heads = [x.text_content() for x in pg.locator("#model-sets-flyout .library-models-subhead").all()]
        expected_heads = [] if len(groups) == 1 else [f"{g['label']} · {len(g['files'])}" for g in groups]
        check(f"set {s['id']}: popover lists every model, headed by group", items.count() == n and heads == expected_heads, f"{items.count()} items, heads {heads}")
        check(f"set {s['id']}: hint names the set and the count", s["title"] in pg.inner_text("#model-sets-flyout .library-models-hint") and str(n) in pg.inner_text("#model-sets-flyout .library-models-hint"))

    # Filter, on the last set opened (the biggest one here).
    last = listed[sets[-1]["id"]]
    probe = last["groups"][0]["files"][0]
    pg.fill("#model-sets-flyout .library-models-search", probe["fileKey"][:8]); pg.wait_for_timeout(300)
    visible = [x.get_attribute("data-file-key") for x in pg.locator("#model-sets-flyout .library-models-item").all() if x.is_visible()]
    check("filter by key narrows the list to that model", visible == [probe["fileKey"]], f"{len(visible)} visible")
    pg.fill("#model-sets-flyout .library-models-search", "")

    pg.click(f"#model-set-btn-{sets[-1]['id']}")
    check("the open set's button toggles the popover closed", pg.locator("#model-sets-flyout").is_hidden())
    pg.click(f"#model-set-btn-{first['id']}"); pg.wait_for_selector("#model-sets-flyout .library-models-item", timeout=60000)
    pg.click(".app-main h1")
    check("a click outside closes the popover", pg.locator("#model-sets-flyout").is_hidden())
    pg.click(f"#model-set-btn-{first['id']}"); pg.wait_for_selector("#model-sets-flyout .library-models-item", timeout=60000)
    pg.keyboard.press("Escape")
    check("Escape closes the popover", pg.locator("#model-sets-flyout").is_hidden())
    pg.click(f"#model-set-btn-{first['id']}"); pg.wait_for_selector("#model-sets-flyout .library-models-item", timeout=60000)
    if len(sets) > 1:
        pg.click(f"#model-set-btn-{sets[1]['id']}"); pg.wait_for_timeout(500)
        check("another set's button switches the popover to that set",
              pg.locator("#model-sets-flyout").is_visible() and sets[1]["title"] in pg.inner_text("#model-sets-flyout .library-models-hint"))
        pg.click(f"#model-set-btn-{first['id']}"); pg.wait_for_selector("#model-sets-flyout .library-models-item", timeout=60000)

    errs.clear()
    pg.locator(f'#model-sets-flyout .library-models-item[data-file-key="{target["fileKey"]}"]').first.click()
    pg.wait_for_selector(f"{V}.has-model", timeout=240000)
    pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(1500)
    check("popover closed after picking a model", pg.locator("#model-sets-flyout").is_hidden())
    check("the model loaded into the tile under its set file name",
          target["fileName"] in pg.inner_text(f"{V} .ifc-name-label"), pg.inner_text(f"{V} .ifc-name-label"))
    known = lambda e: "shader" in e.lower() or "GL_INVALID" in e or "removeEntry" in e
    check("no console or page errors while loading from a set", not [e for e in errs if not known(e)], "; ".join(errs[:2]))
    b.close()
done()
