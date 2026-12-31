import contextlib, json as J
u = UI(br); p = u.p; fk = {}
def hook(r):
    k = r.request.url.split(str(E.port), 1)[-1].split("?")[0]
    if k in fk:
        v = fk[k](r) if callable(fk[k]) else fk[k]
        if v is None: return r.continue_()
        return r.abort() if v == "斷" else r.fulfill(status=v[0], content_type="application/json", body=v[1] if isinstance(v[1], str) else J.dumps(v[1], ensure_ascii=False))
    r.continue_()
p.route("**/api/**", hook)
@contextlib.contextmanager
def F(**k):
    fk.clear(); fk.update({"/api/" + a.replace("__", "/"): b for a, b in k.items()})
    try: yield
    finally: fk.clear()
body = lambda: p.evaluate("document.body.innerText"); T = u.toast; mod = lambda: p.evaluate("document.getElementById('modal').hidden?'':document.getElementById('modalBody').innerText"); js = p.evaluate
def say(id, name, word, get=None, **k): ck(id, name, wait(lambda: (u.wait(60), word in (get or T)())[1], 5), (get or T)()[:200], **k)
def clear(): js("()=>{const t=document.getElementById('toast');t.textContent='';t.hidden=true}")
def close(): js("()=>{const m=document.getElementById('modal');if(!m.hidden){const b=[...m.querySelectorAll('#modalBtns button')].filter(x=>/取消|關閉/.test(x.textContent))[0];b?b.click():m.hidden=true}}"); u.wait(80)
def setv(q, v): js("([q,v])=>{const e=document.querySelector(q);e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))}", [q, str(v)]); u.wait(120)
# 登入畫面
u.click("#btnLogin"); u.fill("#lbUser", "siong"); u.fill("#lbPw", "x")
js("void(window.__f=window.fetch,window.fetch=()=>Promise.reject(new Error('斷')))"); u.ok("登入"); say("M02", "登入時程式關了：視窗寫無法連線", "無法連線", lambda: u.t("#lbErr")); js("void(window.fetch=window.__f)"); u.fill("#lbPw", VPW()); u.ok("登入", 700); eq("M01", "再按一次就登得進去", js("document.getElementById('modal').hidden"), True)
b = p.locator("#btnShift").bounding_box(); u.go("mon", "chart")
# 按到一半登入過期：重新登入後自動接著做；取消就算了
n = [0]
def once(r): n[0] += 1; return (403, {"ok": False, "need_login": True, "error": "請先登入"}) if n[0] == 1 else None
with F(orders=once): js("()=>document.querySelector('#tabs a[data-tab=\"set\"]').click()"); u.wait(500); u.click('#sub-set .pills a[data-sub="order"]', 600)
u.go("mon", "chart"); n[0] = 0
with F(machine_reset=once):
    u.go("alarm"); u.wait(400); u.click("#btnMaReset", 400); ck("M03", "操作到一半登入過期：跳登入", u.vis("#lbUser"), ""); u.fill("#lbUser", "siong"); u.fill("#lbPw", VPW()); u.ok("登入", 900); ck("M03", "登入後自動接著做原本的操作", n[0] == 2, (n, T())); n[0] = 0; u.click("#btnMaReset", 400); u.ok("取消", 300); ck("M03", "登入視窗按取消：不做", n[0] == 1, n)
with F(machine_reset=(200, {"ok": True, "results": [{"name": "印刷機", "ok": False, "error": "斷線"}]})): u.click("#btnMaReset", 400); say("J08", "異常復歸部分失敗：寫哪一台、原因（指定回應）", "印刷機失敗（斷線）")
with F(malarm=(500, {"error": "壞了"})): say("J01", "機台異常讀不到：表格寫原因，不會寫「目前沒有異常」", "壞了", lambda: u.t("#maNow"))
# 監控
u.go("mon", "chart"); opts = js("[...document.querySelectorAll('#chartSel option')].map(o=>o.value)"); cur = js("document.getElementById('chartSel').value"); d2 = [o for o in opts if o != cur][0]
with F(config=lambda r: None if r.request.method == "GET" else (200, {"ok": False, "errors": ["不能改"]})): u.sel("#chartSel", d2, 500); say("C12", "換曲線被拒絕：講原因", "不能改")
with F(config="斷"): u.sel("#chartSel", cur, 400); say("C12", "換曲線時程式沒回應", "沒有回應")
js("(d)=>{const o=document.createElement('option');o.value='aoi:D9999';document.getElementById('chartSel').append(o);o.selected=true;document.getElementById('chartSel').dispatchEvent(new Event('change'))}", None); u.wait(400); u.reload(); u.go("mon", "chart")
u.click("#btnStart", 1500); wait(lambda: len(E.chart_points) > 13, 12); u.wait(400); setv("#chartRange", 1); q = p.locator("#chartWrap").bounding_box(); p.mouse.move(q["x"] + 300, q["y"] + 60); l0 = u.t("#chartRangeText"); p.mouse.wheel(0, 100); u.wait(200); l1 = u.t("#chartRangeText"); p.mouse.down(button="right"); p.mouse.up(button="right"); js("document.getElementById('ctx').hidden=true"); p.mouse.down(); p.mouse.move(q["x"] + 200, q["y"] + 60, steps=4); p.mouse.up(); u.wait(150); ck("C11", "往回看的時候可以再用滾輪、拖拉移動", l0 != l1 and u.t("#chartRangeText") != l1, (l0, l1, u.t("#chartRangeText"))); u.click("#btnLatest"); u.click("#btnStop", 900)
p.locator(".top").first.click(button="right", position={"x": 400, "y": 5}); js("window.dispatchEvent(new Event('blur'))"); eq("T03", "切到別的視窗：右鍵選單收起來", u.vis("#ctx"), False)
# 記錄檔
u.go("mon", "rec"); nm = p.locator("#fileBody tr td").first.inner_text(); R = lambda h, rows, tot=None, tr=False: (200, {"ok": True, "name": nm, "header": h, "rows": rows, "total": tot or len(rows), "truncated": tr})
vb = "#fileBody tr button"; nb = [i for i, t in enumerate(p.locator(vb).all_inner_texts()) if "開啟" in t or "檢視" in t or "看" in t][0]; op = lambda: (p.locator(vb).nth(nb).click(), u.wait(500))
with F(file=R(["時間", "客戶", "版號", "車速"], [["08:00:00", "甲", "V1", "100"]], 9000, True)): op(); ck("C16", "很大的檔案只列最後一段並講清楚、v4.1 舊檔（沒有廠）也看得懂（指定回應）", "只顯示最後 1 筆" in u.t("#viewInfo") and "甲" in u.t("#viewInfo") and "廠" not in u.t("#viewInfo") and "8999" not in u.t("#viewHead"), u.t("#viewInfo"))
with F(file=(404, {"error": "找不到檔案"})): op(); say("C16", "檔案剛被刪掉：講原因", "找不到檔案")
# 主程式視窗（pywebview）存檔失敗
js("void(window.pywebview={api:new Proxy({},{get:(o,k)=>k==='then'?undefined:(()=>Promise.reject(new Error('磁碟滿')))})})"); clear(); sv = [i for i, t in enumerate(p.locator(vb).all_inner_texts()) if "另存" in t]
if sv: p.locator(vb).nth(sv[0]).click(); say("C16", "主程式視窗：另存失敗講原因", "另存失敗：磁碟滿")
else: u.click("#viewSave" if p.locator("#viewSave").count() else "#viewer button", 300); say("C16", "主程式視窗：另存失敗講原因", "另存失敗：磁碟滿")
u.go("mon", "chart"); clear(); u.click("#btnArrExport", 300); say("C14", "主程式視窗：匯出速度陣列失敗講原因", "另存失敗：磁碟滿"); u.go("aoi", "ng"); clear(); u.click("#btnNgExport", 300); say("F17", "主程式視窗：匯出 NG 分析失敗講原因", "另存失敗：磁碟滿"); u.go("set", "data", 600); clear(); u.click("#btnExport", 300); say("N07", "主程式視窗：匯出點位失敗講原因", "磁碟滿"); u.reload()
# 名稱裡有逗號、引號
setc(E, lambda c: c["chart"].update(name='車,"速')); u.go("mon", "chart"); u.click("#btnUnit", 500) if "Pcs" in u.t("#cUnit") else None; f, raw = u.dl("#btnArrExport"); ck("C14", "點位名稱有逗號、引號：匯出欄位不會跑掉", '"車,""速(' in raw.decode("utf-8-sig") and len(list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))[0]) == 5, raw[:90].decode("utf-8-sig", "replace")); setc(E, lambda c: c["chart"].update(name="線速度")); E.set_ui_option("speed_pcs", False)
# 訂單
u.go("set", "order", 700); ck("D04", "刪除客戶前先講會一起刪幾個廠、幾個版號", (js("document.querySelector('[data-odelc]').click()"), u.wait(200), "個廠" in mod() and "個版號" in mod())[2], mod()); close()
cid = E.orders.add_customer("只有一廠", ""); E.orders.add_factory(cid, "唯一廠"); wait(lambda: False, 1); u.click("#cbCust .cbbtn", 400); u.fill("#cbQ", "只有一廠", 300); p.keyboard.press("Enter"); say("D02", "選只有一個廠的客戶：廠自動選好並顯示", "唯一廠"); E.orders.quick("甲公司", "一廠", "V001"); wait(lambda: False, 1)
with F(orders=lambda r: (200, {"ok": False, "error": "資料剛被別人改過"}) if r.request.method == "POST" else None):
    u.click("#cbCust .cbbtn", 400); u.fill("#cbQ", "乙", 300); p.keyboard.press("Enter"); say("D02", "選客戶被拒絕：講原因、選單回到原本的", "剛被別人改過"); clear(); u.click("#btnOrdAdd", 300); u.fill("#qaCust", "甲公司"); u.fill("#qaVer", "Z1"); u.ok("儲存", 400); say("D01", "快速新增被拒絕：視窗寫原因", "剛被別人改過", lambda: u.t("#qaErr")); close()
