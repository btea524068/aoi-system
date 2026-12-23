import sys, json, time
from playwright.sync_api import sync_playwright
info = json.load(open("/tmp/demo1.out"))
port, tok = info["port"], info["token"]
out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/s4"
import os; os.makedirs(out, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.on("console", lambda m: m.type == "error" and errs.append(m.text))
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:%d/?t=%s" % (port, tok))
    pg.wait_for_selector("#app:not([hidden])")
    pg.click("#btnConnect"); time.sleep(1.5)
    pg.click("#btnAoiConnect"); time.sleep(0.5)
    pg.click("#btnStart"); time.sleep(0.3)
    pg.click('#tabs a[data-tab=aoi]'); time.sleep(0.3)
    pg.click("#btnAStart"); time.sleep(9)
    pg.screenshot(path=out + "/aoi_home.png")
    pg.click('#sub-aoi a[data-sub=ng]'); time.sleep(1.0); pg.screenshot(path=out + "/aoi_ng.png")
    pg.click('#sub-aoi a[data-sub=data]'); time.sleep(0.8); pg.screenshot(path=out + "/aoi_data.png")
    pg.click('#sub-aoi a[data-sub=cam]'); time.sleep(2.0); pg.screenshot(path=out + "/aoi_cam.png")
    pg.click('#tabs a[data-tab=mon]'); time.sleep(0.8); pg.screenshot(path=out + "/mon_chart.png")
    pg.click('#sub-mon a[data-sub=array]'); time.sleep(0.8); pg.screenshot(path=out + "/mon_array.png")
    pg.click('#sub-mon a[data-sub=data]'); time.sleep(0.8); pg.screenshot(path=out + "/mon_data.png")
    pg.click('#sub-mon a[data-sub=rec]'); time.sleep(0.8); pg.screenshot(path=out + "/mon_rec.png")
    pg.click('#tabs a[data-tab=set]'); time.sleep(1.0); pg.screenshot(path=out + "/set_pub.png", full_page=False)
    pg.click('#sub-set a[data-sub=data]'); time.sleep(0.5); pg.screenshot(path=out + "/set_data.png")
    pg.click('#sub-set a[data-sub=aoi]'); time.sleep(0.5); pg.screenshot(path=out + "/set_aoi.png")
    b.close()
print("errors:", errs)
