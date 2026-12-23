# v4.4.6 表頭：各種視窗寬度、最長的數字都不能被切到、不能疊到。先開示範環境（同 test_v444_ui.py）
import json, asyncio, os, sys
from playwright.async_api import async_playwright
info = json.load(open(os.environ.get("DEMO_OUT", "/tmp/demo6.out"))); URL = "http://127.0.0.1:%d/" % info["port"]; SH = os.environ.get("SHOTS", "/tmp/shots")
ok = 0; ERR = []; BAD = []
def check(c, m):
    global ok
    if not c: BAD.append(m); print("FAIL", m); return
    ok += 1; print("  OK", m)
JS = """()=>{const o=[];const T=document.querySelector('.top');const R=e=>e.getBoundingClientRect();
const k=[...T.children].filter(e=>R(e).width>0&&getComputedStyle(e).position!=='absolute').map(e=>[e.id||e.className,R(e)]);
for(let i=0;i<k.length;i++){if(k[i][1].right>innerWidth+1)o.push(k[i][0]+' 超出視窗');for(let j=i+1;j<k.length;j++){const a=k[i][1],b=k[j][1];if(a.right>b.left+1&&b.right>a.left+1&&a.bottom>b.top+1&&b.bottom>a.top+1)o.push(k[i][0]+' 疊到 '+k[j][0])}}
for(const s of ['#boxSpeed','#boxDisk','#btnMalarm','#btnShift','#boxPlc','#boxAoi']){const p=R(document.querySelector(s));for(const e of document.querySelectorAll(s+' *')){if(e.closest('.bar-bg'))continue;const r=R(e);if(r.width&&(r.right>p.right+1||r.left<p.left-1||r.bottom>p.bottom+1||r.top<p.top-1))o.push(s+' 裡 '+(e.id||e.textContent)+' 跑出框');}}
return o}"""
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=['--no-sandbox'])
        ctx = await b.new_context(viewport={'width': 1536, 'height': 800}); await ctx.add_cookies([{'name': 'daq_local', 'value': info["token"], 'url': URL}])
        pg = await ctx.new_page(); pg.on('pageerror', lambda e: ERR.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(1000)
        await pg.evaluate("""fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user:'siong',password:'siongtech106'})})""")
        await pg.reload(); await pg.wait_for_timeout(2500)
        t = await pg.inner_text('#spCur'); check(len(t.split('.')[-1]) == int(os.environ.get("DEC", "2")) and '.' in t, "當前車速有小數：" + t)
        await pg.screenshot(path=SH + '/v446_mon.png'); print("   大字", await pg.inner_text('#cCur'), await pg.inner_text('#cLast'), await pg.inner_text('#cDiff'))
        # 換算字型寬度：Windows 微軟正黑體比這裡的字寬，數字先灌最長的，字型也放大 8% 再量一次
        for zoom in (1, 1.08):
            for w in (1024, 1100, 1280, 1366, 1440, 1536, 1700, 1701, 1920):
                await pg.set_viewport_size({'width': w, 'height': 800}); await pg.wait_for_timeout(150)
                r = await pg.evaluate("""z=>{const t={spSet:'400.00',spCur:'419.73',diskLabel:'硬碟剩餘（C:）',diskFree:'119.9 GB',diskTotal:'／931 GB',connState:'斷線：AOI、糊箱機'};for(const k in t)document.getElementById(k).textContent=t[k];document.getElementById('shiftDue').hidden=false;
                  document.querySelectorAll('#boxSpeed span,#boxSpeed b,#boxSpeed small,#boxDisk span,#boxDisk b,#boxDisk small').forEach(e=>{e.style.fontSize='';e.style.fontSize=parseFloat(getComputedStyle(e).fontSize)*z+'px'})}""", zoom)
                o = await pg.evaluate(JS); check(not o, "寬 %d 字×%s %s" % (w, zoom, o or ''))
                if zoom == 1.08 and w in (1024, 1280, 1366, 1536): await pg.locator('.top').screenshot(path=SH + '/v446_%d.png' % w)
        check(not ERR, "沒有 JS 錯誤 %s" % ERR[:2]); await b.close()
    print("全部通過：%d 項" % ok if not BAD else "失敗 %d 項" % len(BAD)); sys.exit(bool(BAD))
asyncio.run(main())
