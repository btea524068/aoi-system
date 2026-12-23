# v4.4.4 畫面：單機／連線切換。先開示範環境（MODE=solo，同 test_v43_ui.py）
import json, asyncio, os, sys
from playwright.async_api import async_playwright
info = json.load(open(os.environ.get("DEMO_OUT", "/tmp/demo1.out"))); URL = "http://127.0.0.1:%d/" % info["port"]; SH = os.environ.get("SHOTS", "/tmp/shots")
ok = 0; ERR = []
def check(c, m):
    global ok
    if not c: print("FAIL", m, ERR[:3]); sys.exit(1)
    ok += 1; print("  OK", m)
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=['--no-sandbox'])
        ctx = await b.new_context(viewport={'width': 1366, 'height': 768}); await ctx.add_cookies([{'name': 'daq_local', 'value': info["token"], 'url': URL}])
        pg = await ctx.new_page(); pg.on('pageerror', lambda e: ERR.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(1000)
        await pg.evaluate("""fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user:'siong',password:'siongtech106'})})""")
        await pg.reload(); await pg.wait_for_timeout(1500)
        async def go(t, s): await pg.click('#tabs a[data-tab="%s"]' % t); await pg.click('#sub-%s .pills a[data-sub="%s"]' % (t, s)); await pg.wait_for_timeout(900)
        vis = lambda s: pg.locator(s).first.is_visible(); N = lambda s: pg.inner_text(s)
        fit = lambda: pg.evaluate("()=>document.documentElement.scrollWidth<=innerWidth")
        async def mode(m):
            await go('set', 'conn'); await pg.click('.modebtn[data-rm="%s"]' % m); check('要按「儲存設定」' in await N('#rmInfo'), "選%s：提示要儲存" % m)
            await pg.click('#btnSave'); await pg.wait_for_timeout(2500); check('已儲存' in await N('#saveMsg') and '要按' not in await N('#rmInfo'), "儲存後切換 → %s" % await N('#rmInfo'))
        await go('aoi', 'home')
        if '檢查中' not in await N('#btnAStart'): await pg.click('#btnAStart')
        check(not await vis('#spSetRow') and await N('#subReject') == 'NG 警報', "單機：沒有設定車速、分頁叫 NG 警報")
        await pg.wait_for_timeout(9000); check(float(await N('#spCur')) > 200, "單機當前車速 %s" % await N('#spCur')); await pg.screenshot(path=SH + '/s_home.png')
        await go('aoi', 'reject'); check(not await vis('#rjBundle') and not await vis('#rjBundles') and await vis('#rjBad') and await fit(), "單機：看不到捆數"); check('NG' in await N('#rjBad'), "最近有問題的紙有資料"); await pg.screenshot(path=SH + '/s_rej.png')
        await go('set', 'conn'); check(await pg.locator('.modebtn.on').get_attribute('data-rm') == 'solo' and await fit(), "模式卡片：單機"); check('單機模式不連' in await N('#plcBody'), '糊箱機顯示「單機模式不連」'); await pg.locator('#cardMode').screenshot(path=SH + '/mode.png'); await pg.screenshot(path=SH + '/s_mode.png')
        await go('set', 'aoi'); check(not await vis('[data-k="reject_dev.in_dev"]') and not await vis('[data-k="road.distance"]') and await vis('[data-k="reject_dev.out_alarm"]'), "單機：糊箱機軟元件、路上幾張不顯示")
        await mode('link')
        await go('set', 'aoi'); check(await vis('[data-k="reject_dev.in_dev"]') and await vis('[data-k="road.distance"]'), "連線：糊箱機軟元件顯示")
        await go('aoi', 'reject'); await pg.wait_for_timeout(1500); check(await vis('#rjBundle') and await N('#rjBundle') != '-' and not await vis('#rjBad') and await N('#subReject') == '剔除與警報', "連線：第 %s 捆 第 %s 張" % (await N('#rjBundle'), await N('#rjSheet'))); await pg.screenshot(path=SH + '/l_rej.png')
        await go('set', 'conn'); await pg.click('#btnGoTags'); await pg.wait_for_timeout(600); check(await vis('#tagEdit'), "新增數值按鈕 → 到點位設定")
        n = int((await N('#tagTotal')).split()[1])
        s = pg.locator('#teDev').locator('xpath=preceding-sibling::select'); await s.select_option('glue'); await pg.fill('#teDev', 'D402'); await pg.fill('#teName', '糊箱機張數'); await pg.select_option('#teType', 'uint16'); await pg.fill('#teDec', '0')
        await pg.click('#btnTagAdd'); await pg.click('#btnSave'); await pg.wait_for_timeout(2500); check('已儲存' in await N('#saveMsg') and int((await N('#tagTotal')).split()[1]) == n + 1, "新增糊箱機 D402 → 儲存")
        await mode('solo'); await pg.wait_for_timeout(500); check('糊箱機張數' in await N('#rmInfo'), "切回單機：列出不讀的點")
        await go('set', 'data'); check(int((await N('#tagTotal')).split()[1]) == n + 1, "點位設定還在，沒有被刪")
        check(not ERR, "沒有 JS 錯誤 %s" % ERR[:2]); await b.close()
    print("全部通過：%d 項" % ok)
asyncio.run(main())