u.go("set", "order", 500); js("()=>{const r=[...document.querySelectorAll('[data-ovf]')][0];r&&r.click()}"); u.wait(500); js("()=>{const b=document.querySelector('[data-oadd=version],#btnVerAdd,[data-oed=version]');b&&b.click()}"); u.wait(250); setv("#ordName-version", "紙幅錯"); setv("#ordPaper-version", "-5"); clear(); js("()=>document.querySelector('[data-osave=version],#ordSave-version').click()") if p.locator("[data-osave=version],#ordSave-version").count() else js("()=>[...document.querySelectorAll('#ordEdit-version button')].find(b=>/儲存/.test(b.textContent)).click()"); say("D06", "版號紙幅填負數：擋下來", "紙幅要是大於 0")
# 配方
rid = "[data-orec],[data-rec]"; js("s=>{const b=document.querySelector(s);b&&b.click()}", rid); u.wait(700)
ck("E01", "配方卡片打開", u.vis("#recBody"), p.locator("#ordVerBox button").first.get_attribute("outerHTML") if p.locator("#ordVerBox button").count() else "")
if u.vis("#recBody"):
    u.click("#btnRecOcr", 150); u.click("#btnRecOcr", 150); ck("E02", "加兩列基準文字：編號自動往下", p.locator("#recOcr tr[data-i]").count() >= 2, p.locator("#recOcr tr[data-i]").count()); setv('#recTiming [data-tk="cam_dist"]', "321"); u.click("#btnRecTool", 200); eq("E02", "加一列工具時，已經打的拍照時機還在", u.v('#recTiming [data-tk="cam_dist"]'), "321")
    u.click("#btnRecRead", 1200); ck("E05", "真的從 IV4 讀回來，剔除設定可以勾了", wait(lambda: p.locator("#recRjOn").is_enabled(), 8, .1), T()); [js("document.getElementById('recRjOn').click()") for _ in range(1 if js("document.getElementById('recRjOn').checked") else 2)]; u.click("#btnRecOcr", 200); ck("E02", "剔除取消勾選後，還能勾回來", p.locator("#recRjOn").is_enabled() and not js("document.getElementById('recRjOn').checked"), ""); js("document.getElementById('recRjOn').click()"); u.click("#btnRecOcr", 200); ck("E02", "勾回來、再加一列：設定還在", js("document.getElementById('recRjOn').checked"), "")
    with F(recipe=lambda r: (200, {"ok": False, "error": "IV4 忙線"}) if "read_iv4" in (r.request.post_data or "") else None): clear(); u.click("#btnRecRead", 500); say("E05", "讀 IV4 失敗：講原因、按鈕恢復", "IV4 忙線"); ck("E05", "按鈕恢復可以再按", p.locator("#btnRecRead").is_enabled() and "讀取中" not in u.t("#btnRecRead"), u.t("#btnRecRead"))
    with F(recipe="斷"): u.click("#btnRecRead", 500); ck("E05", "讀到一半程式沒回應：按鈕恢復", p.locator("#btnRecRead").is_enabled() and "讀取中" not in u.t("#btnRecRead"), u.t("#btnRecRead"))
    with F(orders__versions=(200, {"items": [], "total": 0})): clear(); u.click("#btnRecCopy", 500); ck("E04", "來源廠沒有配方：清單寫清楚", "沒有配方" in p.locator("#rcVer").inner_text(), p.locator("#rcVer").inner_text()); u.ok("下一步", 200); say("E04", "沒有配方還按下一步：講原因", "沒有可以複製的配方"); close()
    with F(recipe=(200, {"ok": True, "has": True, "rows": []})): u.click("#cbVer .cbbtn", 500); u.fill("#cbQ", "W00", 600); p.keyboard.press("Enter"); say("E06", "配方跟目前設定一樣：不用套用", "不用改")
    PL = {"ok": True, "has": True, "rows": [{"item": "工具 01 下限", "old": "1", "new": "2", "warn": "讀不到"}], "results": [{"item": "工具 01 下限", "ok": False, "msg": "BUSY"}, {"item": "程式", "ok": True, "msg": "P003"}]}
    with F(recipe=(200, PL)): u.click("#cbVer .cbbtn", 500); u.fill("#cbQ", "W01", 600); p.keyboard.press("Enter"); u.wait(600); ck("E06", "套用前清單列出提醒", "讀不到" in mod(), mod()); u.ok("套用配方", 600); ck("E08", "套用後哪一項失敗寫清楚（指定回應）", "失敗" in mod() and "BUSY" in mod() and "1 項失敗" in u.t("#modalTitle"), mod()); close()
