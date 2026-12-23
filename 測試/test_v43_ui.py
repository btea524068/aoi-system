# v4.3 畫面測試（Playwright＋Chrome）：每一頁點過、量有沒有超出畫面、JS 錯誤、存設定、頂部選單打字搜尋
# 先開示範環境：python3 run_demo.py /tmp/demo1 15360 12360 18560 > /tmp/demo1.out &
# 環境變數：CHROME＝Chrome 路徑（Windows 例：C:\Program Files\Google\Chrome\Application\chrome.exe）
import json, asyncio, os, sys
from playwright.async_api import async_playwright
OUT = os.environ.get("DEMO_OUT", "/tmp/demo1.out")
info = json.load(open(OUT)); tok = info["token"]; URL = "http://127.0.0.1:%d/" % info["port"]
PAGES = {'mon': ['chart', 'data', 'rec', 'log', 'shift'], 'aoi': ['home', 'ng', 'wall', 'data', 'cam', 'reject'], 'files': ['rec', 'aoi'],
         'alarm': ['main'], 'set': ['pub', 'conn', 'data', 'aoi', 'alarm', 'order', 'fac', 'perm', 'vendor']}
ok = 0
def check(c, m):
    global ok
    if not c: print("FAIL", m); sys.exit(1)
    ok += 1; print("  OK", m)
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=['--no-sandbox'])
        for W, H in ((1920, 1080), (1366, 768), (1536, 864)):
            ctx = await b.new_context(viewport={'width': W, 'height': H})
            await ctx.add_cookies([{'name': 'daq_local', 'value': tok, 'url': URL}])
            pg = await ctx.new_page(); errs = []
            pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(URL); await pg.wait_for_timeout(1200)
            await pg.evaluate("""fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user:'siong',password:'siongtech106'})})""")
            await pg.reload(); await pg.wait_for_timeout(1500)
            for t, subs in PAGES.items():
                await pg.click('#tabs a[data-tab="%s"]' % t); await pg.wait_for_timeout(500)
                for s in subs:
                    loc = pg.locator('#sub-%s .pills a[data-sub="%s"]' % (t, s))
                    if not await loc.is_visible(): continue
                    await loc.click(); await pg.wait_for_timeout(600)
                    r = await pg.evaluate("()=>({sw:document.documentElement.scrollWidth,sh:document.documentElement.scrollHeight})")
                    check(r['sw'] <= W and r['sh'] <= H, "%dx%d %s｜%s 沒有超出畫面" % (W, H, t, s))
            check(not errs, "%dx%d 沒有 JS 錯誤 %s" % (W, H, errs[:2]))
            if W == 1920:
                await pg.click('#tabs a[data-tab="set"]')
                for s in ['pub', 'conn', 'data', 'aoi', 'alarm']:
                    await pg.click('#sub-set .pills a[data-sub="%s"]' % s); await pg.wait_for_timeout(700)
                    await pg.click('#btnSave'); await pg.wait_for_timeout(1300)
                    m = await pg.eval_on_selector('#saveMsg', 'e=>e.innerText')
                    check('已儲存' in m, "設定｜%s 存檔成功" % s)
                await pg.click('#sub-set .pills a[data-sub="data"]'); await pg.wait_for_timeout(500)
                await pg.fill('[data-k="chart.device"]', 'D18'); await pg.wait_for_timeout(200)
                await pg.select_option('[data-k="chart.device"] >> xpath=preceding-sibling::select', 'aoi')
                await pg.fill('[data-k="io.alarm_lamp"]', 'X18'); await pg.wait_for_timeout(200)
                check(await pg.eval_on_selector('[data-k="io.alarm_lamp"]', 'e=>e.classList.contains("err")'), "FX5U 填 X18 → 格子標紅")
                await pg.click('#btnSave'); await pg.wait_for_timeout(800)
                check('軟元件格式不對' in await pg.eval_on_selector('#saveMsg', 'e=>e.innerText'), "有紅框不能儲存")
                await pg.click('#btnDiscard'); await pg.wait_for_timeout(800)
                # 頂部選單打字搜尋
                await pg.click('#tabs a[data-tab="mon"]'); await pg.wait_for_timeout(400)
                await pg.click('#cbCust .cbbtn'); await pg.wait_for_timeout(300)
                n0 = await pg.locator('#cbList [data-cbi]').count()
                await pg.fill('#cbQ', 'zzzz'); await pg.wait_for_timeout(300)
                check(await pg.locator('#cbList [data-cbi]').count() == 0 and n0 >= 1, "客戶選單打字搜尋")
                await pg.keyboard.press('Escape')
                await pg.click('#btnPlcPop'); await pg.wait_for_timeout(400)
                check(await pg.locator('#plcPopBody tr').count() >= 2, "點「機台連線」燈打開每台 PLC 狀態")
            await ctx.close()
        await b.close()
    print("全部通過：%d 項" % ok)
asyncio.run(main())
