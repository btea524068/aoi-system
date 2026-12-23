# v4.3 網頁／API 整合測試：用模擬器（AOI SLMP、糊箱機 SLMP、IV4）＋真的伺服器跑一遍
import os, sys, json, time, tempfile, subprocess, urllib.request, http.cookiejar, threading
D = os.environ.get("DAQ4", "/home/claude/daq4")
sys.path.insert(0, D)
import core, sim_plc, sim_iv4
ok = 0
def check(c, m):
    global ok
    if not c: print("FAIL", m); raise SystemExit(1)
    ok += 1; print("  OK", m)
PLC, FTP, IV = 15460, 12460, 18660
sim_plc.start("127.0.0.1", PLC, PLC + 1, PLC + 2); sim_iv4.start(IV, "127.0.0.1")
work = tempfile.mkdtemp(); cfg = core.default_config(); cfg["run_mode"] = "link"
cfg["plc"].update(poll_ms=200)
cfg["plcs"][0].update(ip="127.0.0.1", port=PLC); cfg["plcs"][1].update(ip="127.0.0.1", port=PLC + 1)
cfg["file"] = {"prefix": "測試", "folder": os.path.join(work, "rec")}
cfg["ftp"].update(port=FTP); cfg["iv4"].update(ip="127.0.0.1", port=IV)
cfg["aoi"]["folder"] = os.path.join(work, "img"); cfg["web"]["port"] = 8290
cfg["tags"] = [{"device": "D100", "name": "線速度", "type": "float32", "decimals": 1}, {"device": "glue:D402", "name": "捆內張數", "type": "uint16", "decimals": 0}]
cp = os.path.join(work, "config.json"); json.dump(cfg, open(cp, "w", encoding="utf-8"), ensure_ascii=False)
env = dict(os.environ, DAQ4=D)
srv = subprocess.Popen([sys.executable, "-c", "import sys,os,json,time;sys.path.insert(0,os.environ['DAQ4']);import core,server;E=core.Engine(sys.argv[1]);h,p,a=server.start_server(E,os.path.join(os.environ['DAQ4'],'ui'));print(json.dumps({'port':p,'token':a.local_token}),flush=True)\nwhile True: time.sleep(1)", cp],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
info = json.loads(srv.stdout.readline()); B = "http://127.0.0.1:%d" % info["port"]
jar = http.cookiejar.CookieJar()
jar.set_cookie(http.cookiejar.Cookie(0, "daq_local", info["token"], None, False, "127.0.0.1", True, False, "/", True, False, None, False, None, None, {}))
def req(path, data=None, raw=None, headers=None):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    h = {"Content-Type": "application/json"}; h.update(headers or {})
    body = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
    r = urllib.request.Request(B + path, data=body, headers=h)
    try:
        resp = op.open(r, timeout=15); return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")
def wait(fn, sec=8):
    t = time.time()
    while time.time() - t < sec:
        try:
            if fn(): return True
        except Exception:
            pass
        time.sleep(0.3)
    return False
try:
    st = req("/api/state")[1]
    check(wait(lambda: req("/api/state")[1]["state"] == "已連線"), "開程式自動連線（不用按連線）")
    st = req("/api/state")[1]
    check(all(p["state"] in ("已連線", "不使用") for p in st["plcs"]["list"]), "每台 PLC 狀態：AOI、糊箱機已連線，印刷機不使用")
    check(st["aoi_plc"] == "aoi", "AOI 按鈕屬於 AOI 那台")
    check(req("/api/login", {"user": "siong", "password": "siongtech106"})[0] == 200, "廠商登入")
    # 設定存回去（畫面送的格式）
    c = req("/api/config")[1]["config"]
    c["lsgain"]["max"] = 1.5; c["aoi"]["lamp_names"] = {"lamp_run": "檢測中"}
    c["timing"].update(auto=False, recipe=True); c["timing"]["items"]["pitch"]["value"] = 76.5
    r = req("/api/config", {"config": c})[1]
    check(r.get("ok"), "設定（係數上限、燈名、拍照時機）存得進去 %s" % r)
    c2 = json.loads(json.dumps(c)); c2["tags"][0]["device"] = "aoi:D150X"
    r = req("/api/config", {"config": c2})[1]
    check(not r.get("ok") and r.get("errors"), "軟元件格式錯 → 伺服器擋下來")
    c3 = json.loads(json.dumps(c)); c3["plc"]["poll_ms"] = 50
    req("/api/config", {"config": c3}); check(req("/api/config")[1]["config"]["plc"]["poll_ms"] == 200, "取樣週期太小 → 拉回 200 ms，不會整份設定失效")
    req("/api/config", {"config": c})
    # 客戶 → 廠 → 版號
    P = lambda d: req("/api/orders", d)[1]
    check(P({"op": "quick", "customer": "大成紙器", "factory": "桃園廠", "version": "A-1", "paper": 830})["ok"], "新增客戶＋廠＋版號（含紙幅）")
    for i in range(40): P({"op": "quick", "customer": "大成紙器", "factory": "桃園廠", "version": "V%02d" % i})
    o = P({"op": "quick", "customer": "大成紙器", "factory": "台中廠", "version": "B-1"})
    cust = [x for x in o["orders"]["customers"] if x["name"] == "大成紙器"][0]
    fid = [f["id"] for f in cust["factories"] if f["name"] == "桃園廠"][0]
    v = req("/api/orders/versions?fid=%s&limit=30" % fid)[1]
    check(v["total"] == 41 and len(v["items"]) == 30 and v["items"][0]["name"] == "V39", "版號分頁：先 30 個，新的在前")
    check(req("/api/orders/versions?fid=%s&q=a-1" % fid)[1]["items"][0]["paper"] == 830, "版號搜尋（不分大小寫），紙幅有存")
    P({"op": "select_customer", "cid": cust["id"]}); P({"op": "select_factory", "fid": fid}); P({"op": "select_customer", "cid": ""})
    o = P({"op": "select_customer", "cid": cust["id"]})
    check(o["orders"]["current"]["fid"] == fid, "換回客戶時自動選這個客戶最近用的廠")
    check(P({"op": "select_version", "name": "A-1"})["orders"]["current"]["paper"] == 830, "選版號 → 目前紙幅 830")
    check(wait(lambda: req("/api/state")[1]["extras"]["road"]["paper"] == 830), "路上幾張紙用版號的紙幅")
    # 配方含拍照時機
    rc = {"program": None, "tools": [], "ocr": {}, "speed_set": None, "reject": None, "timing": {"pitch": 80.0}}
    r = req("/api/recipe", {"op": "save", "fid": fid, "version": "A-1", "recipe": rc})[1]
    check(r["ok"] and r["recipe"]["timing"] == {"pitch": 80.0}, "配方存拍照時機")
    r = req("/api/recipe", {"op": "plan", "fid": fid, "version": "A-1"})[1]
    check(any("拍攝間距" in x["item"] for x in r["rows"]), "套用前列出拍照時機的差異")
    r = req("/api/recipe", {"op": "apply", "fid": fid, "version": "A-1"})[1]
    check(r["ok"] and any("拍攝間距" in x["item"] and x["ok"] for x in r["results"]), "套用配方 → 拍照時機寫進 PLC")
    check(req("/api/config")[1]["config"]["timing"]["items"]["pitch"]["value"] == 80.0, "設定頁的拍攝間距跟著配方改")
    # 拍照時機寫入／讀回
    r = req("/api/timing/write", {})[1]
    check(r["ok"] and all(x["ok"] for x in r["results"]), "拍照時機寫入 PLC（全部成功）")
    check(wait(lambda: abs((req("/api/timing")[1]["values"]["pitch"] or 0) - 80.0) < 0.01), "從 PLC 讀回拍攝間距 80.0")
    # 班別
    sh = req("/api/state")[1]["extras"]["shift"]
    other = [x["name"] for x in sh["list"] if x["name"] != sh["expected"]][0]
    r = req("/api/shift", {"name": other})[1]
    check(r.get("mismatch") == sh["expected"], "選了跟時間不符的班 → 提示應該是哪班")
    check(req("/api/shift", {"name": other, "force": True})[1]["ok"], "仍用這一班")
    check(req("/api/state")[1]["extras"]["shift"]["due"], "時間不對 → 頂部閃黃色（due）")
    check(req("/api/shift", {"name": sh["expected"]})[1]["ok"], "換回照時間的班")
    # 機台異常頁
    m = req("/api/malarm")[1]
    check("resets" in m and "stops" in m and m["poll_ms"] == 200, "機台異常頁資料（復歸點、本班停機、讀取週期）")
    r = req("/api/machine_reset", {})[1]
    check(r.get("results") and r["results"][0]["ok"], "異常復歸寫到 AOI 成功")
    # 照片牆
    w = req("/api/aoi/wall?scope=day&pos=&page=1&limit=8")[1]
    check("total" in w and "pages" in w, "照片牆（當日、分頁）")
    # 備份
    check(req("/api/backup/now", {})[1]["ok"], "立即備份")
    bl = req("/api/backups")[1]["list"]
    check(bl, "備份清單")
    check(not req("/api/backup/restore", {"name": bl[0]["name"], "parts": ["settings"], "confirm": "錯"})[1]["ok"], "還原沒打「還原」不會執行")
    # 品質報告（雲端沒有 Edge：HTML 產生、PDF 寫失敗事件）
    r = req("/api/report/make", {})
    check(r[0] in (200, 400) and ("ok" in r[1]), "產生品質報告（沒有資料夾時回錯誤訊息）")
    # PLC 測試連線
    r = req("/api/plc/test", {"plc": dict(cfg["plcs"][0])})[1]
    check(r["ok"], "測試連線 AOI")
    r = req("/api/plc/test", {"plc": dict(cfg["plcs"][0], port=1)})[1]
    check(not r["ok"] and r["msg"], "測試連線失敗有說明")
    # 離線後重開保持離線
    req("/api/disconnect", {})
    check(json.load(open(cp, encoding="utf-8"))["ui"]["plc_on"] is False, "按「離線」會記住（下次開程式不自動連）")
    req("/api/connect", {})
    print("全部通過：%d 項" % ok)
finally:
    srv.kill()
    os._exit(0)
