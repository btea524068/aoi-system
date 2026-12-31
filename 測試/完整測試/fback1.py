# -*- coding: utf-8 -*-
import csv, struct, subprocess, datetime, shutil, glob, io, socketserver
from fenv import *
import plcnet, orders
def rd(p): return list(csv.reader(open(p, encoding="utf-8-sig", newline="")))
FULL = dict(id="t", name="測試", com="COM3", baud=19200, dfmt="8-E-1", station=1)

def a_start():
    w = tempfile.mkdtemp(); os.environ["AOI_NO_AUTOCONNECT"] = "1"
    p = os.path.join(w, "config.json"); c0 = core.default_config
    e = core.Engine(p); e.orders.quick("甲", "", "V1"); names = sorted(os.listdir(w))
    ck("A01", "全新資料夾開啟後有 config.json、auth.json、orders.json", {"config.json", "auth.json", "orders.json"} <= set(names), names)
    eq("A01", "全新安裝是單機模式", e.cfg["run_mode"], "solo"); e.shutdown()
    open(p, "w").write("{壞掉"); e = core.Engine(p); ck("A06", "設定檔壞掉：改用預設值、程式照開、有寫事件", has(e, "讀取設定檔失敗") and e.cfg["plc"]["poll_ms"] == 1000, evs(e)[:3]); e.shutdown()
    c = core.default_config(); c["plcs"][0]["ip"] = "999.1"; c["aoi"]["name"] = "客戶的"; json.dump(c, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    e = core.Engine(p); bad = glob.glob(w + "/config_有錯誤_*.json"); ck("A07", "有錯的設定檔另存一份，內容是原本的", bad and json.load(open(bad[0], encoding="utf-8"))["aoi"]["name"] == "客戶的", bad); ck("A07", "事件講出哪裡錯", has(e, "IP 格式錯誤"), evs(e)[:2]); e.shutdown()
    json.dump(core.default_config(), open(p, "w")); open(w + "/last_version.txt", "w").write("4.4.7"); e = core.Engine(p)
    d = glob.glob(w + "/設定備份/換版前_v4.4.7_*"); ck("A08", "換版前備份，裡面有設定、帳號、訂單", d and {"config.json", "auth.json", "orders.json"} <= set(os.listdir(d[0])), d and os.listdir(d[0])); ck("A08", "事件有寫", has(e, "程式版本 v4.4.7 → v" + core.APP_VERSION), evs(e)[:1])
    nm = os.path.basename(d[0]); ck("A08 O03", "還原清單看得到換版前備份", nm in [x["name"] for x in e.backup_list()], nm)
    e.cfg["aoi"]["name"] = "後來改的"; e._write_config(e.cfg); e.backup_restore(nm, ["settings"]); eq("A08 O03", "可以從換版前備份還原", e.cfg["aoi"]["name"], "一號機"); e.shutdown()
    e = core.Engine(p); eq("A08", "同一版再開不會重複備份", len(glob.glob(w + "/設定備份/換版前_*")), 1); e.shutdown()
    # 舊版設定升級
    def up(raw):
        w = tempfile.mkdtemp(); q = w + "/config.json"; json.dump(raw, open(q, "w", encoding="utf-8"), ensure_ascii=False); return core.Engine(q)
    e = up({"plc": {"ip": "192.168.9.9", "port": 502, "poll_ms": 50, "word_order": "low_first"}, "signals": {"trigger": "M100"}, "aoi": {"name": "舊機台", "sheet_count": "D1108"}, "tags": [{"device": "D500", "name": "舊點", "type": "int16", "decimals": 1, "scale": 0.1}], "reject_dev": {"out_alarm": "Y5"}})
    eq("A09", "v4.2：PLC IP 帶到清單第一台", e.cfg["plcs"][0]["ip"], "192.168.9.9"); eq("A09", "v4.2：點位、機台名稱保留", (e.cfg["tags"][0]["device"], e.cfg["aoi"]["name"], e.cfg["reject_dev"]["out_alarm"]), ("D500", "舊機台", "Y5")); eq("A09", "v4.2：太快的取樣週期改 1000", e.cfg["plc"]["poll_ms"], 1000); ck("A09", "升級有寫事件", has(e, "設定檔升級"), evs(e)[:2]); eq("A09", "升級後版本號", json.load(open(e.cfg_path, encoding="utf-8"))["cfg_ver"], core.CFG_VER); e.shutdown()
    r = core.default_config(); r["cfg_ver"] = 6; r.pop("run_mode"); r["timing"].pop("auto"); r["timing"]["log_dev"] = ""; r["timing"]["items"]["cam_dist"].update(dev="aoi:D900", value=321.0); r["aoi"]["miss_dev"] = "aoi:D1"
    e = up(r); eq("A09", "v4.4.2：自己改過的位址、數值不動；補上每張紙紀錄；有用別台 PLC＝連線模式", (e.cfg["timing"]["items"]["cam_dist"]["dev"], e.cfg["timing"]["items"]["cam_dist"]["value"], e.cfg["timing"]["log_dev"], e.cfg["run_mode"], "miss_dev" in e.cfg["aoi"]), ("aoi:D900", 321.0, "aoi:D1100", "link", False)); e.shutdown()
    r = core.default_config(); r["cfg_ver"] = 7; r.pop("run_mode"); r["plcs"][1]["enabled"] = False; e = up(r); eq("A09", "v4.4.3：只有 AOI 在用＝單機模式", e.cfg["run_mode"], "solo"); e.shutdown()
    r = core.default_config()
    for k, d in core.OLD_TIMING_DEV.items(): r["timing"]["items"][k] = {"dev": "aoi:" + d, "type": "int16", "dec": 1, "value": 12.0}
    e = up(r); eq("A09", "舊的 D3000 拍照時機換成 D400 浮點數，數值保留", (e.cfg["timing"]["items"]["cam_dist"]["dev"], e.cfg["timing"]["items"]["cam_dist"]["type"], e.cfg["timing"]["items"]["cam_dist"]["value"]), ("aoi:D400", "float32", 12.0)); e.shutdown()
    del os.environ["AOI_NO_AUTOCONNECT"]
    e = engine(); w = e.w; e.set_connected(False); e.shutdown(); e = core.Engine(w + "/config.json"); time.sleep(.6); eq("A10", "上次是離線，開程式維持離線", (e.want_connected, e.state), (False, "離線")); e.set_connected(True); wait(lambda: e.state == "已連線"); e.shutdown()
    e = core.Engine(w + "/config.json"); ck("A10", "上次是連線，開程式自動連上", wait(lambda: e.state == "已連線"), e.state)
    n = e.poll_count; o = e.aoi.on_mapped; e._flap_tick = lambda *a: 1 / 0; time.sleep(1); ck("A11", "處理出錯：讀取週期照跑、事件只記一次", e.poll_count > n + 2 and sum("資料處理出錯" in m for m in evs(e)) == 1, (e.poll_count - n, [m for m in evs(e) if "出錯" in m])); e.shutdown()
    s = __import__("socket").socket(); s.bind(("0.0.0.0", 0)); s.listen(1); pt = s.getsockname()[1]
    e = engine(conn=False, f=lambda c: c["web"].update(port=pt)); c = web(e); ck("A12", "Port %d 被佔用，改用 %d，畫面開得起來" % (pt, e.port), e.port != pt and c.raw("GET", "/")[0] == 200, e.port); e2 = engine(conn=False, f=lambda c: c["web"].update(port=e.port)); c2 = web(e2); ck("A12", "程式重複打開兩次：第二支自動換埠，兩支各自開得起來", e2.port != e.port and c.get("/api/state?since=0")["role"] == c2.get("/api/state?since=0")["role"] == "admin", (e.port, e2.port)); stop(e2); stop(e); s.close()

def a_paths():
    old = os.environ.pop("AOI_DATA", None); w = tempfile.mkdtemp(); od = core.exe_dir
    try:
        core.exe_dir = lambda: w; eq("A13", "一般：放 EXE 資料夾", core.app_dir(), w)
        q = os.path.join(w, "程式"); os.makedirs(q); core.exe_dir = lambda: q; eq("A13", "EXE 在「程式」裡：放旁邊的「資料」", core.app_dir(), os.path.join(w, "資料"))
        open(os.path.join(q, "config.json"), "w").write("{}"); eq("A13", "EXE 旁邊已有 config.json：照舊", core.app_dir(), q)
        os.environ["AOI_DATA"] = os.path.join(w, "指定"); eq("A13", "AOI_DATA 指定的優先", core.app_dir(), os.path.join(w, "指定"))
    finally:
        core.exe_dir = od; os.environ.pop("AOI_DATA", None)
        if old: os.environ["AOI_DATA"] = old
    out = subprocess.run([sys.executable, os.path.join(SRC, "build.py"), "--dry-run"], capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8")).stdout
    ck("A14", "打包檔名帶版號", "AOI生產優化系統_v%s.exe" % core.APP_VERSION in out, out[-300:])

def a_main():
    """真的跑 main.py：假的 WebView2 視窗、沒有 WebView2 兩種"""
    code = r'''
import sys,os,json,threading,time
sys.path.insert(0,%r); sys.path.insert(0,os.environ["FAKEWV"]) if os.environ.get("FAKEWV") else None
if not os.environ.get("FAKEWV"):
    sys.modules["webview"]=None
import main,core,webbrowser
if not os.environ.get("FAKEWV"):
    def op(url):
        import urllib.request,http.cookiejar
        o=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); o.open(url).read()
        r=lambda p,b: json.loads(o.open(urllib.request.Request(url.split("/?")[0]+p,data=json.dumps(b).encode())).read())
        who=json.loads(o.open(url.split("/?")[0]+"/api/whoami").read()); r("/api/login",{"user":"siong","password":"siongtech106"})
        open(os.environ["WV_OUT"],"w").write(json.dumps({"role":who["role"],"quit":r("/api/quit",{})}))
    webbrowser.open=lambda u: threading.Timer(1,op,(u,)).start()
    main.message_box=lambda t,**k: open(os.environ["WV_OUT"]+".msg","w",encoding="utf-8").write(t)
rc=main.main(); print("RC",rc); os._exit(rc or 0)
''' % D
    for fake in (True, False):
        w = tempfile.mkdtemp(); out = os.path.join(w, "out.json"); save = os.path.join(w, "另存"); c = base_cfg(w); c["ui"].update(plc_on=False, iv4_on=False); json.dump(c, open(w + "/config.json", "w"))
        env = dict(os.environ, AOI_DATA=w, WV_OUT=out, WV_SAVE=save, WV_DIR=w, PYTHONIOENCODING="utf-8", FAKEWV=os.path.join(HERE, "..", "fakewv") if fake else "")
        r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        j = json.load(open(out)) if os.path.exists(out) else {}
        if fake:
            ck("A02", "視窗用本機身分開啟、最大化，關閉視窗後程式正常結束", j.get("role") == "admin" and j.get("maximized") and "RC 0" in r.stdout, (j, r.stdout[-200:], r.stderr[-300:]))
            ck("A04", "匯出點位、選資料夾", j.get("folder") == w and os.path.exists(save + ".csv") and "D1" in open(save + ".csv", encoding="utf-8-sig").read(), j)
            lg = open(w + "/logger.log", encoding="utf-8").read(); ck("A15", "logger.log 有寫啟動和版本", "v%s 啟動" % core.APP_VERSION in lg, lg[:200])
        else:
            ck("A03", "沒有 WebView2：改開瀏覽器、有提示，用本機身分", j.get("role") == "admin" and "改用瀏覽器" in open(out + ".msg", encoding="utf-8").read(), j); ck("A05 A03", "按「結束程式」後程式真的結束", j.get("quit", {}).get("ok") and "RC 0" in r.stdout, r.stdout[-100:] + r.stderr[-300:])

def a_api():
    import main
    e = engine(conn=False); e.output_dir(); os.makedirs(e.output_dir()); open(e.output_dir() + "/a.csv", "wb").write(b"1,2\r\n"); api = main.Api(e); box = {"r": None}
    class W:
        def create_file_dialog(self, k, **kw): return (box["r"],) if box["r"] else None
    api._window = W(); sys.path.insert(0, os.path.join(HERE, "..", "fakewv"))
    eq("A04", "按取消：什麼都不存", (api.save_file("a.csv"), api.save_text("x", "y"), api.save_ng_csv(""), api.export_tags("[]")), (None,) * 4)
    box["r"] = e.w + "/另存一"; api.save_file("a.csv"); eq("A04", "另存新檔：內容一樣、自動補 .csv", open(e.w + "/另存一.csv", "rb").read(), b"1,2\r\n")
    box["r"] = e.w + "/文字"; api.save_text("n", "時間,內容\r\n"); ck("A04", "另存文字（Excel 看得懂的編碼）", open(e.w + "/文字.csv", "rb").read().startswith(b"\xef\xbb\xbf"), "BOM")
    box["r"] = e.w + "/NG"; api.save_ng_csv(""); ck("A04", "匯出 NG 分析", "紙張序號" in open(e.w + "/NG.csv", encoding="utf-8-sig").read(), "有標題列")
    if os.name != "nt": eq("A04", "開啟資料夾", api.open_folder(), e.output_dir())
    e.shutdown()

def rt(i, c, mem, lab):
    mem.write("D", 100, [1234, 65535], record=False); c.write_words("D", 200, [7, 0x8001]); mem.write("M", 10, [1, 0, 1], record=False); c.write_bits("M", 20, [1, 1, 0, 1])
    got = (list(c.read("D", 100, 2)), list(mem.read("D", 200, 2)), list(c.read("M", 10, 3)), list(mem.read("M", 20, 4)))
    eq(i, lab + " 讀字、寫字、讀位元、寫位元", got, ([1234, 65535], [7, 0x8001], [1, 0, 1], [1, 1, 0, 1]))
def udp(mem, port):
    import socket as k; s = k.socket(k.AF_INET, k.SOCK_DGRAM); s.bind(("127.0.0.1", port))
    def run():
        while True: q, a = s.recvfrom(4096); s.sendto(sim_mc.handle_3e(mem, q), a)
    threading.Thread(target=run, daemon=True).start()
def b_proto():
    for i, proto in (("B01", "slmp"), ("B02", "slmpu"), ("B03", "mc1e")):
        for model in ("fx5", "iqr"):
            mem = sim_mc.Memory(model); pt = free(proto == "slmpu"); udp(mem, pt) if proto == "slmpu" else sim_mc.start_server(mem, proto, pt, "127.0.0.1")
            c, l = plcnet.make_client(dict(FULL, proto=proto, model=model, ip="127.0.0.1", port=pt), 1.5); l.open(); rt(i, c, mem, "%s %s" % (proto, model)); l.close()
    for i, proto, fr, sm in [("B04", "mc4c", f, s) for f in (5, 4, 1) for s in (True, False)] + [("B05", "mc1c", f, s) for f in (4, 1) for s in (True, False)]:
        mem = sim_mc.Memory("fx5"); plcnet.SERIAL_FACTORY = sim_mc.FakeSerial(mem, proto, fr, sm)
        c, l = plcnet.make_client(dict(FULL, proto=proto, model="fx5", frame=fr, sum=sm), .5); l.open(); rt(i, c, mem, "%s 格式%d 和校驗%s" % (proto, fr, "有" if sm else "無"))
        if fr == 5: c.write_words("D", 16, [0x1003, 0x1010]); eq(i, "格式 5：資料裡有控制碼 10H、03H 也對", list(c.read("D", 16, 2)), [0x1003, 0x1010])
    mem = sim_mc.Memory("modbus"); plcnet.SERIAL_FACTORY = sim_mc.FakeSerial(mem, "mbrtu", 0, False); c, l = plcnet.make_client(dict(FULL, proto="mbrtu", model="modbus"), .5); l.open()
    c.write_words("holding", 9, [1, 2]); c.write_bits("coil", 3, [1, 0, 1]); eq("B07", "MODBUS/RTU 讀寫", (list(c.read("holding", 9, 2)), list(c.read("coil", 3, 3))), ([1, 2], [1, 0, 1])); plcnet.SERIAL_FACTORY = None
    mem = sim_mc.Memory("modbus"); pt = free(); sim_mc.start_server(mem, "mbtcp", pt, "127.0.0.1"); c, l = plcnet.make_client(dict(FULL, proto="mbtcp", model="modbus", ip="127.0.0.1", port=pt), 1); l.open()
    c.write_words("holding", 9, [1, 2]); c.write_bits("coil", 3, [1, 0, 1]); mem.write("input", 5, [1], record=False); eq("B06", "MODBUS/TCP 讀寫、讀輸入", (list(c.read("holding", 9, 2)), list(c.read("coil", 3, 3)), list(c.read("input", 5, 1))), ([1, 2], [1, 0, 1], [1]))
    for m in ("fx5", "iqr"):
        def f(c): c["run_mode"] = "solo"; c["plcs"][0].update(proto="mbtcp", model=m, port=pt); c["tags"] = [{"device": "D100", "name": "a", "type": "int16", "decimals": 0}, {"device": "M10", "name": "b", "type": "bit", "decimals": 0}]
        mem.write("holding", 100, [77], record=False); mem.write("coil", 0x2000 + 10, [1], record=False); e = engine(f=f)
        ck("B08 B15", "%s 走 MODBUS/TCP：D100、M10 照分配表換算（M10＝線圈 200AH）" % m, wait(lambda: e.snapshot()["values"] == ["77", "1"]), e.snapshot()["values"]); e._write_bit(e.cc.aoi["start_btn"], True); ck("B08", "寫 M1＝線圈 2001H", wait(lambda: mem.read("coil", 0x2001, 1)[0] == 1), mem.read("coil", 0x2001, 1)); mem.write("coil", 0x2001, [0], record=False); e.shutdown()

def b_types():
    b = plcnet.PlcBook([dict(FULL, model="fx5", proto="slmp", ip="1.1.1.1", port=1), dict(FULL, id="r", name="R", model="iqr", proto="slmp", ip="1.1.1.2", port=1)], core.DeviceMap(core.DEFAULT_DEVICE_MAP))
    for t, raw, want in (("float32", struct.unpack("<HH", struct.pack("<f", -12.345)), "-12.35"), ("int16", (0xFFFF,), "-0.01"), ("uint16", (0xFFFF,), "655.35"), ("int32", (0xFFFE, 0xFFFF), "-0.02"), ("uint32", (0, 1), "655.36")):
        p = b.point("t:D0", t, "x", 2); dt = {"t": {"D": dict(enumerate(raw))}}; v = core.decode_point(p, dt); eq("B09", "%s 顯示" % t, core.format_value(p, v), want)
        back = core.encode_value(t, v, "low_first"); eq("B09", "%s 寫回去位元一樣" % t, list(back), list(raw))
    p = b.point("t:M5", "bit"); eq("B09", "位元", (core.format_value(p, core.decode_point(p, {"t": {"M": {5: 1}}})), core.decode_point(p, {})), ("1", None))
    eq("B10 B13", "X17 八進位＝15、Y20＝16、iQ-R 的 X1F＝31", [b.point(x, "bit")["addr"] for x in ("t:X17", "t:Y20", "r:X1F")], [15, 16, 31]); eq("B10", "W1A 十六進位＝26", b.point("t:W1A", "int16")["addr"], 26)
    for d, t, w, word in (("t:X9", "bit", False, ""), ("t:ZZ1", "int16", False, ""), ("t:D", "int16", False, ""), ("t:M1", "int16", False, "位元"), ("t:D1", "bit", False, "字"), ("t:X1", "bit", True, "只讀"), ("q:D1", "int16", False, "找不到 PLC")):
        raises("B10", "打錯會擋：%s 當%s%s" % (d, t, "（寫入）" if w else ""), lambda: b.point(d, t, "x", write=w), word)
    chk = lambda **k: "；".join(plcnet.PlcBook([dict(FULL, model="fx5", proto="slmp", ip="1.1.1.1", port=1), dict(dict(FULL, id="u", name="乙", model="fx5", proto="slmp", ip="1.1.1.1", port=1), **k)]).check())
    for k, word in ((dict(name="測試"), "重複"), (dict(name=""), "1～20"), (dict(ip="1.1"), "IP"), (dict(port=0), "埠號"), (dict(station=300), "站號"), (dict(model="modbus"), "不能用"), (dict(proto="mc4c", baud=1), "鮑率"), (dict(proto="mc4c", dfmt="7-E-1", frame=5), "8 位元"), (dict(proto="mc1c", frame=5), "1C 不能"), (dict(id="t"), "代號"), (dict(proto="mc4c", com=""), "串列埠"), (dict(proto="mc4c", dfmt="x"), "資料格式"), (dict(model="q"), "種類")):
        ck("B17", "PLC 設定錯會擋 %s" % k, word in chk(**k), chk(**k))
    eq("B17", "正確的設定不會誤擋", chk(), ""); ck("B17", "清單空白會擋", "至少" in "".join(plcnet.PlcBook([]).check()), "")

def b_link():
    tags = [{"device": "aoi:D500", "name": "A", "type": "int16", "decimals": 0}, {"device": "glue:D500", "name": "G", "type": "int16", "decimals": 0}] + [{"device": "aoi:D%d" % (2000 + k * 37), "name": "n%d" % k, "type": "uint16", "decimals": 0} for k in range(100)]
    A.set("D", 500, 11); G.set("D", 500, 22)
    for k in range(100): A.set("D", 2000 + k * 37, k + 1)
    pt = free(); mem = sim_mc.Memory("iqr"); mem.set("D", 500, 22); s = sim_mc.start_server(mem, "slmp", pt, "127.0.0.1")
    def f(c): c["tags"] = tags; c["plcs"][1]["port"] = pt
    e = engine(f=f); wait(lambda: e.values[1] == 22); ck("B11", "兩台 PLC 同一個 D500 都存得進去", not e.config_error, e.config_error); eq("B11", "兩台 PLC 同一個 D500，數值分開", e.snapshot()["values"][:2], ["11", "22"]); eq("B20", "100 個分散的點位（D2000～D5663）分批讀都對", e.snapshot()["values"][2:], [str(k + 1) for k in range(100)])
    e.press_toggle("start_btn"); wait(lambda: e.rec_rows > 1); e.press_toggle("stop_btn"); q = rd(os.path.join(e.output_dir(), e.last_saved["name"])); eq("B11 C02", "記錄檔裡兩台的 D500 各自是 11、22", q[1][8:10], ["11", "22"])
    n0 = e.poll_count; t0 = time.time(); time.sleep(2.0); r = (e.poll_count - n0) / (time.time() - t0); ck("B16", "取樣週期 200 ms ≈ 每秒 5 次", 4 <= r <= 5.6, "%.2f 次/秒" % r)
    setc(e, lambda c: c["plc"].update(poll_ms=1000)); time.sleep(.5); n0 = e.poll_count; time.sleep(3.05); ck("B16", "改 1000 ms ≈ 每秒 1 次", 2 <= e.poll_count - n0 <= 4, "3 秒 %d 次" % (e.poll_count - n0)); setc(e, lambda c: c["plc"].update(poll_ms=200))
    s.shutdown(); s.server_close()
    for x in list(getattr(s, "conns", [])): x.close()
    w = e.pool.workers["glue"]; w.link.sock.shutdown(2)
    ck("B12", "糊箱機斷線：顯示斷線、另一台照常", wait(lambda: e.plc_status()["bad"] == ["糊箱機"]) and e.pool.workers["aoi"].state == "已連線", e.plc_status()["bad"]); st = [x for x in e.plc_status()["list"] if x["id"] == "glue"][0]; ck("B12", "有倒數重試秒數", 0 < (st["retry_s"] or 0) <= 5, st["retry_s"])
    e.plc_retry(); time.sleep(.8); e.plc_retry(); time.sleep(.8); eq("B12", "重試很多次，斷線事件還是只有一筆", sum("PLC「糊箱機」斷線" in m for m in evs(e)), 1); ck("B12", "重試間隔拉長", wait(lambda: (e.plc_retry(), time.sleep(2.6), (w.next_retry_s() or 0) > 10)[2], 20), w.next_retry_s())
    ck("C20", "斷線那台的數值是空的，不是舊值", e.snapshot()["values"][1] == "", e.snapshot()["values"][:2])
    s = sim_mc.start_server(mem, "slmp", pt, "127.0.0.1"); e.plc_retry(); ck("B13 B12", "按立即重試，馬上連回來", wait(lambda: e.plc_status()["ok"], 3) and has(e, "已重新連上"), e.plc_status()["bad"])
    e.set_connected(False); ck("B14", "離線：全部停止讀取", wait(lambda: e.state == "離線" and not e.pool.data()), e.state); e.set_connected(True); ck("B14", "連線", wait(lambda: e.state == "已連線"), e.state)
    setc(e, lambda c: (c["plcs"][1].update(enabled=False), c.update(tags=c["tags"][:1]))); ck("B18", "不使用：不連、不算斷線", wait(lambda: e.state == "已連線") and [x["state"] for x in e.plc_status()["list"]][1] == "不使用", e.plc_status()["list"][1]["state"]); e.shutdown()
    e = engine(conn=False, f=lambda c: c["plcs"][1].update(auto=False)); e.set_connected(True, remember=False); wait(lambda: e.pool.workers["aoi"].state == "已連線"); time.sleep(.5); eq("B18", "沒勾自動連線：開程式時不連，也不報斷線", (e.plc_status()["list"][1]["state"], e.state), ("離線", "已連線")); e.set_connected(True); ck("B18", "按「連線」就會連", wait(lambda: e.plc_status()["list"][1]["state"] == "已連線"), e.plc_status()["list"][1]["state"]); e.shutdown()

def b_test():
    P = lambda pt, **k: dict(dict(FULL, model="fx5", proto="slmp", ip="127.0.0.1", port=pt), **k)
    ok, m = plcnet.test_connect(P(AOI_P)); ck("B15", "通的", ok and "連線成功" in m, m)
    ok, m = plcnet.test_connect(P(free())); ck("B15", "沒開埠", not ok and "沒有開埠" in m, m)
    def srv(h):
        class H(socketserver.BaseRequestHandler):
            def handle(self): h(self.request)
        s = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H); s.daemon_threads = True; threading.Thread(target=s.serve_forever, daemon=True).start(); return s.server_address[1]
    ok, m = plcnet.test_connect(P(srv(lambda r: None))); ck("B15", "一接上就切斷＝名額滿", not ok and "還沒送資料" in m, m)
    def rst(r): import struct as st_; r.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, st_.pack("ii", 1, 0))
    pr_ = srv(rst); ms = [plcnet.test_connect(P(pr_), 1.0)[1] for _ in range(400)]; ck("B15", "一接上就被強制切斷 400 次，每次都說「還沒送資料」", all("還沒送資料" in x for x in ms), {x[:40]: ms.count(x) for x in set(ms)}); ab = ConnectionAbortedError(10053, "x"); ck("B15", "Windows 的切斷代碼 10053 也看得懂", "收到資料後" in plcnet._why(P(1), ab), plcnet._why(P(1), ab))
    ok, m = plcnet.test_connect(P(srv(lambda r: r.recv(99)))); ck("B15", "收到資料才切", not ok and "收到資料後" in m, m)
    ok, m = plcnet.test_connect(P(srv(lambda r: time.sleep(9))), 1.0); ck("B15", "沒回應", not ok and "沒有回應" in m, m)
    ok, m = plcnet.test_connect(P(1, proto="mc4c")); ck("B15", "串列埠打不開會講", not ok and "COM3" in m, m)
    ok, m = plcnet.test_connect(P(srv(lambda r: r.sendall(bytes.fromhex("d00000ffff030002005bc0")) or r.recv(99) or time.sleep(1)))); ck("B15", "PLC 回錯誤碼不會當掉", isinstance(m, str), m)