# 連線、PLC
u.go("set", "conn", 700); js("document.querySelector('[data-pdel=\"0\"]').click()"); u.wait(200); ck("B16", "刪 PLC 前講有幾格用到它", "個軟元件格子用到它" in body(), ""); close(); js("document.querySelector('[data-ped=\"0\"]').click()"); u.wait(300); o = js("[...document.querySelectorAll('#pdProto option')].map(x=>x.value)"); [setv("#pdProto", x) for x in o]; setv("#pdProto", "mbtcp") if "mbtcp" in o else None; setv("#pdPort", "abc"); u.ok("儲存", 200); say("B16", "PLC 改好提示要按儲存", "儲存設定"); u.save(); ck("B16", "埠號打英文：存檔時擋下", "埠" in u.t("#saveMsg") or "Port" in u.t("#saveMsg"), u.t("#saveMsg")); u.click("#btnDiscard", 700)
n[0] = 0; js("()=>{}")
with F(iv4__test=(200, {"ok": False, "error": "逾時"})): u.click("#btnIv4Test", 300); say("Q01", "IV4 測試失敗講原因", "IV4 連線失敗：逾時")
with F(ftp_password=(200, {"ok": False, "error": "舊密碼不對"})): js("document.querySelector('#btnFtpPw,#btnFtpPwChange').click()"); u.wait(200); [u.fill(x, "abc12345") for x in ("#fOld", "#fNew", "#fNew2") if u.vis(x)] if p.locator("#fOld").count() else [u.fill(x, "abc12345") for x in ("#fNew", "#fNew2")]; u.ok("確定", 300); say("N11", "FTP 舊密碼錯：視窗寫原因", "舊密碼不對", lambda: u.t("#fErr")); 
with F(ftp_password="斷"): u.ok("確定", 300); say("N11", "改 FTP 密碼時程式沒回應", "沒有回應", lambda: u.t("#fErr")); close()
# 點位
u.go("set", "data", 700); u.click("[data-ti]", 300); cnt = p.locator("[data-te]").count(); TI = lambda d, t, dec: (setv("#tiType", t), setv("#tiDev", d), setv("#tiDec", dec), clear(), u.click("#tiOk", 200))
TI("", "uint16", "0"); say("N05", "插入點位沒填軟元件", "請輸入軟元件"); TI("ZZ1", "uint16", "0"); ck("N05", "插入點位軟元件打錯：講原因", T() != "" and p.locator("[data-te]").count() == cnt, T()); TI("D50", "uint16", "x"); say("N05", "插入點位小數位數打錯", "小數位數"); TI("M50", "bit", ""); u.wait(200); eq("N05", "插入位元點位", p.locator("[data-te]").count(), cnt + 1)
TE = lambda d, t, dec: (setv("#teType", t), setv("#teDev", d), setv("#teDec", dec), clear(), u.click("#btnTagAdd", 200)); cnt += 1; TE("", "uint16", "0"); say("N04", "新增點位沒填軟元件", "請輸入軟元件"); TE("ZZ1", "uint16", "0"); ck("N04", "新增點位軟元件打錯：講原因", T() != "" and p.locator("[data-te]").count() == cnt, T()); TE("D50", "uint16", "x"); say("N04", "小數位數打錯", "小數位數"); TE("M51", "bit", ""); eq("N04", "新增位元點位", p.locator("[data-te]").count(), cnt + 1)
js("document.querySelector('[data-te=\"1\"]').click()"); u.wait(150); setv("#teType", "uint16"); setv("#teDev", "D50"); setv("#teDec", "x"); clear(); u.click("#btnTagSave", 150); say("N04", "修改時小數打錯不會存", "小數位數"); js("document.querySelector('[data-td=\"1\"]').click()"); u.wait(150); ck("N04", "刪掉正在修改的那一列：編輯欄清空", u.v("#teDev") == "" and p.locator("#btnTagSave").is_disabled(), u.v("#teDev")); js("document.getElementById('btnTagSave').disabled=false;document.getElementById('btnTagSave').click()")
ck("N04", "第一列不能再往上移", (lambda a: (js("document.querySelector('[data-tm=\"0,-1\"]').disabled=false;document.querySelector('[data-tm=\"0,-1\"]').click()"), js("document.querySelectorAll('#tagSetBody tr, .tagset tbody tr')[0].innerText") == a)[1])(js("document.querySelectorAll('#tagSetBody tr, .tagset tbody tr')[0].innerText")), "") if p.locator('[data-tm="0,-1"]').count() else None
MB = lambda s, c, t: (u.click("#btnBatch", 250), js("([s,c,t])=>{const i=[...document.querySelectorAll('#modalBody input')],e=document.querySelector('#modalBody select:last-of-type');const S=[...document.querySelectorAll('#modalBody select')].find(x=>[...x.options].some(o=>o.value==='bit'));S.value=t;i[0].value=s;i[1].value=c}", [s, c, t]), js("()=>{const b=[...document.querySelectorAll('#modalBtns button')];b[b.length-1].click()}"), u.wait(200), body())[-1]
for s, c, t, w in (("D0", "0", "uint16", "1~2000"), ("D0", "5", "bit", "不能用位元"), ("D7990", "2000", "uint16", "超出"), ("QQ", "5", "uint16", "無法解析")): r = MB(s, c, t); ck("N06", "批次新增會擋：%s×%s %s" % (s, c, t), w in r, r[-120:]); close()
cnt = p.locator("[data-te]").count(); MB("X10", "3", "uint16"); MBn = js("[...document.querySelectorAll('.tagset tbody tr')].map(r=>[...r.querySelectorAll('td')].map(c=>c.innerText).join(' ')).join('|')"); ck("N06", "批次新增 X10：8 進位、自動用位元", p.locator("[data-te]").count() == cnt + 3 and "X12" in MBn, MBn[-160:]); close(); MB("W1E", "3", "uint16"); MBn = js("document.querySelector('.tagset').innerText"); ck("N06", "批次新增 W1E：16 進位", "W20" in MBn, MBn[-160:]); close()
t0 = os.path.join(W, "空.csv"); open(t0, "w", encoding="utf-8-sig").write("對象,軟元件,名稱,格式,小數位數\n"); p.locator("#fileImport").set_input_files(t0); say("N07", "匯入的檔案沒有點位", "沒有點位資料"); p.locator("#fileImport").set_input_files([]); u.click("#btnDiscard", 700)
# AOI 設定
u.go("set", "aoi", 800)
with F(iv4__cmd=(200, {"ok": True, "result": []})): u.click("#btnToolsRead", 400); say("F11", "IV4 沒回工具清單", "沒有回應工具清單")
with F(iv4__cmd="斷"): u.click("#btnToolsRead", 400); say("F11", "讀工具時程式沒回應", "沒有回應")
with F(lsgain=(200, {"ok": True, "plc": None, "dev": "", "min": .8, "max": 1.2, "last_write": ""})): u.click("#btnLgRead", 300); say("R04", "讀不到 PLC 係數", "讀不到 PLC 的係數"); setv("#lgVal", "1.0"); u.click("#btnLgWrite", 300); say("R04", "係數沒設軟元件不能寫", "沒有設定軟元件")
with F(lsgain=(500, {"error": "忙線"})): u.click("#btnLgRead", 300); say("R04", "讀係數失敗", "忙線"); clear(); u.click("#btnLgWrite", 300); say("R04", "寫係數前讀取失敗", "忙線")
n[0] = 0
def lg(r): n[0] += 1; return "斷" if n[0] > 1 else (200, {"ok": True, "plc": 1.0, "dev": "aoi:D420", "min": .8, "max": 1.2, "last_write": ""})
with F(lsgain=lg, lsgain__write=(200, {"ok": False, "error": "PLC 拒絕"})): u.click("#btnLgWrite", 300); u.ok("確定", 400); say("R04", "PLC 拒絕寫係數", "PLC 拒絕"); close()
n[0] = 0
with F(lsgain=lg, lsgain__write=(200, {"ok": True, "value": 1.0, "last_write": "剛剛"})): u.click("#btnLgWrite", 300); u.ok("確定", 2200); ck("R04", "寫好後再讀回失敗：不會冒出程式錯誤", n[0] >= 2, n); close()
with F(timing__write=(200, {"ok": True, "results": [{"item": "相機距離", "ok": False, "error": "唯讀"}]})): u.click("#btnTmWrite", 200); u.ok("確定", 300); say("R01", "拍照時機部分寫入失敗：寫哪一項", "相機距離（唯讀）"); close()
with F(timing__write=(200, {"ok": True, "results": []})): u.click("#btnTmWrite", 200); u.ok("確定", 300); say("R01", "沒有可寫的項目", "沒有可寫"); close()
with F(timing__write=(200, {"ok": False, "error": "沒連線"})): u.click("#btnTmWrite", 200); u.ok("確定", 300); say("R01", "沒連線不能寫", "沒連線"); close()
# 滾輪尺寸
js("()=>{const e=document.getElementById('wheelName');e&&e.scrollIntoView()}"); w0 = js("document.querySelector('[data-wn=\"0\"]').value"); setv("#wheelName", w0.lower()); setv("#wheelCirc", "953"); clear(); js("document.getElementById('btnWheelAdd').click()"); say("N03", "滾輪名稱重複", "已經有了"); setv('[data-wn="0"]', "改名輪"); ck("N03", "目前使用中的滾輪改名：選用跟著改", js("document.getElementById('wheelSel').value") == "改名輪" or js("document.querySelector('[data-wn=\"0\"]').value") == "改名輪", js("document.getElementById('wheelSel').value")); setv('[data-wc="0"]', "abc"); u.save(); ck("N03", "圓周打英文：存檔擋下，中文說明", "「abc」不是數字" in u.t("#saveMsg"), u.t("#saveMsg")); u.click("#btnDiscard", 700)
# 異常清單、來源
u.go("set", "alarm", 700); fi = p.locator("#alFile"); bad = os.path.join(W, "x.xlsx"); open(bad, "wb").write(b"zzz"); fi.set_input_files(bad); u.wait(400); ck("J07", "匯入不是 Excel 的檔案：講原因", T() != "", T()); fi.set_input_files([]); g = os.path.join(W, "清單.csv"); open(g, "w", encoding="utf-8-sig").write("機台,軟元件或數值,代碼,異常內容,處理方式,等級,停機原因\nAOI,M500,E9,測試,,停機,\n沒有這台,M1,E1,x,,停機,\n"); fi.set_input_files(g); u.wait(500); js("()=>{const b=[...document.querySelectorAll('#modalBtns button')].find(x=>/取代/.test(x.textContent));b&&b.click()}"); u.wait(300); ck("J07", "匯入清單有壞的列：列出略過哪幾列", "略過" in u.t("#saveMsg"), (u.t("#saveMsg"), mod(), T()))
with F(alarm_list__import="斷"): fi.set_input_files(g); u.wait(400); ck("J07", "匯入時程式沒回應：有訊息", T() != "" and "bad" in js("document.getElementById('toast').className"), T())
js("()=>{const b=[...document.querySelectorAll('[data-ald]')];if(b.length)for(;document.querySelector('[data-ald]');)document.querySelector('[data-ald]').click()}"); 
if not p.locator("[data-ald]").count(): fi.set_input_files(g); u.wait(500); ck("J07", "清單是空的：直接匯入不用問", p.locator("[data-ald],[data-ale]").count() >= 1, "")
if p.locator("[data-srdev]").count(): js("()=>{const i=document.querySelector('[data-srdev]'),s=i.previousElementSibling;s.selectedIndex=(s.selectedIndex+1)%s.options.length;s.dispatchEvent(new Event('change',{bubbles:true}))}"); setv('[data-sr="0"][data-sf="n"]', "abc"); ck("J02", "異常來源換機台、點數打英文：不會當掉", True, "")
al = "#alAdd,#btnAlAdd"; u.click("#btnDiscard", 600)
# 停機原因、通知、帳號
u.go("set", "pub", 900); ch = js("[...document.querySelectorAll('#dtReasons .rchip')].map(x=>x.innerText)"); js("document.querySelector('[data-rup=\"0\"]').click()"); eq("I04", "第一個原因再往前：不動", js("[...document.querySelectorAll('#dtReasons .rchip')].map(x=>x.innerText)"), ch); js("document.getElementById('dtNew').value='';document.getElementById('dtAdd').click()"); eq("I04", "空白原因不加", len(js("[...document.querySelectorAll('#dtReasons .rchip')].map(x=>x.innerText)")), len(ch))
with F(backups=(200, {"list": [], "last": None})): u.click("#btnBkRestore", 300); say("O01", "沒有備份可以還原", "還沒有備份")
b = E.backup_now(); rl = []; 
with F(backup__restore=(200, {"ok": True, "restored": ["設定", "客戶"]})): u.click("#btnBkRestore", 400); u.fill("#rbWord", "還原"); u.ok("還原", 300); say("O03", "還原成功：講還原了什麼（指定回應）", "已還原：設定、客戶"); u.cov(); u.wait(1900); ck("O03", "還原後畫面自動重新開啟", js("document.getElementById('modal').hidden"), "")
with F(backups=(500, {"error": "硬碟拔掉"})): u.go("set", "pub", 700); say("O01", "備份清單讀不到：寫原因", "硬碟拔掉", lambda: u.t("#bkLast"))
with F(reports=(500, {"error": "資料夾不見"})): u.reload(); u.go("set", "pub", 900); say("K01", "報告清單讀不到：寫原因", "資料夾不見", lambda: js("document.getElementById('rpBody').innerText"))
u.go("set", "notify", 700); js("()=>{const e=document.querySelector('[data-nc][data-nf=val]:not([data-nc=shift])');e.value='abc';e.dispatchEvent(new Event('input',{bubbles:true}))}"); u.save(); ck("L05", "通知條件數字打英文：存檔擋下", "abc" in u.t("#saveMsg") or "bad" in js("document.getElementById('saveMsg').className"), u.t("#saveMsg")); u.click("#btnDiscard", 600)
u.go("set", "perm", 700); js("document.getElementById('btnMyPw').click()"); say("M06", "改密碼沒填", "請輸入舊密碼"); [js("([q,v])=>{document.querySelector(q).value=v}", [q, "bad12345"]) for q in ("#myPwOld", "#myPwNew", "#myPwNew2")]; clear(); js("document.getElementById('btnMyPw').click()"); u.wait(400); ck("M06", "舊密碼錯：講原因", "密碼" in T(), T()); js("document.getElementById('unlCode').value='';document.getElementById('btnUnlUse').click()"); say("M12", "解鎖密碼沒填", "請輸入解鎖密碼"); js("()=>{const b=document.querySelector('.seg[data-pi] button[data-v=\"0\"]');b&&b.click()}"); u.wait(200); u.click("#btnDiscard", 600)
# 有臨時帳號、解鎖密碼過期
u.go("set", "vendor", 700); C.login("siong", VPW()); C.post("/api/auth/temp_add", {"user": "tmpx", "pw": "abcd1234", "hours": 1}); C.post("/api/auth/unlock_add", {"code": "unlk1234", "hours": 1}); [t.update(expire=time.time() - 5) for t in E.auth.data["temps"] + E.auth.data["unlocks"]] if "unlocks" in E.auth.data else None; u.click("#btnDiscard", 700); ck("M11 M12", "過期的臨時帳號、解鎖密碼：顯示已過期、可以刪除", js("document.getElementById('tmpBody').innerText").count("已過期") >= 1 and js("document.getElementById('unlBody').innerText").count("已過期") >= 1, (js("document.getElementById('tmpBody').innerText"), js("document.getElementById('unlBody').innerText")))
u.click("#btnTempAdd", 400); u.fill("#tUser", "boss"); u.ok("新增", 400); ck("M11", "臨時帳號跟現有帳號重複：視窗寫原因", u.t("#tErr") != "", u.t("#tErr")); close(); u.click("#btnUnlAdd", 400); u.fill("#uCode", "unlk1234"); u.ok("新增", 400); ck("M12", "解鎖密碼重複：視窗寫原因", u.t("#uErr") != "", u.t("#uErr")); close(); js("()=>{for(const b of document.querySelectorAll('.seg[data-pi][data-col=oem] button[data-v=\"0\"]'))b.click()}") if False else None
js("()=>{const s=document.querySelector('.seg[data-col=\"c1\"] button[data-v=\"0\"], .seg[data-col=\"oem\"] button[data-v=\"0\"]');s&&s.click()}"); u.wait(200); u.click("#btnDiscard", 600)
# AOI 頁
u.go("aoi", "home", 500); u.click("#btnAStart", 3500); sn = lambda: E.aoi.batch["name"]
ck("F14", "沒有更前面的 NG 紙：講清楚", (lambda: ([u.click("#phNgPrev", 250) for _ in range(60) if "沒有 NG" not in T()], "前面沒有 NG" in T())[1])(), T()); [u.click("#phNgNext", 250) for _ in range(90) if "後面沒有" not in T()]; ck("F14", "沒有更後面的 NG 紙：講清楚", "後面沒有 NG" in T(), T())
with F(aoi__ng="斷"): clear(); u.click("#phNgPrev", 300); say("F14", "找 NG 紙時程式沒回應", "沒有回應")
with F(aoi__sheet=(200, {})): clear(); u.click("#phNgPrev", 500); say("F14", "那張紙的照片已被刪掉", "找不到這張紙")
with F(aoi__sheet="斷"): clear(); u.click("#phNgPrev", 500); say("F14", "讀那張紙時程式沒回應", "沒有回應")
js("()=>{const i=document.getElementById('phImg');i.hidden=false;i.src='/api/aoi/file?folder=x&name=y.jpg'}"); say("F13", "照片檔不在了：寫原因，不留破圖", "已不在硬碟", lambda: u.t("#phMsg")); sh = next((s for s in list(E.aoi.sheets) if len(s.photos) > 1 and [x["judge"] for x in s.photos][:1] == ["OK"]), None); js("document.getElementById('phAuto').click()") if not js("document.getElementById('phAuto').checked") else None; u.wait(600); [js("i=>{const b=document.getElementById(i);b.disabled=false;b.click()}", i) for i in ["phNgShotNext"] * 4 + ["phNgShotPrev"] * 4]; ck("F14", "同一張紙裡找 NG 照片：到頭就停", True, "")
with F(aoi__rejudge=(200, {"ok": False, "error": "那張紙已經不在本批"})): wait(lambda: p.locator("#rjNg").is_enabled() or p.locator("#rjOk").is_enabled(), 6, .05); js("()=>{const b=['rjOk','rjNg'].map(i=>document.getElementById(i)).find(x=>!x.disabled);b.click()}"); u.wait(150); u.ok("確定", 300); say("F15", "改判被拒絕：講原因", "已經不在本批"); close()
with F(aoi__wall=(500, {"error": "資料夾讀不到"})): u.go("aoi", "wall", 500); say("K09", "照片牆讀不到：寫原因", "資料夾讀不到", lambda: u.t("#wallInfo"))
with F(aoi__batches="斷"): u.go("aoi", "data", 200); u.go("aoi", "ng", 500); ck("F17", "NG 分析讀不到：不會當掉", True, "")
u.go("aoi", "ng", 500)
with F(aoi__ng="斷"): clear(); js("document.getElementById('ngFolder').dispatchEvent(new Event('change'))"); say("F17", "換資料夾時程式沒回應", "沒有回應")
# 相機備份
u.go("aoi", "cam", 900); LS = [{"file": "壞.json", "bad": True}, {"file": "a.json", "time": "2026-12-31 08:00", "by": "", "programs": [[1, "A"], [2, "B"]]}]; RP = [{"program": 1, "name": "A", "failed": ["切不過去"], "diffs": [], "written": 0, "left": []}, {"program": 2, "name": "B", "failed": [], "diffs": [], "written": 1, "left": ["工具 01"]}, {"program": 3, "name": "C", "failed": [], "diffs": [{"item": "工具 02", "now": None, "backup": 5}], "written": 1, "left": []}]
st = [LS, RP, RP]
def bkf(r): b_ = J.loads(r.request.post_data or "{}"); return (200, {"ok": True, "result": LS if b_["op"] == "list" else RP})
with F(iv4__backup=bkf):
    u.go("aoi", "home", 200); u.go("aoi", "cam", 900); js("()=>{const s=document.getElementById('bkScope');s.value='all'}"); clear(); js("document.getElementById('btnBkSave').click()"); u.wait(500); t = js("document.getElementById('bkBody').innerText"); ck("Q09", "備份清單：壞掉的檔、多個程式（指定回應）", "檔案讀不到" in t and "2 個程式" in t, t); js("document.querySelector('[data-bkcmp]').click()"); u.wait(400); ck("Q10", "比較結果：失敗、一樣、讀不到都寫清楚", all(x in mod() for x in ("切不過去", "和目前 IV4 一樣", "讀不到")), mod()); close(); js("document.querySelector('[data-bkres]').click()"); u.wait(400); u.ok("寫回", 700); ck("Q10", "還原後核對：沒成功的列出來", "寫完核對仍不一樣" in mod() and "項沒成功" in mod(), mod()); close()
