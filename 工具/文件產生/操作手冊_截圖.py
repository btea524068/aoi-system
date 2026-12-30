# -*- coding: utf-8 -*-
"""操作手冊 v4.3 截圖：先開示範環境（測試/run_demo.py）並灌資料，再跑這支。圖檔存在 手冊/圖/"""
import os, json, sys
from playwright.sync_api import sync_playwright
D = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(D, "圖"); os.makedirs(OUT, exist_ok=True)
info = json.load(open(os.environ.get("DEMO_OUT", "/tmp/demo1.out")))
URL = "http://127.0.0.1:%d/" % info["port"]
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")

BADGE = """(items)=>{document.querySelectorAll('.mbadge').forEach(e=>e.remove());
 items.forEach(([sel,n,dx,dy])=>{const el=document.querySelector(sel); if(!el) return; const r=el.getBoundingClientRect();
  const b=document.createElement('div'); b.className='mbadge'; b.textContent=n;
  b.style.cssText='position:fixed;z-index:9999;width:30px;height:30px;border-radius:50%;background:#e11d2e;color:#fff;font:700 17px/30px sans-serif;text-align:center;box-shadow:0 0 0 3px #fff,0 2px 6px rgba(0,0,0,.4)';
  b.style.left=(r.left+(dx||0)-8)+'px'; b.style.top=(r.top+(dy||0)-8)+'px'; document.body.appendChild(b);
  const o=document.createElement('div'); o.className='mbadge'; o.style.cssText='position:fixed;z-index:9998;border:3px solid #e11d2e;border-radius:6px;pointer-events:none';
  o.style.left=(r.left-3)+'px'; o.style.top=(r.top-3)+'px'; o.style.width=(r.width+6)+'px'; o.style.height=(r.height+6)+'px'; document.body.appendChild(o);});}"""

def go(pg, tab, sub=None, wait=1200):
    pg.click('#tabs a[data-tab="%s"]' % tab); pg.wait_for_timeout(500)
    if sub:
        pg.click('#sub-%s .pills a[data-sub="%s"]' % (tab, sub))
    pg.wait_for_timeout(wait)

