# v4.4.3 畫面：捆數來源、這捆結束、捆數歸零、總張數。先開示範環境（同 test_v43_ui.py）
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
        pg = await ctx.new_page(); errs = ERR; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(1000)
        await pg.evaluate("""fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user:'siong',password:'siongtech106'})})""")
        await pg.reload(); await pg.wait_for_timeout(1500)
        async def go(t, s): await pg.click('#tabs a[data-tab="%s"]' % t); await pg.click('#sub-%s .pills a[data-sub="%s"]' % (t, s)); await pg.wait_for_timeout(900)
        yes = lambda: pg.locator('button:visible', has_text='確定').last.click()
        await go('aoi', 'home')
        if '檢查中' not in await pg.inner_text('#btnAStart'): await pg.click('#btnAStart')
        await pg.wait_for_timeout(9000)
        N = lambda s: pg.inner_text(s)
        v = [int((await N('#' + k)).replace(',', '')) for k in ('cBAll', 'cBOk', 'cBNg', 'cBSeq', 'cBMiss')]
        check(v[0] > 3 and v[0] == sum(v[1:]), "總張數＝OK＋NG＋未檢查＋漏觸發 %s" % v)
        r = await pg.evaluate("()=>{var t=document.querySelector('table.cnt');return [t.scrollWidth<=t.parentNode.clientWidth,document.documentElement.scrollWidth<=innerWidth,document.documentElement.scrollHeight<=innerHeight]}"); check(all(r), "1366 寬度沒有超出 %s" % r)
        for W in (1920, 1536, 1366):
            await pg.set_viewport_size({'width': W, 'height': 768 if W < 1900 else 1080}); await pg.wait_for_timeout(400)
            r = await pg.evaluate("()=>{['B','S','T'].forEach(k=>{['All','Ok','Ng','Miss','Seq','Un'].forEach(x=>{var e=document.getElementById('c'+k+x);if(e)e.textContent='888,888'})});var t=document.querySelector('table.cnt'),c=t.parentNode;return [t.getBoundingClientRect().right<=c.getBoundingClientRect().right-4,[].every.call(t.querySelectorAll('td'),e=>e.scrollWidth<=e.clientWidth+1)]}")
            check(all(r), "寬 %d：六位數也不會超出格子 %s" % (W, r))
        await pg.set_viewport_size({'width': 1366, 'height': 768})
        # 拍照時機
        await go('set', 'aoi'); check(not await pg.locator('#tmVals').is_visible() and await pg.locator('#tmMain input').count() == 1, "只剩光電到相機距離、鏡頭高度要填，其他收到進階")
        for h, fv, pt in (('230', '92.9 mm', '70'), ('330', '132.3 mm', '116.7')):
            await pg.fill('[data-k="timing.cam_h"]', h); await pg.wait_for_timeout(200)
            check(await N('#tmFov') == fv and abs(float((await N('#tmPitch')).split()[0]) - float(pt)) < 0.5, "高 %s → 視野 %s、間距 %s" % (h, fv, pt))
        await pg.select_option('[data-k="timing.cam_side"]', 'short'); await pg.wait_for_timeout(200); check(await N('#tmFov') == '98.8 mm', "短邊 → 98.8")
        await pg.select_option('[data-k="timing.cam_side"]', 'long'); await pg.fill('[data-k="timing.cam_h"]', '230'); await pg.click('#btnSave'); await pg.wait_for_timeout(1500)
        check('已儲存' in await N('#saveMsg'), "儲存"); await pg.click('#btnTmWrite'); await pg.wait_for_timeout(400); await yes(); await pg.wait_for_timeout(1500)
        v = await pg.evaluate("fetch('/api/timing').then(r=>r.json()).then(j=>j.values)"); check(abs(v['pitch'] - 70) < .5 and v['trig_w'] == 2 and v['min_on'] == 5, "自動算的寫進 PLC %s" % v)
        check('基準 3' in await N('#tmFlap') and 'IV4 傳來的' in await N('#tmProc'), "糊面長度光電量、處理時間 IV4 傳：%s｜%s" % (await N('#tmFlap'), await N('#tmProc')))
        for W in (1920, 1366):
            await pg.set_viewport_size({'width': W, 'height': 900}); await pg.wait_for_timeout(300)
            c = pg.locator('div.card:has(#tmAuto)'); await c.scroll_into_view_if_needed(); await c.screenshot(path=SH + '/tm%d.png' % W)
        await pg.click('#tmAdv summary'); await pg.wait_for_timeout(200); check(await pg.locator('[data-tmv="pitch"]').is_disabled(), "自動計算時間距不能改")
        await pg.uncheck('[data-k="timing.auto"]'); await pg.wait_for_timeout(200); check(await pg.locator('[data-tmv="pitch"]').is_enabled(), "關掉自動計算才能自己填")
        await pg.locator('div.card:has(#tmAuto)').screenshot(path=SH + '/tmadv.png'); await pg.click('#btnDiscard')
        await go('aoi', 'home'); check('基準' in await N('#flapTxt'), "首頁糊面長度 %s" % await N('#flapTxt'))
        await pg.set_viewport_size({'width': 1920, 'height': 1080}); await pg.wait_for_timeout(500); await pg.screenshot(path=SH + '/home.png')
        await pg.click('#btnFlap'); await pg.wait_for_timeout(300); await yes(); await pg.wait_for_timeout(700); check('學習中' in await N('#flapTxt'), "按重新學 → %s" % await N('#flapTxt'))
        check(not errs, "沒有 JS 錯誤 %s" % errs[:2]); await b.close()
    print("全部通過：%d 項" % ok)
asyncio.run(main())