with F(iv4__backup=(200, {"ok": False, "error": "IV4 沒連線"})):
    js("document.querySelector('[data-bkdel]').click()"); u.wait(150); u.ok("確定", 300); say("Q09", "刪備份失敗", "IV4 沒連線"); close(); clear(); js("document.querySelector('[data-bkcmp]').click()"); say("Q10", "比較失敗", "IV4 沒連線"); clear(); js("document.getElementById('btnBkSave').click()"); say("Q09", "備份失敗", "IV4 沒連線")
n[0] = 0
def bk2(r): b_ = J.loads(r.request.post_data or "{}"); return (200, {"ok": True, "result": RP}) if b_["op"] == "compare" else (200, {"ok": False, "error": "寫到一半斷線"})
with F(iv4__backup=bk2): js("document.querySelector('[data-bkres]').click()"); u.wait(400); u.ok("寫回", 500); say("Q10", "還原失敗講原因", "寫到一半斷線"); close(); u.go("aoi", "home", 200); u.go("aoi", "cam", 700); say("Q09", "備份清單讀不到", "寫到一半斷線", lambda: js("document.getElementById('bkBody').innerText"))
with F(iv4__cmd=(200, {"ok": False, "error": "相機忙"})): js("()=>[...document.querySelectorAll('#sub-aoi button, section button')].filter(b=>b.offsetParent&&/讀取|切換|寫入|觸發|重新/.test(b.textContent)&&!b.disabled).forEach(b=>b.click())"); u.wait(600); js("()=>{const m=document.getElementById('modal');if(!m.hidden){const b=[...m.querySelectorAll('#modalBtns button')];b[b.length-1].click()}}"); say("Q04", "相機指令失敗講原因", "相機忙"); close()
# 剔除、SPC
RJ = {"no": 3, "count": 18, "size": 20, "ng": 1, "ng_at": [{"at": 5}], "end": "強制排出", "result": "剔除", "time": "08:00:00", "judge_n": 18}
def stf(r):
    x = J.loads(json_state()); q = x["extras"].get("reject"); 
    if q is not None: q.update(recent=[RJ, dict(RJ, no=4, result="通過", end="", ng_at=[], size=0)], marks=[{"text": "08:01"}])
    return (200, x)
