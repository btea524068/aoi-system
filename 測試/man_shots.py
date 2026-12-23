import json, time
from playwright.sync_api import sync_playwright
from PIL import Image, ImageDraw, ImageFont
info = json.loads(open("/tmp/demo2.out").readline()); B = "http://127.0.0.1:%d" % info["port"]
O = "/home/claude/man/"
FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
def annotate(path, marks, out):
    im = Image.open(path).convert("RGB"); d = ImageDraw.Draw(im)
    for n, (x, y, w, h) in marks:
        d.rectangle([x - 2, y - 2, x + w + 2, y + h + 2], outline=(220, 30, 30), width=3)
        cx, cy = x + 4, y + 4
        r = 15; cx = max(r + 2, x - 6); cy = max(r + 2, y - 6)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(220, 30, 30))
        tw = d.textlength(str(n), font=FONT)
        d.text((cx - tw / 2, cy - 13), str(n), fill="white", font=FONT)
    im.save(out)
def boxes(pg, sels):
    out = []
    for n, s in sels:
        b = pg.locator(s).first.bounding_box()
        out.append((n, (b["x"], b["y"], b["width"], b["height"])))
    return out
with sync_playwright() as p:
    br = p.chromium.launch()
    pg = br.new_page(viewport={"width": 1440, "height": 900})
    pg.goto(B + "/?t=" + info["token"]); pg.wait_for_selector("#app:not([hidden])")
    pg.click("#btnConnect"); time.sleep(1); pg.click("#btnAoiConnect"); time.sleep(1)
    pg.click("#btnStart"); time.sleep(0.5)
    pg.click("#tabs a[data-tab=aoi]"); pg.click("#btnAStart"); time.sleep(16)
    pg.click("#tabs a[data-tab=mon]"); pg.click("#sub-mon a[data-sub=chart]"); time.sleep(1.5)
    pg.screenshot(path=O + "raw_main.png")
    annotate(O + "raw_main.png", boxes(pg, [(1, ".logo"), (2, "#boxPlc"), (3, "#boxAoi"), (4, "#boxDisk"), (5, "#btnReset"), (6, ".clock"), (7, "#tabs a[data-tab=mon]"), (8, "#sub-mon .pills"), (9, "#sub-mon .subctl")]), O + "f3_main.png")
    annotate(O + "raw_main.png", boxes(pg, [(1, ".chart-card"), (2, "#chartSel"), (3, "#chartRange"), (4, ".bigval"), (5, ".boxes"), (6, "#timerIn"), (7, "#btnTimerDev"), (8, ".tagcard"), (9, ".arrcard")]), O + "f4_chart.png")
    pg.click("#sub-mon a[data-sub=array]"); time.sleep(1); pg.screenshot(path=O + "f4_array.png")
    pg.click("#sub-mon a[data-sub=data]"); time.sleep(1); pg.screenshot(path=O + "f4_data.png")
    pg.click("#sub-mon a[data-sub=rec]"); time.sleep(1); pg.click("[data-view] >> nth=0"); time.sleep(1); pg.screenshot(path=O + "f4_rec.png")
    pg.click("#tabs a[data-tab=aoi]"); pg.click("#sub-aoi a[data-sub=home]"); time.sleep(2)
    pg.screenshot(path=O + "raw_aoi.png")
    annotate(O + "raw_aoi.png", boxes(pg, [(1, "#sub-aoi .subctl .lampbox >> nth=0"), (2, "#btnAStart"), (3, "#phAuto"), (4, "#phBox"), (5, "#phThumbs"), (6, "#phFirst"), (7, "#capTotal"), (8, ".judges"), (9, ".counts"), (10, ".aoi-tags")]), O + "f5_home.png")
    pg.click("#sub-aoi a[data-sub=ng]"); time.sleep(1.5); pg.screenshot(path=O + "f5_ng.png")
    pg.click("#sub-aoi a[data-sub=data]"); time.sleep(1); pg.screenshot(path=O + "f5_data.png")
    pg.click("#sub-aoi a[data-sub=cam]"); time.sleep(3); pg.screenshot(path=O + "raw_cam.png")
    annotate(O + "raw_cam.png", boxes(pg, [(1, ".cam-left .card >> nth=0"), (2, ".cam-left .card >> nth=1"), (3, ".cam-left .card >> nth=2"), (4, ".cam-right .scrollbox"), (5, "#camFnCond")]), O + "f5_cam.png")
    pg.click("#tabs a[data-tab=set]"); time.sleep(1); pg.screenshot(path=O + "f6_pub.png")
    pg.click("#sub-set a[data-sub=data]"); time.sleep(0.6); pg.screenshot(path=O + "f6_data.png", full_page=False)
    pg.click("#sub-set a[data-sub=aoi]"); time.sleep(0.6); pg.screenshot(path=O + "f6_aoi.png")
    pg.click("#tabs a[data-tab=mon]"); pg.click("#sub-mon a[data-sub=chart]"); time.sleep(0.5)
    pg.click("#pg-mon-chart .chart-card", button="right", position={"x": 300, "y": 200}); time.sleep(0.4)
    pg.screenshot(path=O + "raw_ctx.png", clip={"x": 120, "y": 250, "width": 700, "height": 420})
    pg.keyboard.press("Escape")
    ph = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True).new_page()
    ph.goto(B + "/"); ph.wait_for_selector("#login:not([hidden])"); ph.screenshot(path=O + "f9_login.png")
    ph.fill("#pw", "61928059"); ph.click("#loginForm button"); ph.wait_for_selector("#app:not([hidden])"); time.sleep(2)
    ph.screenshot(path=O + "f9_mon.png")
    ph.click("#tabs a[data-tab=aoi]"); time.sleep(2.5); ph.screenshot(path=O + "f9_aoi.png")
    br.close()