def shot(pg, name, badges=None, clip=None):
    pg.evaluate(BADGE, badges or [])
    kw = {"path": os.path.join(OUT, name + ".png")}
    if clip:
        kw["clip"] = clip
    pg.screenshot(**kw)
    pg.evaluate(BADGE, [])

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1920, "height": 1080})
    ctx.add_cookies([{"name": "daq_local", "value": info["token"], "url": URL}])
    pg = ctx.new_page()
    pg.goto(URL); pg.wait_for_timeout(2000)
    # 未登入的畫面（操作員日常就是這樣）
    go(pg, "mon", "chart", 2500)
    shot(pg, "m_main", [["#boxPlc", 1], ["#boxAoi", 2], ["#boxOrder", 3], ["#boxSpeed", 4], ["#boxDisk", 5], ["#btnMalarm", 6], ["#btnShift", 7],
                        ["#tabs a[data-tab=mon]", 8], ["#sub-mon .pills", 9], ["#btnStart", 10], ["#btnStop", 11]])
    shot(pg, "m_top", [], {"x": 0, "y": 0, "width": 1920, "height": 84})
    pg.click("#btnPlcPop"); pg.wait_for_timeout(600)
    shot(pg, "m_plcpop", [], {"x": 150, "y": 70, "width": 600, "height": 300}); pg.click("#plcPopX")
    pg.evaluate("()=>{document.querySelector('#cbVer .cbbtn').disabled=false;document.querySelector('#btnOrdAdd').disabled=false}")
    pg.click("#cbVer .cbbtn", force=True); pg.wait_for_timeout(700); pg.fill("#cbQ", "2412"); pg.wait_for_timeout(700)
    shot(pg, "m_combo", [], {"x": 690, "y": 0, "width": 520, "height": 420}); pg.keyboard.press("Escape"); pg.mouse.click(1000, 600)
    pg.evaluate("()=>{document.querySelector('#btnOrdAdd').disabled=false}")
    pg.click("#btnOrdAdd", force=True); pg.wait_for_timeout(600)
    shot(pg, "m_add", [], {"x": 640, "y": 150, "width": 640, "height": 640}); pg.click("#modalBtns button")
    pg.click("#btnShift"); pg.wait_for_timeout(600)
    shot(pg, "m_shift", [], {"x": 640, "y": 250, "width": 640, "height": 480}); pg.click("#modalBtns button")
    go(pg, "mon", "chart", 1500)
    shot(pg, "m_chart", [["#chartWrap", 1], ["#cCur", 2], ["#pollInfo", 3], ["#tagBox", 4], ["#arrBody", 5], ["#btnArrExport", 6]])
    go(pg, "mon", "rec", 1500)
    shot(pg, "m_rec", [["#recFC", 1], ["#fileBody", 2], ["#viewer", 3]])
    go(pg, "mon", "log", 1200); shot(pg, "m_log")
    go(pg, "mon", "shift", 1500); shot(pg, "m_oee", [["#shToday", 1], ["#shOee", 2], ["#shBar", 3], ["#sh7", 4]])
    go(pg, "aoi", "home", 2500)
    shot(pg, "m_aoi", [["#phBox", 1], ["#phThumbs", 2], ["#phFirst", 3], ["#phNgShotPrev", 4], ["#capTotal", 5], ["#jSheet", 6], ["#rjCard", 7], ["#cBOk", 8, -40, 0],
                       ["#btnAStart", 9], ["#btnAStop", 10], ["#sub-aoi .subctl .lampbox", 11]])
    shot(pg, "m_counts", [], {"x": 1430, "y": 440, "width": 490, "height": 280})
    go(pg, "aoi", "ng", 1500); shot(pg, "m_ng")
    go(pg, "aoi", "wall", 2500); shot(pg, "m_wall", [["#wallPos", 1], ["#wallScope", 2], ["#wallBox", 3, 20, 20]])
    go(pg, "aoi", "reject", 1500); shot(pg, "m_reject", [["#rjBundle", 1], ["#rjWarn", 2], ["#btnAlarmReset", 3], ["#rjBody", 4]])
    go(pg, "alarm", None, 1800); shot(pg, "m_alarm", [["#maNow", 1], ["#btnMaReset", 2], ["#maHist", 3], ["#maStopBars", 4]])
    # 停機原因視窗（跟程式跳出來的一樣）
    pg.evaluate("""()=>{document.getElementById('modalTitle').textContent='停機中，請選擇原因';
      document.getElementById('modalBody').innerHTML='<p class="note" style="font-size:14px;color:#1d2733">22:31:05 起車速為 0，已停機 2:14 。</p><div class="dtpick">'+['換單／換版','缺紙','卡紙','清潔印刷版','機械故障','休息／用餐','缺墨','電氣異常','其他'].map(r=>'<button type="button" class="btn plain mid">'+r+'</button>').join('')+'</div><p class="note">清單由主管或管理員在公共頁維護；不選也能關閉，報表會記成「未填原因」。</p>';
      document.getElementById('modalBtns').innerHTML='<button class="btn plain">稍後再填</button>'; document.getElementById('modal').hidden=false;}""")
    pg.wait_for_timeout(300); shot(pg, "m_dt", [], {"x": 660, "y": 260, "width": 600, "height": 470})
    pg.evaluate("()=>{document.getElementById('modal').hidden=true}")
    # 登入視窗
    pg.click('#tabs a[data-tab="set"]'); pg.wait_for_timeout(700)
    shot(pg, "m_login", [], {"x": 640, "y": 250, "width": 640, "height": 420})
    pg.keyboard.press("Escape")
    # 右鍵選單
    pg.mouse.click(1000, 700, button="right"); pg.wait_for_timeout(400)
    shot(pg, "m_ctx", [], {"x": 990, "y": 690, "width": 280, "height": 260}); pg.keyboard.press("Escape"); pg.mouse.click(1500, 600)
    ctx.close()
    # 手機
    m = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True)
    m.add_cookies([{"name": "daq_local", "value": info["token"], "url": URL}])
    mp = m.new_page(); mp.goto(URL); mp.wait_for_timeout(2500)
    mp.screenshot(path=os.path.join(OUT, "m_phone.png"))
    b.close()
print("截圖完成：", sorted(os.listdir(OUT)))