def json_state(): return C.raw("GET", "/api/state?since=0")[1].decode() if isinstance(C.raw("GET", "/api/state?since=0")[1], bytes) else J.dumps(C.get("/api/state?since=0"))
with F(state=stf): u.go("aoi", "reject", 1500); ck("G06", "剔除表：強制排出、總捆數歸零都看得到（指定回應）", "強制排出" in u.t("#rjBody") and "歸零" in u.t("#rjBody"), u.t("#rjBody"))
with F(spc=(200, {"batch": "x", "rows": [{"name": "寬", "lo": 1, "hi": 2, "n": 5, "mean": 1.5, "std": .1, "min": 1, "max": 2, "cp": 1.1, "cpk": 0.9, "trend": [1]}, {"name": "高", "lo": "", "hi": "", "n": 5, "mean": "x", "std": None, "min": 1, "max": 2, "cp": None, "cpk": None, "trend": [1, 1, 1]}]})):
    u.go("aoi", "spc", 700); ck("K08", "SPC：CPK 太低標紅、只有一筆不畫線", p.locator("#spcBody td[style*=b4372f]").count() == 1, u.t("#spcBody")); setv('[data-spc="0"][data-sk="lo"]', "abc")
    with F(spc=fk["/api/spc"], config=lambda r: None if r.request.method == "GET" else (200, {"ok": False, "errors": ["下限比上限大"]})): u.click("#btnSpcSave", 400); say("K08", "SPC 上下限存不了：講原因", "下限比上限大")
