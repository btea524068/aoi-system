import json, time
from playwright.sync_api import sync_playwright
exec(open("man_shots.py").read().split("with sync_playwright()")[0])
def ubox(pg, sels):
    bs = [pg.locator(s).first.bounding_box() for s in sels]
    x0 = min(b["x"] for b in bs); y0 = min(b["y"] for b in bs)
    x1 = max(b["x"] + b["width"] for b in bs); y1 = max(b["y"] + b["height"] for b in bs)
    return (x0, y0, x1 - x0, y1 - y0)
with sync_playwright() as p:
    br = p.chromium.launch()
    pg = br.new_page(viewport={"width": 1440, "height": 900})
    pg.goto(B + "/?t=" + info["token"]); pg.wait_for_selector("#app:not([hidden])")
    pg.click("#tabs a[data-tab=aoi]"); time.sleep(2)
    # 等到這張紙有 NG 照片
    for _ in range(120):
        if pg.text_content("#jSheet") == "NG" and pg.evaluate("document.querySelectorAll('#phThumbs .thumb').length") >= 4: break
        time.sleep(0.5)
    pg.uncheck("#phAuto")
    ng = pg.evaluate("[...document.querySelectorAll('#phThumbs .thumb')].findIndex(e=>e.classList.contains('ng'))")
    if ng >= 0: pg.click("#phThumbs .thumb >> nth=%d" % ng)
    time.sleep(0.5)
    pg.screenshot(path=O + "raw_aoi.png")
    marks = [(1, ubox(pg, ["#lampAAlarm", "#lampARun", "#sub-aoi .subctl .lampbox >> nth=5"])), (2, ubox(pg, ["#btnAStart", "#btnAStop"])),
             (3, ubox(pg, ["#phAuto", "label:has(#phAuto)"])), (4, ubox(pg, ["#phBox"])), (5, ubox(pg, ["#phThumbs", "#phThumbInfo"])),
             (6, ubox(pg, ["#phFirst", "#phPos"])), (7, ubox(pg, ["#capTotal", "#capLeft", ".chip >> nth=0", ".chip >> nth=3"])),
             (8, ubox(pg, [".judges"])), (9, ubox(pg, [".counts"])), (10, ubox(pg, [".aoi-tags"]))]
    annotate(O + "raw_aoi.png", marks, O + "f5_home.png")
    pg.check("#phAuto")
    pg.click("#sub-aoi a[data-sub=ng]"); time.sleep(1.5); pg.screenshot(path=O + "f5_ng.png")
    br.close()
