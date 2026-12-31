# 在 Windows 上實際開 EXE 測：python test_exe.py <exe> <截圖資料夾>
# 接到 EXE 自己的 WebView2 視窗操作，用的是真正的 Windows 字型
import sys, os, subprocess, tempfile, time, json, asyncio, traceback
HERE = os.path.dirname(os.path.abspath(__file__)); EXE = os.path.abspath(sys.argv[1]); SH = os.path.abspath(sys.argv[2]); os.makedirs(SH, exist_ok=True)
W = tempfile.mkdtemp(); ok = 0; BAD = []
def check(c, m):
    global ok
    if c: ok += 1; print("  OK", m, flush=True)
    else: BAD.append(m); print("FAIL", m, flush=True)
def shot(n):
    from PIL import ImageGrab
    try: ImageGrab.grab().save(os.path.join(SH, n))
    except Exception as e: print("  截圖失敗", e)
env = dict(os.environ, SIM_ONLY="1", MODE="link", NGR="0.3")
sim = subprocess.Popen([sys.executable, os.path.join(HERE, "run_demo.py"), W, "18100", "18121", "18150"], env=env, stdout=subprocess.PIPE, text=True, encoding="utf-8")
print(sim.stdout.readline().strip())
cp = os.path.join(W, "config.json"); c = json.load(open(cp, encoding="utf-8"))
c["chart"]["decimals"] = 2; json.dump(c, open(cp, "w", encoding="utf-8"), ensure_ascii=False)
t0 = time.time()
app = subprocess.Popen([EXE], env=dict(os.environ, AOI_DATA=W, AOI_TEST_PORT="9333"))
sys.argv = sys.argv[:1]
src = open(os.path.join(HERE, "test_v446_ui.py"), encoding="utf-8").read(); JS = src.split('JS = """')[1].split('"""')[0]
CLIP = """()=>{const o=[];for(const e of document.querySelectorAll('body *')){if(!e.offsetParent||e.closest('select,option,svg,.log,.rawbox'))continue;const c=getComputedStyle(e);
if(e.tagName==='INPUT'||!e.clientWidth||e.clientWidth<8)continue;const t=(e.id||e.className)+' '+e.textContent.trim().slice(0,30);
if((c.overflowX==='hidden'||c.overflowX==='clip')&&e.scrollWidth>e.clientWidth+1&&c.textOverflow!=='ellipsis')o.push('左右被切 '+t);
if(/BUTTON|TD|TH/.test(e.tagName)&&c.overflowX==='visible'&&e.scrollWidth>e.clientWidth+2)o.push('左右凸出 '+t);
if(e.tagName==='BUTTON'&&e.scrollHeight>e.clientHeight+2)o.push('上下凸出 '+t)}return [...new Set(o)]}"""
async def main():
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        b = None
        for _ in range(60):
            try: b = await p.chromium.connect_over_cdp("http://127.0.0.1:9333"); break
            except Exception: await asyncio.sleep(1)
        shot("exe_01_start.png")
        check(b is not None, "EXE 視窗開起來了（%.0f 秒）" % (time.time() - t0))
        if not b: return
        pg = None
        for _ in range(60):      # 連線口比畫面早開，等畫面真的出現
            pg = next((x for c_ in b.contexts for x in c_.pages if "127.0.0.1" in x.url), None)
            if pg: break
            await asyncio.sleep(.5)
        check(pg is not None, "EXE 畫面出現（%.0f 秒）" % (time.time() - t0))
        if not pg: return
        err = []; pg.on("pageerror", lambda e: err.append(str(e))); pg.set_default_timeout(15000)
        await pg.wait_for_selector("#verTop", state="attached"); await pg.wait_for_timeout(2500)
        await pg.evaluate("fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user:'siong',password:'siongtech106'})})")
        await pg.reload(); await pg.wait_for_timeout(4000)
        v = await pg.inner_text("#verTop"); check(v.strip("v ") in os.path.basename(EXE), "版本 " + v)
        print("   視窗", await pg.evaluate("[innerWidth,innerHeight,devicePixelRatio]"), "正黑體", await pg.evaluate("document.fonts.check('14px \\\"Microsoft JhengHei\\\"')"))
        check("已連線" in await pg.inner_text("#connState"), "PLC：" + await pg.inner_text("#connState"))
        check("已連線" in await pg.inner_text("#aoiState"), "IV4：" + await pg.inner_text("#aoiState"))
        t = await pg.inner_text("#spCur"); check(len(t.split(".")[-1]) == 2 and "." in t, "當前車速兩位小數：" + t)
        await pg.click("#btnStart"); await pg.wait_for_timeout(6000); shot("exe_02_monitor.png")
        check("採樣中" in await pg.inner_text("body"), "開始採集")
        n = 3
        await pg.click('#tabs a[data-tab="aoi"]'); await pg.click('#btnAStart'); await pg.wait_for_timeout(12000); shot("exe_02b_aoi.png")
        check("檢查中" in await pg.inner_text("#btnAStart"), "開始檢查")
        for tab in await pg.eval_on_selector_all("#tabs a[data-tab]", "e=>e.map(x=>x.dataset.tab)"):
            await pg.click('#tabs a[data-tab="%s"]' % tab); await pg.wait_for_timeout(500)
            for sub in await pg.eval_on_selector_all("#sub-%s .pills a[data-sub]" % tab, "e=>e.filter(x=>x.offsetParent).map(x=>x.dataset.sub)") or [None]:
                if sub: await pg.click('#sub-%s .pills a[data-sub="%s"]' % (tab, sub)); await pg.wait_for_timeout(900)
                r = await pg.evaluate(CLIP); check(not r, "%s／%s 沒有字被切 %s" % (tab, sub or "-", r[:6] if r else ""))
                await pg.screenshot(path=os.path.join(SH, "exe_%02d_%s_%s.png" % (n, tab, sub or "x"))); n += 1
        await pg.evaluate("()=>{const t={spSet:'400.00',spCur:'419.73',diskLabel:'硬碟剩餘（C:）',diskFree:'119.9 GB',diskTotal:'／931 GB',connState:'斷線：AOI、糊箱機'};for(const k in t)document.getElementById(k).textContent=t[k]}")
        r = await pg.evaluate(JS); check(not r, "表頭放最長的字也沒切到 %s" % (r or "")); await pg.locator(".top").screenshot(path=os.path.join(SH, "exe_header.png"))
        await pg.click('#tabs a[data-tab="mon"]'); await pg.click('#sub-mon .pills a[data-sub="chart"]'); await pg.click("#btnStop"); await pg.wait_for_timeout(7000)
        check(not err, "沒有 JS 錯誤 %s" % err[:2])
        csv = [os.path.join(r, f) for r, _, fs in os.walk(os.path.join(W, "rec")) for f in fs if f.endswith(".csv")]
        check(csv and len(open(csv[0], encoding="utf-8-sig").readlines()) > 5, "記錄檔有寫 %d 個" % len(csv))
        jpg = [f for r, _, fs in os.walk(os.path.join(W, "img")) for f in fs if f.lower().endswith((".jpg", ".jpeg", ".png"))]
        check(jpg, "IV4 照片有收到 %d 張" % len(jpg))