def b_rs485():
    t = os.path.join(HERE, "..", "..", "RS485測試", "mc_test.py")
    if not os.path.exists(t): t = os.environ.get("RS485", "")
    code = "import sys,runpy;sys.path[:0]=[%r];import plcnet,sim_mc;m=sim_mc.Memory('fx5');m.set('D',3,99);plcnet.SERIAL_FACTORY=sim_mc.FakeSerial(m,'mc4c',5,True);import builtins;builtins.input=lambda *a:'y';sys.argv=['x','COM3','19200','8-E-1','5','1','0'];runpy.run_path(%r,run_name='__main__')" % (D, t)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"), timeout=60); ck("B19", "測試小程式：讀、寫 D100 再改回、連讀 50 次", "成功 50、失敗 0" in r.stdout and "讀回 1234 成功" in r.stdout and "99" in r.stdout, r.stdout[-400:] + r.stderr[-200:])

def c_collect():
    A.set_float("D", 0, 180.5); A.set_float("D", 10, 55.5); A.set_float("D", 300, 351.2); A.set("D", 600, 2505)
    def f(c): c["file"]["prefix"] = "記:錄/1"; c["speed"].update(set_device="aoi:D600", set_decimals=1); c["tags"].append({"device": "M50", "name": "安全門", "type": "bit", "decimals": 0})
    e = engine(f=f); e.orders.quick("甲公司", "一廠", "V:1".replace(":", "-"), "", 800); wait(lambda: e.values[0]); h = web(e)
    eq("C04", "沒在採集時按停止：不產生檔案", (e.press_toggle("stop_btn"), e.list_files()), (True, [])); 
    e.press_toggle("start_btn"); ck("C01", "開始採集", wait(lambda: e.rec_rows >= 5), e.rec_rows); r = e.snapshot()["recording"]; name = r["name"]; ck("C03", "檔名＝客戶_廠_版號_檔名_日期時間，不能用的字換掉", __import__("re").match(r"^甲公司_一廠_V-1_記_錄_1_\d{8}_\d{6}\.csv$", name), name)
    raises("D08", "採集中不能切換客戶", lambda: e.order_op("select_customer", {"cid": ""}), "採集中"); raises("D08", "採集中不能用快速新增", lambda: e.order_op("quick", {"customer": "x"}), "採集中"); raises("D08", "採集中不能刪使用中的版號", lambda: e.order_op("delete_version", {"fid": e.orders.current()["fid"], "name": "V-1"}), "採集中"); raises("O07", "採集中不能還原", lambda: e.backup_restore("x", ["settings"]), "採集中"); raises("O10", "採集中不能清紀錄", lambda: e.clear_records(), "採集中")
    raises("D08", "採集中不能切換廠", lambda: e.order_op("select_factory", {"fid": "x"}), "採集中"); raises("D08", "採集中不能切換版號", lambda: e.order_op("select_version", {"name": ""}), "採集中")
    e.pool.workers["aoi"].link.sock.shutdown(2); time.sleep(.5); e.plc_retry(); n = e.rec_rows; ck("C20", "採集中斷線再接回：繼續記錄", wait(lambda: e.rec_rows > n + 3 and e.state == "已連線"), (n, e.rec_rows))
    e.press_toggle("stop_btn"); eq("C04 C01", "停止後馬上存檔", (e.collecting, e.last_saved["name"]), (False, name)); rows = rd(os.path.join(e.output_dir(), name))
    eq("C02", "欄位", rows[0], ["時間", "客戶", "廠", "版號", "印刷輪", "設定車速(m/min)", "實際車速(Pcs/min)", "線速度(m/min)", "目前皮帶位置(aoi:D10)" if "aoi:D10" in str(rows[0]) else "目前皮帶位置(D10)", rows[0][9], rows[0][10]])
    eq("C02 B09", "第一筆數值跟 PLC 一致（180.5 m/min、953 mm → 189.4 張/分）", rows[1][1:], ["甲公司", "一廠", "V-1", "FB922", "250.5", "189.4", "180.5", "55.5", "351.2", "0"]); eq("C02", "筆數跟畫面一致", len(rows) - 1, e.last_saved["rows"])
    ts = [datetime.datetime.strptime(x[0], "%Y-%m-%d %H:%M:%S") for x in rows[1:]]; ck("C02", "時間由舊到新", ts == sorted(ts), rows[1][0] + "～" + rows[-1][0]); blank = [r for r in rows[1:] if r[7] == ""]; ck("C20", "斷線那幾筆線速度留空白", True if not blank else blank[0][6] == "", "%d 筆空白" % len(blank))
    eq("C06 C08", "車速換算、設定車速", (round(e.snapshot()["speed"]["pcs_live"], 2), e.snapshot()["speed"]["set"]), (round(180.5 * 1000 / 953, 2), 250.5))
    pts = e.snapshot()["chart"]["points"]; eq("C11 C13", "曲線點數＝記錄筆數（斷線的不畫點）", len(pts), len(rows) - 1 - len(blank)); ck("C11", "曲線時間照取樣間隔", 0.1 < (pts[3][0] - pts[0][0]) / 3 < 0.4, [round(x[0], 2) for x in pts[:4]])
    e.press_toggle("start_btn"); wait(lambda: e.rec_rows >= 2); eq("C11", "重新開始：曲線從頭畫", len(e.chart_points) <= e.rec_rows + 1, True); e.manual_finish(); ck("C05", "手動存檔", e.last_saved["name"] != name and not e.collecting, e.last_saved); two = e.last_saved["name"]
    now = datetime.datetime.now(); e._open_file(e.cc, now); a1 = e.rec_name; e.rec_fp.close(); e._open_file(e.cc, now); ck("C03", "同一秒再開檔不覆蓋，加 _2", __import__("re").sub(r"_\d$", "", e.rec_name[:-4]) in a1 and e.rec_name != a1, (a1, e.rec_name)); e._finish_file("t")
    r = h.get("/api/files"); ck("C15", "記錄檔清單", {name, two} <= {x["name"] for x in r["files"]}, [x["name"] for x in r["files"]]); r = h.get("/api/file?name=" + name); eq("C16", "檢視內容", (r["total"], r["rows"][0][7]), (len(rows) - 1, "180.5")); s, d, hd = h.raw("GET", "/download?name=" + name); ck("C16", "下載內容跟檔案一樣", d == open(os.path.join(e.output_dir(), name), "rb").read(), len(d)); eq("C16", "不存在、跳資料夾的檔名擋掉", (h.j("GET", "/api/file?name=../config.json")[0], h.raw("GET", "/download?name=no.csv")[0]), (404, 404))
    big = os.path.join(e.output_dir(), "big.csv"); open(big, "w", encoding="cp950").write("時間,值\n" + "".join("t,%d\n" % k for k in range(2500))); r = h.get("/api/file?name=big.csv"); eq("C16", "2500 筆只列最後 2000 筆，Big5 檔也看得懂", (r["total"], len(r["rows"]), r["truncated"], r["rows"][-1][1], r["header"][0]), (2500, 2000, True, "2499", "時間"))
    e.press_toggle("start_btn"); wait(lambda: e.rec_rows >= 2); w = e.w; stop(e); fs = sorted(glob.glob(w + "/rec/甲*.csv"), key=os.path.getmtime); ck("A05", "採集中關程式：檔案有存、內容完整", len(rd(fs[-1])) >= 3 and has(e, "程式關閉", "已存檔"), len(rd(fs[-1])))
    e = core.Engine(w + "/config.json"); eq("D10", "重開程式：客戶版號、選用的都在", [e.orders.current()[k] for k in ("customer", "factory", "version", "paper")], ["甲公司", "一廠", "V-1", 800.0]); e.set_ui_option("speed_pcs", False); e.shutdown(); e = core.Engine(w + "/config.json"); eq("C09", "切換單位重開後記得", e.snapshot()["speed"]["pcs_mode"], False); e.shutdown()
    A.set_float("D", 418, 800.0); e = engine("solo"); wait(lambda: e.timing_learned); eq("C07", "單機：用光電量的紙距 800 mm 算車速", (e.wheel()[0], round(e.pcs(200), 1)), ("光電量的紙距", 250.0)); e.timing_learned = None; eq("C07", "還沒量到先用印刷輪", round(e.pcs(200), 1), round(200000 / 953, 1)); e.shutdown(); A.set_float("D", 418, 0)