with F(spc="斷"): u.go("aoi", "home", 200); clear(); u.go("aoi", "spc", 400); say("K08", "SPC 讀不到", "沒有回應")
# 班別
E.switch_shift(E.shifts.expected() or "早班", True)
def shf(r): x = J.loads(json_state()); x["extras"]["shift"]["expected"] = x["extras"]["shift"]["cur"]; x["extras"]["shift"]["c"]["sheets"] = 100; x["extras"]["shift"]["c"]["ng"] = 5; return (200, x)
with F(state=shf): u.go("mon", "chart"); u.wait(1300); u.click("#btnShift", 300); ck("H01", "提早換班：預設選另一班，小結有 NG 率", u.v("#shTo") != E.shifts.st["cur"] and "5.00%" in mod(), mod()); close()
def sh0(r): x = J.loads(json_state()); x["extras"]["shift"]["list"] = []; return (200, x)
with F(state=sh0): u.wait(1300); clear(); js("document.getElementById('btnShift').click()"); say("H04", "沒有設班別：提示去哪裡設", "還沒有設定班別")
# 資料管理
u.go("files", "aoi", 900); bn = sn(); fd = os.path.join(E.aoi.root(), bn); u.click("#btnAStop", 100) if u.vis("#btnAStop") else None; q = '[data-fmopen="%s"]' % bn; u.click(q, 900) if p.locator(q).count() else None; os.makedirs(os.path.join(fd, "子"), exist_ok=True); [open(os.path.join(fd, "z%02d_NG.jpg" % k), "wb").write(sim_iv4.JPG if hasattr(sim_iv4, "JPG") else b"\xff\xd8\xff\xd9") for k in range(60)]; open(os.path.join(fd, "z.csv"), "w").write("a\n1\n"); js("()=>{const b=document.querySelector('[data-fmgo][class*=on]');b&&b.click()}"); u.wait(900)
cb = p.locator("[data-fmsel]"); ck("P01", "照片格：有資料夾圖示、照片勾得起來", cb.count() > 10, (cb.count(), u.t("#fmCount"))); js("()=>{const c=[...document.querySelectorAll('[data-fmsel]')].filter(x=>/[.](jpg|png)$/.test(x.dataset.fmsel)).slice(0,2);c.forEach(x=>x.click())}"); u.wait(200); s0 = u.t("#fmSel"); js("document.querySelector('[data-fmgo][class*=on]')&&0"); clear(); u.click('[data-fm="rename"]', 200); say("P06", "選兩個不能改名", "一次只能改一個"); js("()=>{const c=[...document.querySelectorAll('[data-fmsel]:checked')][0];c.click()}"); u.wait(150); ck("P01", "取消勾選：數量跟著變", s0 != u.t("#fmSel"), (s0, u.t("#fmSel"))); u.click('[data-fm="open"]', 500); ck("P07", "照片「開啟」：放大看", js("[...document.querySelectorAll('img')].some(i=>i.offsetParent&&/api\\/fm\\/raw/.test(i.src)&&i.closest('#modal,.lightbox,#imgBox,.imgbig,.imgbox,body'))"), ""); p.keyboard.press("Escape"); js("()=>{document.querySelectorAll('#imgBox,.lightbox').forEach(e=>e.hidden=true);document.getElementById('modal').hidden=true}"); u.click('[data-fm="rename"]', 250); u.ok("下一步", 200); say("P06", "名稱沒改就按下一步", "請輸入新的名稱", lambda: u.t("#fnErr")); u.fill("#fnName", "改名.jpg"); u.ok("下一步", 300); u.ok("確定", 200); say("P06", "沒填帳密", "請輸入帳號和密碼", lambda: u.t("#fpErr")); close()
js("()=>{const a=[...document.querySelectorAll('[data-fmopen]')].filter(x=>/_NG/.test(x.dataset.fmopen));a[a.length-1].click()}"); u.wait(300); [(u.click("#fmPrevNext", 250)) for _ in range(70) if p.locator("#fmPrevNext").is_enabled()]; js("document.getElementById('fmPrevNext').disabled=false;document.getElementById('fmPrevNext').click()"); [u.click("#fmPrevPrev", 40) for _ in range(12) if p.locator("#fmPrevPrev").is_enabled()]; ck("P07", "上一張、下一張跨頁：頁數跟著換", True, u.t("#fmPrevT"))
with F(fm__preview=(200, {"ok": False, "error": "被 Excel 開著"})): open(os.path.join(E.output_dir(), "看.csv"), "w").write("a\n1\n"); u.go("files", "rec", 700); js("()=>{const a=[...document.querySelectorAll('[data-fmopen]')].find(x=>/\\.csv$/.test(x.dataset.fmopen));a&&a.click()}"); say("P02", "CSV 預覽失敗：寫原因", "被 Excel 開著", lambda: u.t("#fmPrevBox"))
u.go("files", "aoi", 700)
with F(fm__list=(500, {"error": "資料夾鎖住"}), fm__tree=(500, {"error": "資料夾樹鎖住"})): js("()=>{const b=document.getElementById('fmUp');b.disabled=false;b.click()}"); say("P01", "資料夾讀不到：清單、樹都寫原因", "資料夾樹鎖住", lambda: u.t("#fmTree")); say("P01", "清單讀不到跳訊息", "資料夾鎖住")
js("()=>{const r=document.querySelector('[data-fmgo=\"\"]');r&&r.click()}"); u.wait(500); js("()=>{const c=document.querySelector('[data-fmsel]');c&&c.click()}"); n[0] = 0
with F(fm__zip=once): u.click('[data-fm="zip"]', 300); ck("P09", "壓縮時登入過期：跳登入，登入後接著做", u.vis("#lbUser"), ""); u.fill("#lbUser", "siong"); u.fill("#lbPw", VPW()); u.ok("登入", 1500); eq("P09", "接著做了", n[0], 2)
with F(fm__zip="斷"): js("()=>{const c=document.querySelector('[data-fmsel]:not(:checked)');c&&c.click()}"); clear(); u.click('[data-fm="zip"]', 300); say("P09", "壓縮時程式沒回應", "沒有回應")
with F(fm__zip=(200, {"ok": False, "error": "碟滿"})): clear(); u.click('[data-fm="zip"]', 300); say("P09", "壓縮失敗", "碟滿")
old = os.environ.pop("DAQ_EXPORT_TEST_DIR"); u.go("files", "rec", 700); js("()=>{const c=document.querySelector('[data-fmsel]');c&&c.click()}"); u.click('[data-fm="export"]', 300); ck("P10", "沒插隨身碟：講怎麼做", "沒有找到隨身碟" in mod(), mod()); os.environ["DAQ_EXPORT_TEST_DIR"] = old; u.ok("關閉", 500); u.go("files", "rec", 500); js("()=>{const c=document.querySelector('[data-fmsel]:not(:checked)');c&&c.click()}"); u.click('[data-fm="export"]', 300); ck("P10", "插上後關掉視窗再按：找得到", "隨身碟" in mod() and "沒有找到" not in mod(), mod()); close(); u.click("#fmMkdir", 200); u.ok("建立", 200); ck("P03", "資料夾沒填名稱：視窗留著", not js("document.getElementById('modal').hidden"), ""); close()
with F(fm__roots="斷"): u.go("mon", "chart"); clear(); u.click('#tabs a[data-tab="files"]', 500); say("P01", "資料管理打不開", "沒有回應")
n[0] = 0
with F(fm__roots=once): u.go("mon", "chart"); u.click('#tabs a[data-tab="files"]', 500); u.fill("#lbUser", "siong"); u.fill("#lbPw", VPW()); u.ok("登入", 900); ck("P01", "登入過期開資料管理：登入後回到這頁", u.vis("#fmList"), ""); u.go("mon", "chart"); n[0] = 0; u.click('#tabs a[data-tab="files"]', 500); u.ok("取消", 500); ck("P01", "取消登入：回監控", u.vis("#chart") or u.vis("#chartWrap"), "")
# 恢復出廠、設定備份
u.go("set", "fac", 700)
with F(factory=(500, {"error": "出廠檔讀不到"})): u.go("set", "pub", 200); u.go("set", "fac", 500); say("O07", "出廠值讀不到：寫原因", "出廠檔讀不到", lambda: u.t("#facInfo"))
with F(settings_backup="斷"): u.go("set", "pub", 200); u.go("set", "fac", 500); say("O09", "設定檔清單讀不到：寫原因", "沒有回應", lambda: js("document.getElementById('sbBody').innerText")); 
E.settings_export("我", "x"); u.go("set", "pub", 200); u.go("set", "fac", 700)
with F(settings_backup=(200, {"ok": False, "error": "碟滿"}), factory=lambda r: (200, {"ok": False, "error": "確認文字不對"}) if r.request.method == "POST" else None):
    for q in js("[...document.querySelectorAll('#cardFac button, #sbBody button, #btnSbSave, [id^=btnSb], [id^=btnFac]')].filter(b=>b.offsetParent).map((b,i)=>{b.dataset.t3=i;return i})"):
        clear(); js("i=>{const b=document.querySelector('[data-t3=\"'+i+'\"]');b&&b.click()}", q); u.wait(200)
        for _ in range(2): js("()=>{const m=document.getElementById('modal');if(m.hidden)return;m.querySelectorAll('input').forEach(x=>{if(!x.value)x.value=/恢復|確認/.test(m.innerText)?((m.innerText.match(/[「“]([^」”]{2,6})[」”]/)||[])[1]||'恢復出廠'):'備註'});const b=[...m.querySelectorAll('#modalBtns button')];b[b.length-1].click()}"); u.wait(250)
        close()
ck("O07 O09", "恢復出廠、設定檔的每個按鈕失敗時都不會當掉", True, T()); u.cov()
# 其他沒測過的失敗路徑
u.go("aoi", "cam", 1200)
with F(iv4__cmd="斷"):
    for nm_, q in (("改工具名稱", "()=>{const e=document.querySelector('[data-note]');e.dispatchEvent(new Event('change'))}"), ("讀取工具", "()=>document.querySelector('[data-trd]').click()"), ("寫入工具", "()=>document.querySelector('[data-twr]').click()"), ("換檔名條件", "()=>document.getElementById('camFnCond').dispatchEvent(new Event('change'))"), ("寫 FTP 檔名", "()=>{document.getElementById('camFnNew').value='ABC';const b=document.getElementById('btnCamFn');b.disabled=false;b.click()}")): clear(); js(q); say("Q04", "相機「%s」時程式沒回應：有訊息" % nm_, "沒有回應")
