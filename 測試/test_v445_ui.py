# v4.4.5 畫面：PLC 視窗的 MODBUS/TCP、SLMP TCP／UDP。先開示範環境（MODE=link，同 test_v444_ui.py）
import json, asyncio, os, sys
from playwright.async_api import async_playwright
info = json.load(open(os.environ.get("DEMO_OUT", "/tmp/demo5.out"))); URL = "http://127.0.0.1:%d/" % info["port"]; SH = os.environ.get("SHOTS", "/tmp/shots")
ok = 0; ERR = []
def check(c, m):
    global ok
    if not c: print("FAIL", m, ERR[:3]); sys.exit(1)
    ok += 1; print("  OK", m)
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=['--no-sandbox'])
        ctx = await b.new_context(viewport={'width': 1366, 'height': 768}); await ctx.add_cookies([{'name': 'daq_local', 'value': info["token"], 'url': URL}])
        pg = await ctx.new_page(); pg.set_default_timeout(8000); pg.on('pageerror', lambda e: ERR.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(1000)
        await pg.evaluate("""fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user:'siong',password:'siongtech106'})})""")
        await pg.reload(); await pg.wait_for_timeout(1500)
        await pg.click('#tabs a[data-tab="set"]'); await pg.click('#sub-set .pills a[data-sub="conn"]'); await pg.wait_for_timeout(900)
        async def openp(i): await pg.locator('#plcBody tr').nth(i).locator('button', has_text='修改').first.click(); await pg.wait_for_timeout(300)
        btn = lambda t: pg.locator('#modalBtns').get_by_text(t, exact=True)
        await openp(0); t = await pg.inner_text('#pdProto'); check('MC 3E' not in t and 'SLMP（網路線 TCP）' in t and 'SLMP（網路線 UDP）' in t and 'MODBUS/TCP' in t, "AOI 可選 SLMP TCP／UDP、MODBUS/TCP")
        old = await pg.input_value('#pdPort')
        await pg.select_option('#pdProto', 'slmpu'); check(await pg.input_value('#pdPort') == old and 'UDP' in await pg.inner_text('#pdHint'), "TCP 換 UDP：埠號留著，提示換掉")
        await pg.select_option('#pdProto', 'mbtcp'); check(await pg.input_value('#pdPort') == '502' and 'MODBUS/TCP 連接設備' in await pg.inner_text('#pdHint'), "選 MODBUS/TCP → 埠 502")
        await btn('測試連線').click(); await pg.wait_for_timeout(5500); e = await pg.inner_text('#pdErr'); check('沒有開埠 502' in e, "失敗原因留在視窗上：" + e); await pg.screenshot(path=SH + '/v445.png')
        check(await pg.evaluate("()=>{const c=document.querySelector('#modal .modal-card');return c.scrollWidth<=c.clientWidth+1}"), "視窗沒有超出")
        await btn('儲存').click(); await pg.click('#btnSave'); await pg.wait_for_timeout(2500); m = await pg.inner_text('#saveMsg'); check('已儲存' in m, "改 MODBUS/TCP 後，原本填的 D／M 不用改就能存：" + m)
        await openp(1); await pg.select_option('#pdProto', 'mbtcp'); check('P1' in await pg.inner_text('#pdHint'), "R04EN 有網路部、分配的提醒"); await btn('取消').click()
        await openp(0); await pg.select_option('#pdProto', 'slmp'); await pg.fill('#pdPort', old); await btn('測試連線').click(); await pg.wait_for_timeout(1500); check('連線成功' in await pg.inner_text('#toast') and not await pg.inner_text('#pdErr'), "換回 SLMP：連線成功，錯誤清掉")
        await btn('儲存').click(); await pg.click('#btnSave'); await pg.wait_for_timeout(2500); check('已儲存' in await pg.inner_text('#saveMsg'), "存回")
        check(not ERR, "沒有 JS 錯誤"); await b.close()
    print("全部通過：%d 項" % ok)
asyncio.run(main())