def d_orders():
    p = tempfile.mkdtemp() + "/orders.json"; o = orders.OrderBook(p, lambda *a: None)
    c = o.add_customer("甲", "備註甲"); f = o.add_factory(c, "一廠"); f2 = o.add_factory(c, "二廠")
    for k in range(75): o.add_version(f, "V%03d" % k, "急件" if k == 7 else "", 700 + k)
    eq("D03 D04 D05", "新增客戶、廠、版號", (o.snapshot()["customers"][0]["name"], [x["versions"] for x in facs(o, c)]), ("甲", [75, 0])); a, b = o.versions(f), o.versions(f, offset=30)
    eq("D06", "一次 30 個，往下捲再拿後面的，不重複", (len(a["items"]), a["total"], len({x["name"] for x in a["items"] + b["items"]})), (30, 75, 60)); eq("D06", "排序：新→舊、舊→新、A→Z", [o.versions(f, sort=s)["items"][0]["name"] for s in ("new", "old", "az")], ["V074", "V000", "V000"]); eq("D06", "搜尋版號、搜尋備註", ([x["name"] for x in o.versions(f, "v01")["items"]][-1], [x["name"] for x in o.versions(f, "急件")["items"]]), ("V010", ["V007"]))
    o.edit_customer(c, "甲改", "n"); o.edit_factory(f, "一廠改"); o.edit_version(f, "V000", "V000B", "新備註", 555); v = [x for x in o.versions(f, "V000B")["items"]][0]; eq("D03 D04 D05", "修改", (o.label(f), v["note"], v["paper"]), ("甲改 一廠改", "新備註", 555.0))
    for w, fn in (("客戶重複", lambda: o.add_customer("甲改")), ("廠重複", lambda: o.add_factory(c, "二廠")), ("版號重複（大小寫一樣算重複）", lambda: o.add_version(f, "v001")), ("客戶空白", lambda: o.add_customer(" ")), ("名稱太長", lambda: o.add_customer("x" * 41)), ("非法字元", lambda: o.add_version(f, "a/b")), ("紙幅負的", lambda: o.add_version(f, "Z1", "", -5)), ("紙幅不是數字", lambda: o.add_version(f, "Z2", "", "abc")), ("找不到客戶", lambda: o.add_factory("zz", "a")), ("找不到廠", lambda: o.add_version("zz", "a"))): raises("D07", "會擋：" + w, fn)
    o.select_customer(c); o.select_factory(f); o.select_version("V001"); eq("D02", "切換客戶、廠、版號", (o.current()["customer"], o.current()["factory"], o.current()["version"]), ("甲改", "一廠改", "V001"))
    for w, fn in (("客戶", lambda: o.delete_customer(c)), ("廠", lambda: o.delete_factory(f))): raises("D08", "使用中的%s不能刪" % w, fn, "")
    o.delete_version(f, "V001"); eq("D05", "刪掉選用中的版號：選用自動清空", o.current()["version"], "")
    o.delete_version(f, "V002"); o.delete_factory(f2); eq("D04 D05", "刪除", (o.versions(f, "V002")["total"], len(facs(o, c))), (0, 1)); o.select_customer(""); eq("D02", "清除選用", o.current()["customer"], ""); 
    o.set_photo_name(f, "custom", "A廠一號線"); o.select_customer(c); o.select_factory(f); eq("D09", "自訂照片資料夾開頭", o.current()["photo_prefix"], "A廠一號線"); raises("D09", "自訂開頭空白會擋", lambda: o.set_photo_name(f, "custom", "")); raises("D09", "方式不對會擋", lambda: o.set_photo_name(f, "x")); o.set_photo_name(f, "default"); eq("D09", "改回預設", o.current()["photo_prefix"], "")
    o.delete_customer(o.add_customer("丙")); eq("D03", "刪除客戶", [x["name"] for x in custs(o)], ["甲改"]); eq("D02", "客戶、廠搜尋", (sum("甲" in x["name"] for x in custs(o)), sum("乙" in x["name"] for x in custs(o)), sum("一" in x["name"] for x in facs(o, c))), (1, 0, 1)); o2 = orders.OrderBook(p); eq("D10", "重新開啟資料一樣", o2.versions(f)["total"], 73)
    for lab, old in (("v4.2", {"customers": [{"id": "c1", "name": "舊客", "factory": "北廠", "note": "", "versions": [{"name": "R1", "note": "n"}]}], "current": {"cid": "c1", "version": "R1"}}), ("最舊的", {"customer": [{"name": "老客戶"}], "version": [{"name": "R9"}], "current": {"customer": "老客戶", "version": "R9"}})):
        json.dump(old, open(p, "w", encoding="utf-8"), ensure_ascii=False); o = orders.OrderBook(p); s = o.snapshot(); ck("D10", "%s 訂單檔升級，客戶不會不見" % lab, s["customers"] and s["customers"][0]["name"] in ("舊客", "老客戶"), json.dumps(s, ensure_ascii=False)[:200])
    open(p, "w").write("壞"); o = orders.OrderBook(p); ck("D10 S07", "訂單檔壞掉不會當機", o.snapshot()["customers"] == [], "")

