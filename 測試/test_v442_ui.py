# v4.4.2 畫面：線速度校正係數。先開示範環境（同 test_v43_ui.py）
import json, asyncio, os, sys
from playwright.async_api import async_playwright
info = json.load(open(os.environ.get("DEMO_OUT", "/tmp/demo1.out"))); URL = "http://127.0.0.1:%d/" % info["port"]; SH = os.environ.get("SHOTS", "/tmp/shots")
ok = 0
def check(c, m):
    global ok
    if not c: print("FAIL", m); sys.exit(1)
    ok += 1; print("  OK", m)
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=['--no-sandbox'])
        ctx = await b.new_context(viewport={'width': 1920, 'height': 1080}); await ctx.add_cookies([{'name': 'daq_local', 'value': info["token"], 'url': URL}])
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(1000)
        await pg.evaluate("""fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user:'siong',password:'siongtech106'})})""")
        await pg.reload(); await pg.wait_for_timeout(1500)
        await pg.click('#tabs a[data-tab="aoi"]'); await pg.wait_for_timeout(500)
        if '檢查中' not in await pg.inner_text('#btnAStart'): await pg.click('#btnAStart')
        await pg.wait_for_timeout(6000)
        check('檢查中' in await pg.inner_text('#btnAStart') and int((await pg.inner_text('#cBOk')).replace(',', '')) > 0, "開始檢查 → 檢查中、張數在跑")
        check(await pg.locator('#sub-aoi .lampbox').count() == 2, "AOI 燈剩 ALARM、啟動")
        await pg.screenshot(path=SH + '/aoi.png')
        await pg.click('#tabs a[data-tab="set"]'); await pg.click('#sub-set .pills a[data-sub="aoi"]'); await pg.wait_for_timeout(1500)
        async def put(sel, v): await pg.fill(sel, v); await pg.wait_for_timeout(100)
        async def write(v):
            await put('#lgVal', v); await pg.click('#btnLgWrite'); await pg.wait_for_timeout(700)
        check(not await pg.locator('#roadDevBox').is_visible(), "紙幅軟元件：沒選「讀 PLC」就不顯示")
        lo = float(await pg.input_value('[data-k="lsgain.min"]')); hi = float(await pg.input_value('[data-k="lsgain.max"]'))
        check((lo, hi) == (0.5, 2.0), "上下限顯示 0.5～2")
        await write('9'); check('超出上下限' in await pg.inner_text('body'), "填 9 → 說超出上下限，沒有跳確認")
        await write('0.98'); await pg.screenshot(path=SH + '/confirm.png')
        await pg.locator('button:visible', has_text='確定').last.click(); await pg.wait_for_timeout(2600)
        check((await pg.inner_text('#lgPlc')) == '0.98', "寫 0.98 → PLC 目前係數 0.98")
        await put('[data-k="lsgain.max"]', '1.2'); await put('[data-k="lsgain.dev"]', 'D422'); await pg.click('#btnSave'); await pg.wait_for_timeout(1500)
        check('已儲存' in await pg.inner_text('#saveMsg'), "改軟元件 D422、上限 1.2 → 儲存")
        await write('1.5'); check('0.5～1.2' in await pg.inner_text('body'), "新上限生效，1.5 被擋")
        await put('[data-k="lsgain.max"]', '0.1'); await pg.click('#btnSave'); await pg.wait_for_timeout(1000)
        check('上限' in await pg.inner_text('#saveMsg') and '已儲存' not in await pg.inner_text('#saveMsg'), "上限比下限小 → 不能存")
        await put('[data-k="lsgain.max"]', '2'); await put('[data-k="lsgain.dev"]', 'D420'); await pg.click('#btnSave'); await pg.wait_for_timeout(1500)
        await pg.wait_for_timeout(1500); check('上次寫入' in await pg.inner_text('#lgLast') and float(await pg.inner_text('#lgSpeed')) > 100, '上次寫入時間、線速度有顯示')
        for i, c in enumerate(['#cardLsg', 'div.card:has(> h2:text-is("檢查按鈕與指示燈"))', 'div.card:has(> h2:text-is("未檢查的紙"))']):
            await pg.locator(c).scroll_into_view_if_needed(); await pg.locator(c).screenshot(path=SH + '/c%d.png' % i)
        await pg.click('#sub-set .pills a[data-sub="data"]'); await pg.wait_for_timeout(500)
        check(await pg.locator('#ioBody tr').count() == 3, "即時數據的指示燈剩 3 個")
        check(not errs, "沒有 JS 錯誤 %s" % errs[:2])
        await b.close()
    print("全部通過：%d 項" % ok)
asyncio.run(main())