try: asyncio.run(main())
except Exception: BAD.append("例外"); traceback.print_exc()
check(app.poll() is None, "EXE 沒有自己關掉")
# 同一台電腦把 EXE 打開兩次：第二支要自動換網頁埠，兩支都活著
W2 = tempfile.mkdtemp(); app2 = subprocess.Popen([EXE], env=dict(os.environ, AOI_DATA=W2)); L2 = os.path.join(W2, "logger.log"); t2 = ""
for _ in range(60):
    t2 = open(L2, encoding="utf-8", errors="replace").read() if os.path.exists(L2) else ""
    if "啟動，網頁 Port" in t2: break
    time.sleep(1)
time.sleep(5); shot("exe_90_second.png")
import re, urllib.request
pt = [int(x) for x in re.findall("啟動，網頁 Port (\\d+)", t2)]; check(pt and pt[0] != 8080, "EXE 打開兩次：第二支自動換埠 %s" % pt)
check(app.poll() is None and app2.poll() is None, "兩支都沒有關掉")
for q in [8080] + pt: check(b"</html>" in urllib.request.urlopen("http://127.0.0.1:%d/" % q, timeout=10).read(), "Port %d 畫面開得起來" % q)
subprocess.run(["taskkill", "/F", "/T", "/PID", str(app2.pid)], capture_output=True)
log = os.path.join(W, "logger.log"); txt = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
check("漏觸發／對位重來" not in txt and "重新對位" not in txt, "照片都對到自己的紙，沒有誤報漏觸發"); check("Traceback" not in txt, "記錄檔沒有程式錯誤"); print(txt[-1500:])
subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True); sim.kill()
print("全部通過：%d 項" % ok if not BAD else "失敗 %d 項：%s" % (len(BAD), BAD)); sys.stdout.flush(); os._exit(bool(BAD))