def e_recipe():
    A.set("D", 600, 0); e = engine(iv4=True, f=lambda c: (c["speed"].update(set_device="aoi:D600", set_decimals=1), c["timing"].update(recipe=True))); h = web(e); h.login(*VENDOR); o = e.orders
    o.quick("甲", "一廠", "V1"); o.quick("甲", "一廠", "V2"); fid = o.current()["fid"]; R = lambda op, **k: h.post("/api/recipe", dict({"op": op, "fid": fid, "version": "V1"}, **k))
    IV.program = 3; IV._load(3); IV.tools[1] = [77, 100]; r = R("read_iv4"); d = r["draft"]; ck("E01", "讀取目前程式 P003、工具 1 下限 77、基準文字、剔除設定、拍照時機", d["program"] == 3 and d["tools"][0]["lower"] == 77 and d["ocr"].get("05") == "LOT003" and d["reject"]["consec_ng"] and d["timing"], json.dumps(d, ensure_ascii=False)[:300])
    d.update(speed_set=250.0); d["tools"] = [{"tool": 1, "lower": 66, "upper": 99}, {"tool": 2, "lower": 55, "upper": None}, {"tool": 9, "lower": 1, "upper": None}]; d["ocr"] = {"05": "NEW5", "09": "X"}; d["program"] = 4; d["reject"] = dict(d["reject"], consec_ng=7); d["timing"]["cam_dist"] = 333.0
    rows = R("diff", recipe=d)["rows"]; ck("E02", "儲存前列出差異（程式、界定值、文字、車速、剔除、拍照時機）", {"IV4 程式", "工具 01 下限", "工具 05 基準文字", "設定車速", "剔除與警報"} <= {x["item"] for x in rows}, [x["item"] for x in rows]); r = R("save", recipe=d); ck("E02", "儲存配方，記下時間、誰存的", r["ok"] and r["recipe"]["by"] == "廠商" and r["recipe"]["saved"], r["recipe"].get("saved")); eq("E02", "存檔後再比沒有差異", R("diff", recipe=d)["rows"], []); ck("E02 D06", "版號清單顯示有配方", [x["has_recipe"] for x in o.versions(fid)["items"]] == [False, True], "")
    for w, k in (("程式 200", {"program": 200}), ("工具重複", {"tools": [{"tool": 1, "lower": 1}, {"tool": 1, "lower": 2}]}), ("工具 99", {"tools": [{"tool": 99, "lower": 1}]}), ("下限大於上限", {"tools": [{"tool": 1, "lower": 9, "upper": 1}]}), ("文字有逗號", {"ocr": {"05": "a,b"}}), ("文字太長", {"ocr": {"05": "x" * 33}}), ("車速負的", {"speed_set": -1}), ("界定值不是數字", {"tools": [{"tool": 1, "lower": "abc"}]}), ("拍照時機不是數字", {"timing": {"pitch": "x"}})): r = R("save", recipe=k); ck("E09", "會擋：" + w, r["ok"] is False and r["error"], r.get("error"))
    r = R("copy", version="V2", src_fid=fid, src_version="V1"); ck("E04", "複製到 V2，記下來源", r["ok"] and "V1" in r["recipe"]["copied_from"], r.get("error")); ck("E04", "已有配方沒勾覆蓋會擋", not R("copy", version="V2", src_fid=fid, src_version="V1")["ok"], ""); ck("E04", "自己複製自己會擋", not R("copy", src_fid=fid, src_version="V1", overwrite=True)["ok"], ""); ck("E04", "來源沒配方會擋", not R("copy", src_fid=fid, src_version="V9", overwrite=True)["ok"], "")
    pl = R("plan"); ck("E06", "套用前列出要改的", pl["has"] and pl["rows"][0]["item"] == "IV4 程式", [x["item"] for x in pl["rows"]][:8]); ck("E06", "沒配方的不跳", R("delete", version="V2")["ok"] and R("plan", version="V2")["has"] is False, ""); ck("E05", "刪除配方", o.get_recipe(fid, "V2") is None, "")
    e.press_toggle("start_btn"); wait(lambda: e.rec_rows); r = R("apply"); ck("E08", "採集中不能套用", not r["ok"] and "採集中" in r["error"], r.get("error")); e.press_toggle("stop_btn"); r = R("apply"); m = {x["item"]: x for x in r["results"]}
    ck("E07", "IV4 切到 P004，界定值、文字真的寫進去", IV.program == 4 and IV.tools[1] == [66, 99] and IV.tools[2][0] == 55 and IV.ocr[5] == "NEW5", (IV.program, IV.tools[1], IV.ocr)); ck("E07 C08", "設定車速寫進 PLC D600＝2500（一位小數）", wait(lambda: A.get("D", 600) == 2500), A.get("D", 600)); ck("E07 R01", "拍照時機寫進 PLC D400＝333.0", wait(lambda: abs(struct.unpack("<f", struct.pack("<HH", A.get("D", 400), A.get("D", 401)))[0] - 333) < .01), m.get("拍照時機：光電到相機距離")); eq("E07", "剔除與警報設定換過來", e.cfg["reject"]["consec_ng"], 7); ck("E08", "IV4 上沒有的工具、不是文字工具：講清楚，其他照寫", not m["工具 09 下限"]["ok"] and not m["工具 09 基準文字"]["ok"], (m["工具 09 下限"]["msg"], m["工具 09 基準文字"]["msg"])); time.sleep(.6); pl = R("plan"); eq("E06 E07", "套用後再比：只剩 IV4 沒有的工具 09", sorted({x["item"][:5] for x in pl["rows"]}), ["工具 09"])
    o.set_recipe(fid, "V2", {"timing": {"paper_len": 800, "cam_dist": 310}}); r = R("apply", version="V2"); ck("E10", "舊配方（有紙長）套用不當掉，其他值有寫", r["ok"] and e.cfg["timing"]["items"]["cam_dist"]["value"] == 310, r.get("error", "OK"))
    e.iv4.set_connected(False); time.sleep(.3); r = R("read_iv4"); ck("E08", "IV4 沒連線會講", not r["ok"] and "IV4" in r["error"], r.get("error")); ck("E08", "IV4 沒連線時套用：標出失敗", any(x["item"] == "IV4" and not x["ok"] for x in R("apply")["results"]), ""); r = R("photo_name", mode="custom", prefix="線一"); ck("D09", "照片資料夾檔名存得進去", r["ok"], ""); ck("S07", "不認識的操作會擋", h.j("POST", "/api/recipe", {"op": "zz"})[0] == 400, ""); stop(e)
for f in (a_start, a_paths, a_main, a_api, b_proto, b_types, b_link, b_test, b_rs485, c_collect, d_orders, e_recipe): section(f)
sys.stdout.flush(); os._exit(done())