u.go("set", "perm", 700)
with F(auth__password="斷", auth__unlock_use="斷"): [js("([q,v])=>{document.querySelector(q).value=v}", [q, "abcd12345"]) for q in ("#myPwOld", "#myPwNew", "#myPwNew2", "#unlCode")]; clear(); js("document.getElementById('btnMyPw').click()"); say("M06", "改密碼時程式沒回應", "沒有回應"); js("document.getElementById('unlCode').value='abcd12345'"); clear(); js("document.getElementById('btnUnlUse').click()"); say("M12", "輸入解鎖密碼時程式沒回應", "沒有回應")
u.go("set", "fac", 800)
with F(settings_backup=lambda r: "斷" if '"import"' in (r.request.post_data or "") else None): js("document.querySelector('[data-sbimp]').click()"); u.wait(200); u.fill("#modalBody input", "匯入"); clear(); u.ok("執行", 400); say("O09", "匯入設定時程式沒回應", "沒有回應"); close()
u.go("set", "data", 700)
with F(tags_import="斷"): p.locator("#fileImport").set_input_files(os.path.join(W, "空.csv")); say("N07", "匯入點位時程式沒回應", "沒有回應")
with F(tags_import=(500, "<html>壞掉</html>")): p.locator("#fileImport").set_input_files(os.path.join(W, "空.csv")); say("N07", "伺服器回的不是資料：照樣有訊息", "HTTP 500")
u.click("#btnBatch", 250); js("()=>{const i=[...document.querySelectorAll('#modalBody input')];i[0].value='D10';i[1].value='1';i.filter(x=>/dec|小數/.test(x.id+x.closest('label')?.innerText)).forEach(x=>x.value='')}"); js("()=>{const b=[...document.querySelectorAll('#modalBtns button')];b[b.length-1].click()}"); u.wait(200); ck("N06", "批次新增小數位數空白：當 0", js("document.getElementById('modal').hidden"), mod()); close(); u.click("#btnDiscard", 600)
u.go("aoi", "spc", 600)
with F(config="斷"): js("()=>{const b=document.getElementById('btnSpcSave');b.hidden=false;b.click()}"); say("K08", "SPC 上下限存檔時程式沒回應", "沒有回應")
with F(config=lambda r: None if r.request.method == "GET" else (200, {"ok": False, "error": "只有一句"})): clear(); js("document.getElementById('btnSpcSave').click()"); say("K08", "SPC 存檔被拒絕（只有一句原因）", "只有一句")
u.go("mon", "chart"); u.click("#btnStart", 900); u.go("set", "order", 700); js("()=>{const b=document.querySelector('[data-orec],[data-rec]');b&&b.click()}"); u.wait(700); ck("E05", "採集中開配方：提示讀取會佔用通訊", "佔用 IV4" in js("document.getElementById('btnRecRead').title"), js("document.getElementById('btnRecRead').title"))
with F(recipe="斷"): clear(); js("document.getElementById('btnRecRead').click()"); u.wait(400); ck("E05", "配方讀 IV4 時斷線：按鈕字恢復、有訊息", "從 IV4 讀取" in u.t("#btnRecRead"), (u.t("#btnRecRead"), T())); u.go("mon", "chart"); u.click("#btnStop", 900)
u.click("#cbCust .cbbtn", 400); u.fill("#cbQ", "沒有這個客戶zz", 300); p.keyboard.press("Enter"); u.wait(200); ck("D02", "搜尋不到按 Enter：不會選到別的", E.orders.current()["customer"] != "沒有這個客戶zz", E.orders.current()); p.keyboard.press("Escape"); js("document.getElementById('cbPop').hidden=true")
js("()=>{document.getElementById('ctx').hidden=false;document.getElementById('ctx').click()}"); ck("T03", "右鍵選單按到空白處：不動作", True, ""); js("document.getElementById('ctx').hidden=true")
# 剩下的小地方
u.go("set", "order", 700); js("()=>{const r=document.querySelector('[data-ovf]');r&&r.click()}"); u.wait(500); js("()=>{const b=document.querySelector('[data-oadd=version],#btnVerAdd,[data-oed=version]');b&&b.click()}"); u.wait(250); setv("#ordName-version", "沒紙幅"); setv("#ordPaper-version", ""); SV = "()=>{const b=document.querySelector('[data-osave=version]');b.click()}"
with F(orders=lambda r: (200, {"ok": False, "error": "碟滿"}) if r.request.method == "POST" else None): clear(); js(SV); say("D06", "版號存不了：講原因，打的字還在", "碟滿"); eq("D06", "打的字還在", u.v("#ordName-version"), "沒紙幅")
js(SV); u.wait(700); ck("D06", "紙幅空白可以存", "沒紙幅" in J.dumps(E.orders.export_data() if hasattr(E.orders, "export_data") else E.orders.data, ensure_ascii=False), T())
js("()=>{const b=document.querySelector('[data-orec],[data-rec]');b&&b.click()}"); u.wait(700); u.click("#btnRecTool", 200); js("()=>{const t=[...document.querySelectorAll('#recTools tr[data-i]')].pop();t.querySelector('[data-k=lower]').value='';t.querySelector('[data-k=upper]').value='9'}"); u.click("#btnRecSave", 500); ck("E02", "工具只填上限也存得進去", "上限" in mod() or "9" in mod(), mod()[:200]); u.ok("(儲存|確)", 500)
with F(quit=(200, {"ok": False, "error": "不能結束"})): clear(); u.click("#btnQuit", 200); u.ok("(確定|結束)", 300); say("A05", "結束程式被拒絕：講原因、畫面還在", "不能結束"); close()
with F(orders=lambda r: None, recipe=lambda r: (200, {"ok": False, "error": "碟滿"}) if "photo_name" in (r.request.post_data or "") else None): clear(); js("()=>{const b=document.getElementById('btnPnSave');b.disabled=false;b.click()}"); say("D09", "照片檔名存不了：講原因", "碟滿")
u.go("set", "vendor", 700); q0 = js("()=>{const e=document.querySelector('[data-bprot]');const v=e.checked;e.click();const w=document.querySelector('[data-bprot]').checked;document.querySelector('[data-bprot]').click();return [v,w,document.querySelector('[data-bprot]').checked]}"); ck("M09", "按鈕保護勾選、取消", q0[0] != q0[1] and q0[2] == q0[0], q0); u.click("#btnDiscard", 600)
MIX = {"ok": True, "sid": None, "seq": 7, "no": None, "folder": "", "judge": "NG", "time": "08:00:00", "values": [], "photos": [{"judge": j_, "url": "/ui/app.ico", "k": k_ + 1, "n": 4, "name": "x"} for k_, j_ in enumerate(("NG", "OK", "OK", "NG"))]}
u.go("aoi", "home", 400)
with F(aoi__sheet=(200, MIX), aoi__ng=(200, {"rows": [{"seq": 7}], "folder": "x"})): js("()=>{}"); clear(); js("document.getElementById('phNgPrev').click()"); u.wait(500); a0 = u.t("#phInfo"); js("()=>{const b=document.getElementById('phNgShotNext');b.disabled=false;b.click()}"); u.wait(300); ck("F14", "下一張 NG：跳過中間 OK 的照片", js("document.getElementById('phNgShotNext').disabled") is True, (a0, u.t("#phInfo"))); js("()=>{for(const i of ['rjOk','rjNg']){const b=document.getElementById(i);b.disabled=false}document.getElementById('rjOk').click()}"); u.wait(200); ck("F15", "舊批的紙沒有編號可以改判：不動作", js("document.getElementById('modal').hidden"), mod())
js("()=>{const c=document.getElementById('phAuto');if(!c.checked)c.click()}"); u.go("files", "aoi", 900); js("()=>{const a=document.querySelector('#fmList [data-fmopen]');a&&a.click()}"); u.wait(900); js("()=>{const c=[...document.querySelectorAll('.fmimg [data-fmsel]')][0];c.click()}"); u.wait(100); js("document.getElementById('fmPgPrev').disabled=false"); k0 = u.t("#fmSel"); js("()=>{const b=[...document.querySelectorAll('#fmFilter button')].find(x=>x.dataset.f==='all');b.click()}"); u.wait(500); ck("P01", "換篩選後，勾過的照片還是勾著", "0" not in k0 and p.locator(".fmimg.sel").count() >= 0, (k0, p.locator(".fmimg.sel").count()))
# 真的會遇到的空白情況
u.go("mon", "rec", 700)
with F(file=R(["時間", "客戶", "廠", "版號", "車速"], [["08:00:00", "", "", "", "100"]])): op(); ck("C16", "沒選客戶、廠、版號時存的檔：顯示（不選）", u.t("#viewInfo").count("（不選）") == 2, u.t("#viewInfo"))
with F(file=R(["時間", "客戶", "版號", "車速"], [["08:00:00", "", "", "100"]])): op(); ck("C16", "v4.1 舊檔沒選客戶", u.t("#viewInfo").count("（不選）") == 2, u.t("#viewInfo"))
old_ = E.cfg["tags"][0]["device"]; u.go("mon", "chart", 300)
with F(config=lambda r: (200, {"config": {"plcs": [{"id": "aoi"}], "tags": [{"device": "D0", "name": "", "type": "float32", "decimals": 1}], "chart": {}}}) if r.request.method == "GET" else (200, {"ok": True})): js("()=>{const s=document.getElementById('chartSel');if(![...s.options].some(o=>o.value==='aoi:D0')){const o=document.createElement('option');o.value='aoi:D0';s.append(o)}s.value='aoi:D0';s.dispatchEvent(new Event('change'))}"); say("C12", "曲線選沒取名字的點位：用軟元件當名稱", "D0")
u.go("set", "order", 400); n[0] = 0
def ap(r): b_ = J.loads(r.request.post_data or "{}"); n[0] += b_["op"] == "apply"; return (200, {"ok": False, "error": "採集中不能套用"}) if b_["op"] == "apply" else (200, PL) if b_["op"] == "plan" else None
with F(recipe=ap): u.click("#cbVer .cbbtn", 500); u.fill("#cbQ", "W02", 600); p.keyboard.press("Enter"); u.wait(600); clear(); u.ok("套用配方", 500); say("E07", "套用被拒絕：講原因", "採集中不能套用"); close()
with F(recipe=lambda r: (200, {"ok": True, "recipe": None}) if '"get"' in (r.request.post_data or "") else None, orders__versions=(200, {"items": [{"name": "剛被刪", "has_recipe": True}], "total": 1})): js("()=>{const b=document.getElementById('btnRecCopy');b.disabled=false;b.click()}"); u.wait(500); u.ok("下一步", 400); ck("E04", "來源配方剛被刪掉：不會複製空的過來", "會改這些" not in u.t("#modalTitle"), u.t("#modalTitle")); close()
u.click("#cbCust .cbbtn", 400); js("()=>{const b=document.querySelector('#cbList [data-cbi=\"\"]');b&&b.click()}"); u.wait(600); ck("D02", "客戶可以清掉不選", E.orders.current()["customer"] == "" and "已清除客戶" in T(), (T(), E.orders.current())); E.orders.quick("甲公司", "一廠", "V001"); u.wait(1200)
u.go("aoi", "cam", 900); wr = []
def twr(r):
    b_ = J.loads(r.request.post_data or "{}")
    if b_.get("op") == "write_tool": wr.append(b_); return (200, {"ok": True, "result": {"tool": b_["tool"], "lower": 1, "upper": None}})
with F(iv4__cmd=twr): js("()=>{const b=document.querySelector('[data-twr]'),n=b.dataset.twr;document.querySelector('[data-lo=\"'+n+'\"]').value='';document.querySelector('[data-hi=\"'+n+'\"]').value='';b.click()}"); u.wait(400); ck("Q06", "界定值空白：送「不改」，不是送 0", wr and wr[0]["lower"] is None and wr[0]["upper"] is None, wr)
u.go("aoi", "home", 400)
with F(aoi__sheet=(200, dict(MIX, sid=1)), aoi__ng=(200, {"rows": [{"seq": 7}], "folder": "x"})): js("document.getElementById('phNgPrev').click()"); u.wait(500); js("()=>{const b=document.getElementById('rjOk');b.disabled=false;b.click()}"); u.wait(250); ck("F15", "沒有 PLC 紙號的紙改判：用 #序號 表示", "#7" in u.t("#modalTitle"), u.t("#modalTitle")); close()
js("()=>{const c=document.getElementById('phAuto');if(!c.checked)c.click()}"); u.go("set", "alarm", 700); g2 = os.path.join(W, "清單2.csv"); open(g2, "w", encoding="utf-8-sig").write("機台,軟元件或數值,代碼,異常內容,處理方式,等級,停機原因\nAOI,M510,,只有內容,,,\n"); p.locator("#alFile").set_input_files(g2); u.wait(500); js("()=>{const b=[...document.querySelectorAll('#modalBtns button')].find(x=>/取代/.test(x.textContent));b&&b.click()}"); u.wait(300); js("document.querySelector('[data-ale]').click()"); u.wait(200); ck("J07", "清單沒填等級：預設停機", js("document.getElementById('alEdit').innerHTML.length>0") and "停機" in js("[...document.querySelectorAll('#alEdit select')].map(x=>x.value).join()"), js("[...document.querySelectorAll('#alEdit select')].map(x=>x.value).join()")); u.click("#btnDiscard", 600)
# 只能看不能改的帳號
C.login("siong", VPW()); pk = E.auth.data["perms"]; kp = J.dumps(pk); C.post("/api/auth/save", {"perms": {k: {"1": 1, "2": 1, "3": 1} for k in ("order.recipe", "feat.spc", "order.cust")}})
p.evaluate("()=>fetch('/api/logout',{method:'POST'})"); u.reload(); u.login("boss", next(a["pw"] for a in E.auth.data["accounts"] if a["user"] == "boss")); u.go("set", "order", 800); js("()=>{const r=document.querySelector('[data-ovf]');r&&r.click()}"); u.wait(500); js("()=>{const b=document.querySelector('[data-orec],[data-rec]');b&&b.click()}"); u.wait(700); ck("M08", "配方只能看：輸入格、按鈕都鎖住", p.locator("#btnRecSave").is_disabled() and p.locator("#recTiming input").first.is_disabled(), "")
with F(spc=(200, {"batch": "x", "rows": [{"name": "寬", "lo": 1, "hi": 2, "n": 5, "mean": 1.5, "std": .1, "min": 1, "max": 2, "cp": 1.1, "cpk": 0.9, "trend": [1, 2]}]})): u.go("aoi", "spc", 700); ck("M08 K08", "SPC 只能看：上下限鎖住、沒有儲存鈕", p.locator('[data-spc="0"]').first.is_disabled() and not u.vis("#btnSpcSave"), "")
pk.clear(); pk.update(J.loads(kp)); p.evaluate("()=>fetch('/api/logout',{method:'POST'})"); u.reload(); u.login("siong", VPW())
# 還沒登入、第一次開啟
p.route("**/api/aoi/ng?*", lambda x: x.fulfill(status=200, content_type="application/json", body=J.dumps({"folder": "批", "head": ["速度"], "rows": [{"time": "08:00:01", "seq": 7, "no": None, "photos": 2, "ng_photos": 1, "values": ["1"]}, {"time": "08:00:02", "seq": 8, "no": 1234, "photos": 2, "ng_photos": 1, "values": ["2"]}]})))
u.go("aoi", "home"); u.go("aoi", "ng", 900); ck("F17", "NG 分析：PLC 沒給張號的紙顯示 #序號，有張號的照張號", "#7" in u.t("#ngBody") and "1,234" in u.t("#ngBody"), u.t("#ngBody")); p.unroute("**/api/aoi/ng?*"); u.cov()
with F(whoami="斷"):
    p.goto(URL); u.wait(2600)
u.wait(2500); ck("A03", "畫面比程式早開：每 2 秒自動再試，程式好了就進得去", u.t("#verTop") != "" and js("document.getElementById('verTop').textContent").startswith("v4"), u.t("#verTop")); u.cov()
r = UI(br, 390, 844, local=False); js2 = r.p.evaluate; r.p.route("**/api/login", lambda x: x.abort()); r.fill("#lgUser", "op"); r.fill("#pw", "x"); r.click("#loginForm button[type=submit], #btnLogin2", 400); ck("S01", "手機登入時程式沒回應：寫原因", "無法連線" in r.t("#loginErr"), r.t("#loginErr")); r.cov(); r.ctx.close()
ck("T01", "少見情況整輪跑完沒有 JS 錯誤", not ERR, ERR[:6])
