# -*- coding: utf-8 -*-
"""改壞測試抓不到的地方，在這裡把「結果對不對」補核對（不是只有跑過）"""
import csv, datetime, glob, types, struct
from fenv import *
import aoi, auth, files, flap, iv4, machalarm, notify, orders, reject, report
DT = datetime.datetime

def w_aoi():
    ev = []; w = tempfile.mkdtemp(); cfg = dict(core.default_config()["aoi"], folder=w + "/img"); a = aoi.AoiManager(lambda: cfg, w, lambda m, c="": ev.append(m), lambda: [], get_root=lambda: {"tools": {"enabled": False, "rows": []}}); I = lambda no, js: {"no": no, "flags": 0, "why": None, "results": [{"judge": j, "tools": {}, "values": [], "no": i} for i, j in enumerate(js)]}
    a.start_batch("一"); s = a.on_mapped(I(1234, ["NG"])); a.on_file("x/a_NG.jpg", b"1"); a.rejudge(s.sid, "OK", "張三"); a._flush_events(); ck("F15", "改判事件寫出紙號、改前改後、誰改的", any("計數 1234" in x and "NG → OK" in x and "張三" in x for x in ev), ev[-2:]); s2 = a.on_mapped(I(None, ["NG"])); a.rejudge(s2.sid, "OK", ""); a._flush_events(); ck("F15", "沒有紙號：寫 -", any("計數 -）" in x for x in ev), ev[-1:])
    bn = a.batch["name"]; p = a.batch["path"]; a.start_batch("二"); open(p + "/00077_S55_01-02_圖_NG.jpg", "wb").write(b"1"); open(p + "/00077_S55_02-02_字_OK.txt", "wb").write(b"1"); v = a.sheet_files(bn, 77); eq("F17", "舊批的那張紙：每個檔能不能預覽、判定、紙號", ([(x["judge"], x["view"]) for x in v["photos"]], v["no"], v["judge"]), ([("NG", True), ("OK", False)], 55, "NG")); a.shutdown()

def w_auth():
    e = engine(conn=False); L = web(e); L.login(*VENDOR); r = L.post("/api/auth/save", {"accounts": [{"rank": 3, "name": "夜班"}]}); ck("M05", "存帳號：回報改了什麼、寫事件", "帳號設定已儲存" in r["changes"] and has(e, "帳號設定已儲存"), r); B = Http(e.port, e.app.local_token); B.login("boss"); it = {x["key"] for x in B.get("/api/auth")["items"]}; own = {x[0] for x in auth.perm_items_all() if x[4]}; show = {k for k in own if e.auth.data["perms"][k].get("open") and int(e.auth.data["perms"][k]["1"]) > 0 and not (auth.PERM_INDEX[k][3] and not e.auth.feature_on(auth.PERM_INDEX[k][3]))}
    eq("M07", "主管的權限表：看得到、可以分配的項目剛好這些", it, show); L.post("/api/auth/save", {"accounts": [{"rank": 3, "pw": "nightpw1"}]}); n = e.settings_export("我", "x"); n = n["name"] if isinstance(n, dict) else os.path.basename(n); L.post("/api/auth/save", {"accounts": [{"rank": 3, "pw": "otherpw1"}]}); e.settings_import(n, "我"); f = json.load(open(e.w + "/auth.json", encoding="utf-8")); eq("O09", "匯入設定：帳號密碼一起回來，檔案裡也是（重開還在）", (e.auth.data["accounts"][2]["pw"], f["accounts"][2]["pw"], len(e.auth.sessions)), ("nightpw1", "nightpw1", 0)); L.login(*VENDOR)
    b = e.backup_now()["name"]; r = e.backup_restore(b, ["settings", "auth"], "我"); ck("O03", "還原備份：回報還原了哪些", isinstance(r, list) and len(r) == 2 and all(isinstance(x, str) for x in r), r); stop(e)

def w_core():
    c = core.default_config(); c["run_mode"] = "solo"; c["speed"]["set_device"] = "glue:D14"; c["tags"] = [{"device": "aoi:D0", "name": "近", "type": "int16", "decimals": 0}, {"device": "glue:D1", "name": "遠", "type": "int16", "decimals": 0}]; cc = core.CompiledConfig(c); s = "；".join(cc.skipped); ck("G13", "單機：不讀的點列出來，自己這台的不會列、必要的標 ⚠", "遠（" in s and "設定車速" in s and "近（" not in s and "⚠" not in s, s); c["chart"]["device"] = "glue:D0"; s = "；".join(core.CompiledConfig(c).skipped); ck("G13", "單機但線速度設到別台：標 ⚠", "⚠ 線速度（" in s, s)
    m = core.merge_config({"web": {"secret": "abc", "password": "x", "port": 9000}}); eq("A09", "舊設定的網頁密碼、金鑰會清掉，埠號留著", ("secret" in m["web"], "password" in m["web"], m["web"]["port"]), (False, False, 9000))
    x = core.default_config(); n = core.migrate_v43({"reject_dev": {"out_alarm": "aoi:M77"}}, x); ck("A09", "舊的捆計數設定：輸出點留著、改成讀糊箱機、講清楚", x["reject_dev"]["out_alarm"] == "aoi:M77" and x["reject_dev"]["in_dev"] and any("捆數改成讀糊箱機" in t for t in n), (n, x["reject_dev"])); x = core.default_config(); x["reject_dev"]["in_dev"] = "glue:D999"; n = core.migrate_v43({"reject_dev": {"in_dev": "glue:D999"}}, x); eq("A09", "已經是新格式的不動", (x["reject_dev"]["in_dev"], any("捆數" in t for t in n)), ("glue:D999", False))
    e = engine(); Fi = []; e.notifier.fire = lambda k, t, *a: Fi.append(k) or True; A.set("M", 4, 0); time.sleep(1.4); Fi.clear(); A.set("M", 4, 1); ck("L05", "異常燈亮：通知一次", wait(lambda: Fi.count("alarm_lamp") == 1, 6), Fi); time.sleep(2.6); eq("L05", "一直亮著不會重複通知", Fi.count("alarm_lamp"), 1); A.set("M", 4, 0); time.sleep(1.5); A.set("M", 4, 1); ck("L05", "滅了再亮：再通知", wait(lambda: Fi.count("alarm_lamp") == 2, 6), Fi); A.set("M", 4, 0)
    e.set_connected(False); ck("B12", "切換離線：寫事件", has(e, "切換為離線"), evs(e)[-1:]); e.set_connected(True); ck("B12", "切換連線：寫事件", has(e, "切換為連線"), evs(e)[-1:])
    n0 = [0]; w_ = e.pool.workers["aoi"]; wait(lambda: w_.data, 6); o = w_._read_all; w_._read_all = lambda: (n0.__setitem__(0, n0[0] + 1), o())[1]; time.sleep(2.1); ck("B12", "照設定的 200 ms 週期讀，不會一直狂讀", 7 <= n0[0] <= 13, n0[0]); w_._read_all = o
    e.aoi.start_batch("報告"); s = e.aoi.on_mapped({"no": 1, "flags": 0, "why": None, "results": [{"judge": "OK", "tools": {}, "values": [], "no": 1}]}); bn = e.aoi.batch["name"]; st = e.aoi.batch["start"] = "2026-12-30 01:02:03"; p = e.make_report(bn); p = p if isinstance(p, str) else p[0]; h = open(p, encoding="utf-8").read(); ck("K02", "跑到一半做的報告：有開始時間、張數", st in h, (st, p)); fl = e.flap.snapshot(); eq("R06", "糊面學習狀態", sorted(fl), ["n", "need", "now", "ref", "warned"]); d = web(e).get("/api/state?since=0")["extras"]["flap"]; ck("R06", "畫面拿得到糊面學習狀態", d["need"] == flap.N, d); stop(e)
    e = engine(iv4=True); L = web(e); L.login(*VENDOR); ck("Q01", "IV4 連上：寫「自動傳送已開啟」", has(e, "自動傳送判定結果已開啟"), evs(e)[:4]); L.get("/api/state?since=0"); pn = e.iv4.snapshot()["info"]; eq("Q05", "目前程式的名稱會記到程式清單", e.aoi.prog_names.get(str(pn["program"])), pn["program_name"]); stop(e)

def w_files():
    e = engine(conn=False); web(e); R = e.output_dir(); os.makedirs(R + "/a/b/c", exist_ok=True); fm = next(v for v in list(vars(e.app).values()) + list(vars(e).values()) if v.__class__.__name__ in ("FileManager", "Files")); open(R + "/x.csv", "w").write("1"); fm.rename("rec", "x.csv", "y"); ck("P04", "改名事件寫出在哪裡、改成什麼，沒打副檔名沿用", has(e, "改名 x.csv → y.csv") and fm._show("rec", os.path.join(R, "a", "b")) == fm.roots_fn()["rec"][0] + " › a › b" and os.path.exists(R + "/y.csv"), evs(e)[-1:]); T = lambda d: json.dumps(fm.tree("rec", d) if fm.tree.__code__.co_argcount > 2 else fm.tree("rec")); ck("P01", "資料夾樹只列指定的層數", '"c"' not in T(2) and '"b"' in T(2), T(2)); ck("P01", "三層都看得到", '"c"' in T(3), T(3))
    fm.is_locked = lambda p: str(p).endswith("y.csv")
    for f, w in ((lambda: fm.rename("rec", "y.csv", "z.csv"), "改名"), (lambda: fm.delete("rec", ["y.csv"]), "刪除"), (lambda: fm.transfer("rec", ["y.csv"], "rec", "a", move=True), "移動")): raises("P04 P05 P06", "記錄中的檔不能" + w, f, "記錄中")
    ck("P04", "檔案還在原地", os.path.exists(R + "/y.csv"), os.listdir(R)); stop(e)

def w_misc():
    eq("J05", "異常持續秒數", machalarm._secs("2026-12-31 08:00:00", "2026-12-31 08:01:05"), 65); it, er = machalarm.parse_list("機台,軟元件或數值,代碼,異常內容,處理方式,等級,停機原因\nAOI,,E1,沒有軟元件,,停機,\n怪機,M1,E1,x,,停機,\nAOI,M3,E3,好的,,怪級,\nAOI,M4,E4,好的,修,警告,\n".encode("utf-8-sig"), "a.csv", {"AOI": "aoi"}, []); eq("J07", "匯入錯的列：列號跟 Excel 看到的一樣", [x.split("：")[0] for x in er], ["第 2 列", "第 3 列", "第 4 列"]); eq("J07", "好的那一列完整匯入", [(x["plc"], x["key"], x["code"], x["text"], x["action"], x["level"]) for x in it], [("aoi", "M4", "E4", "好的", "修", "警告")])
    F = []; n = types.SimpleNamespace(cond=lambda k: {"on": True, "val": 60}, fire=lambda k, t, now=None: F.append((k, t)) or True); w = notify.Watch(n); [w.link("plc_down", True, False, "PLC ", t) for t in (0, 30, 59)]; eq("L05", "斷線 59 秒：還不通知", F, []); [w.link("plc_down", True, False, "PLC ", t) for t in (61, 90)]; eq("L05", "滿 60 秒通知一次、寫秒數", F, [("plc_down", "PLC 已斷線 61 秒")]); w.link("plc_down", True, True, "PLC ", 100); [w.link("plc_down", True, False, "PLC ", t) for t in (200, 270)]; eq("L05", "恢復後又斷線：會再通知", len(F), 2)
    ev = []; o = orders.OrderBook(tempfile.mkdtemp() + "/o.json", lambda m, c="": ev.append(m)); o.quick("甲", "一廠", "V1"); eq("D01", "快速新增事件：客戶、廠、版號都寫", ev[-2:], ["新增客戶 甲、廠 一廠、版號 V1", "切換客戶版號：%s / V1" % ev[-1].split("：")[1].split(" / ")[0]]); o.quick("甲", "一廠", "V2"); eq("D01", "只新增版號就只寫版號", ev[-2], "新增版號 V2"); f = o.current()["fid"]; o.edit_factory(f, "二廠"); eq("D04", "改廠名事件", ev[-1], "修改廠：甲 一廠 → 二廠")
    for ip, ok in (("192.168.3.7", True), ("192.168.3", False), ("192.168.3.999", False), ("abc", False), ("", False)):
        ps = plcnet.default_plcs(); ps[0]["ip"] = ip; er = plcnet.PlcBook(ps).check(); eq("B16", "PLC 的 IP「%s」%s" % (ip, "可以" if ok else "會擋"), not any("IP" in x for x in er), ok)
    bk = plcnet.PlcBook(plcnet.default_plcs()); P = lambda d, n=1: dict(bk.point("aoi:" + d, "int16", "x"), nregs=n) if "nregs" in bk.point("aoi:D0", "int16", "x") else bk.point("aoi:" + d, "int16", "x"); lim, gap = plcnet.block_limits("slmp", False); eq("B20", "讀取範圍合併：靠近的併一次讀、離遠的分開、太長的切開", [b for b in bk.plan([P("D0"), P("D%d" % gap), P("D%d" % (gap * 3 + 50))] if hasattr(bk, "plan") else [])["aoi"]] if hasattr(bk, "plan") else None, [("D", 0, gap + 1), ("D", gap * 3 + 50, 1)] if hasattr(bk, "plan") else None)
    dm = core.DeviceMap(core.DEFAULT_DEVICE_MAP); Q = lambda d: plcnet.parse_device({"proto": "mbtcp", "model": "modbus", "use_map": True}, d, dm)["readonly"]; eq("B10", "MODBUS 對照：X 只讀，D、M 可以寫", [Q(x) for x in ("X0", "D0", "M0")], [True, False, False])
    t = reject.RejectTracker(lambda: {}, lambda: {}, lambda *a: 0, writer=None, notify=None, linked=lambda: True, on_close=None); [t.on_sheet(k, k in (3, 7)) for k in range(1, 9)]; [t.on_glue(5, n, 0, 0) for n in range(0, 6)]; t.on_glue(5, 2, 1, 0); b = t.bundle; eq("G01 G02", "滿捆換捆：前一捆 5 張 NG 在第 3 張；這次數到的 2 張算進新的一捆，NG 在第 2 張", ([(r["count"], [z["at"] for z in r["ng_at"]]) for r in t.history][:1], b["count"], [z["at"] for z in b["ng_at"]]), ([(5, [3])], 2, [2]))
    s = report.SpeedLog(); [s.add(t_, v, 100) for t_, v in ((1000.0, 1), (1000.5, 2), (1001.0, 3), (1001.4, 4), (1002.1, None), (1002.2, 5))]; eq("K02", "報告的車速：每秒一點、讀不到的不記", [(a, b) for a, b, _ in s.points()], [(1000.0, 1.0), (1001.0, 3.0), (1002.2, 5.0)])

def w_two():
    """第二批改壞測試漏掉的"""
    import sheetmap, ftpserver, shifts, contextlib
    ev = []; w = tempfile.mkdtemp(); cfg = dict(core.default_config()["aoi"], folder=w + "/img"); a = aoi.AoiManager(lambda: cfg, w, lambda m, c="": ev.append(m), lambda: [], get_root=lambda: {"tools": {"enabled": False, "rows": []}}); eq("F17", "沒有這個資料夾的檔案", a.read_file("沒有", "x.jpg"), (None, None)); a.start_batch("一"); a.on_mapped({"no": 1, "flags": 0, "why": None, "results": [{"judge": "NG", "tools": {}, "values": [], "no": 0}]}); a.on_file("x/a_NG.jpg", b"1"); a.end_batch("x"); a.clear_records(); eq("O11", "清除 AOI 後記憶體裡的照片也清掉", (len(a.cache), a.cache_bytes, a.photo(1, 1)), (0, 0, (None, None))); a.shutdown(); n = [0]; o = aoi.AoiManager._check_capacity; aoi.AoiManager._check_capacity = lambda s_: n.append(s_); a = aoi.AoiManager(lambda: cfg, w, lambda m, c="": 0, lambda: []); time.sleep(3.5); aoi.AoiManager._check_capacity = o; ck("F21", "開程式後馬上檢查一次容量，之後約 10 秒一次，不會一直掃硬碟", 1 <= sum(x is a for x in n) <= 2, sum(x is a for x in n)); a.shutdown()
    d = auth.default_auth(); d["oem"].update(enabled=True, user="wei", name="維修廠"); m = auth.merge_auth(json.loads(json.dumps(d))); eq("M14", "重開程式：機械廠帳號設定還在", (m["oem"]["enabled"], m["oem"]["user"], m["oem"]["name"]), (True, "wei", "維修廠"))
    e = engine(iv4=True); L = web(e); L.login(*VENDOR); L.post("/api/auth/temp_add", {"user": "tmp1", "pw": "abcd1234", "hours": 24}); t = (DT.now() + datetime.timedelta(hours=24)).strftime("%Y-%m-%d %H"); ck("M11", "臨時帳號事件：寫對到期時間", has(e, "新增臨時帳號 tmp1（24 小時，到 " + t), evs(e)[-1:]); f = e.orders.quick("甲", "一廠", "V1"); e.orders.add_customer("乙", ""); cid = next(c["id"] for c in e.orders.snapshot()["customers"] if c["name"] == "乙"); e.orders.select_customer(cid); eq("D02", "切換客戶事件", evs(e)[-1], "切換客戶：乙")
    n0 = len(e.rejector.pipe); e._add_missed(2); eq("G01", "漏觸發的紙也送去數捆，不然捆裡第幾張會差掉", (len(e.rejector.pipe) - n0, e.rejector.pipe[-1]), (2, e.rejector.pipe[-1])); e.auth.data["features"]["reject"]["use"] = False; n0 = len(e.rejector.pipe); e._add_missed(1); eq("G01", "剔除功能關掉就不數", len(e.rejector.pipe) - n0, 0); e.auth.data["features"]["reject"]["use"] = True
    fid = e.orders.current()["fid"]; e.orders.quick("甲", "一廠", "V1"); fid = e.orders.current()["fid"]; cur = e.iv4.call(iv4.backup_current, timeout=9); t1 = next(t for t in cur["tools"] if t.get("lower") is not None); new = (t1["lower"] or 0) + 7; O = e.orders; (O.set_recipe if hasattr(O, "set_recipe") else O.save_recipe)(fid, "V1", {"program": cur["program"], "tools": [{"tool": t1["tool"], "lower": new, "upper": None}], "timing": {"cam_dist": 300.0}}); p = e.recipe_plan(fid, "V1"); rows = p["rows"] if isinstance(p, dict) else p; r = [x for x in rows if x["item"] == "工具 %02d 下限" % t1["tool"]]; ck("E06", "套用前清單：工具界定值寫出原本、改成多少", r and (r[0]["old"], r[0]["new"]) == (str(t1["lower"]), str(new)), rows)
    setc(e, lambda c: (c["timing"].update(recipe=True), c["timing"]["items"]["cam_dist"].update(value=300.0))); v0 = e.config_version; r = e.recipe_apply(fid, "V1"); r = r["results"] if isinstance(r, dict) else r; eq("E08", "拍照時機跟現在一樣：不用再寫", [x["item"] for x in r if "相機距離" in x["item"]], []); (O.set_recipe if hasattr(O, "set_recipe") else O.save_recipe)(fid, "V1", {"timing": {"cam_dist": 333.0}}); r = e.recipe_apply(fid, "V1"); r = r["results"] if isinstance(r, dict) else r; ck("E08", "拍照時機不同：寫進設定和 PLC", e.cfg["timing"]["items"]["cam_dist"]["value"] == 333.0 and r and all(x["ok"] for x in r), r)
    S = e.shifts; S.switch("早班", True); rec = {"secs": 100, "reason": "換紙"}; S.st["since"] = "2020-01-01 00:00:00"; e.cfg["oee"]["planned"] = ["換紙"]; e.stop_cnt[2] = None; e._stop_shift = S.st["since"]; b0 = (S.st["c"]["stop_s"], S.st["c"]["plan_stop_s"]); e._count_stop(rec, DT.now(), 1.0); e._count_stop(rec, DT.now(), 5.0); eq("I07 H06", "停機 100 秒又過 5 秒：停機、計畫停機都算 105", (S.st["c"]["stop_s"] - b0[0], S.st["c"]["plan_stop_s"] - b0[1]), (105.0, 105.0)); rec["reason"] = "故障"; e._count_stop(rec, DT.now(), 1.0); eq("I07 H06", "原因改成不是計畫停機：前面算的計畫停機退回來", (S.st["c"]["stop_s"] - b0[0], S.st["c"]["plan_stop_s"] - b0[1]), (106.0, 0.0))
    k = e.iv4; q = [0]; o = k._poll_slow; k._poll_slow = lambda c: (q.__setitem__(0, q[0] + 1), o(c))[1]; ck("Q02", "重置統計後馬上重讀", L.post("/api/iv4/cmd", {"op": "stats_reset"})["ok"] and wait(lambda: q[0] >= 1, .6), q[0]); r0 = []; sk = iv4.Iv4Client; stop(e)
    ev = []; cn = [0]
    class Bad(iv4.Iv4Client):
        def connect(s, *a, **k): cn[0] += 1; raise OSError("拒絕")
        open = connect
    lk = None
    with contextlib.ExitStack() as st: o = iv4.Iv4Client; iv4.Iv4Client = Bad; st.callback(setattr, iv4, "Iv4Client", o); lk = iv4.Iv4Link(lambda: {"ip": "127.0.0.1", "port": 1}, lambda m, *a: ev.append(m)); lk.set_connected(True); time.sleep(5); ck("Q01", "IV4 連不上：每隔幾秒才重試，不會狂連", 2 <= cn[0] <= 3, cn[0]); lk.shutdown()
    lk = iv4.Iv4Link(lambda: {"ip": "127.0.0.1", "port": IV_P}, lambda m, *a: ev.append(m)); lk._first_read = lambda c: None; lk._poll = lambda c: (_ for _ in ()).throw(OSError("斷線")); ev.clear(); lk.set_connected(True); time.sleep(5); n = sum("通訊失敗" in x for x in ev); ck("Q01", "IV4 通訊一直中斷：2 秒才重連一次，不會狂連", 2 <= n <= 3, ev[:4]); lk.shutdown()
    class Sk:
        def __init__(s): s.n = 0
        def recv(s, n): s.n += 1; return b"" if s.n > 2 else (b"RT,1,OK\r" if s.n == 1 else b"VI,IV4,1\r")
        def sendall(s, b): pass
        def close(s): pass
        def settimeout(s, t): pass
    c = iv4.Iv4Client("x"); c.sock = Sk(); c.read_pending = lambda: None; X = []; c.on_extra = X.append; c.buf = b""; eq("Q01 F05", "指令回應前先收到判定：判定收下、指令照樣拿到回應", (c.cmd("VI"), len(X)), (["IV4", "1"], 1))

def w_three():
    """糊面學習、FTP、機台異常、讀取範圍、報告曲線、照片對位的計算"""
    import sheetmap, ftpserver, shifts; ev = []
    F = flap.FlapLearner(tempfile.mkdtemp() + "/f.json", lambda m, *a: ev.append(m)); ev.clear(); out = [F.feed(v, i, "A", 10.0) for i, v in enumerate([0, 350, 351, 350, 349, 350])]; ck("R06", "量到穩定就學好並寫事件", F.ref == 350.0 and ev[-1:] == ["糊面長度學好了：350.0 mm"], (F.ref, ev, out)); o1 = [F.feed(400, 10 + i, "A", 10.0) for i in range(8)]; eq("R06", "長度變了：只提醒一次", sum(x is not None for x in o1), 1); [F.feed(350, 30 + i, "A", 10.0) for i in range(8)]; o2 = [F.feed(400, 50 + i, "A", 10.0) for i in range(8)]; eq("R06", "回到正常後又變：再提醒", sum(x is not None for x in o2), 1)
    H = types.SimpleNamespace; fh = ftpserver._Handler.__new__(ftpserver._Handler); rp = []; fh.reply = rp.append; fh.srv = H(cfg=H(passive_host=None), bind_host="127.0.0.1", on_event=lambda m: 0, on_file=lambda *a: G_.append(a)); G_ = []; fh.connection = H(getsockname=lambda: ("127.0.0.1", 21)); fh.client_address = ("127.0.0.1", 9); fh.pasv = None; fh.active = None; fh.cwd = "/"; fh._open_pasv(True); eq("F01", "資料埠只開在指定的網卡", fh.pasv.getsockname()[0], "127.0.0.1"); fh._close_pasv()
    for _ in range(2): D_ = [b"x", b""]; fh._data_conn = lambda: H(recv=lambda n: D_.pop(0), close=lambda: 0, settimeout=lambda t: 0); fh._store("STOU", ""); time.sleep(.005)
    ck("F01", "沒給檔名的上傳：每張檔名都不同，不會蓋掉", len({str(g[0]) for g in G_}) == 2, G_)
    M = machalarm.MachineAlarms(lambda: {}, tempfile.mkdtemp(), lambda *a: 0); M.day = "2020-01-01"; M.history = [{"end": None, "n": 1}, {"end": "2020-01-01 09:00:00", "n": 2}]; M._roll(DT(2020, 1, 2)); eq("J06", "過了半夜：昨天已解除的不列，還沒解除的留著", ([x["n"] for x in M.history], M.day), ([1], "2020-01-02")); M.history.append({"end": "2020-01-02 01:00:00", "n": 3}); M._roll(DT(2020, 1, 2)); eq("J06", "同一天的不會被清掉", [x["n"] for x in M.history], [1, 3])
    bk = plcnet.PlcBook(plcnet.default_plcs()); lim, gap = plcnet.block_limits("slmp", False); pt = [bk.point("aoi:D%d" % x, "int16", "x") for x in range(0, lim + 40, 10)]; bl = bk.plan(pt)["aoi"]; ck("B20", "連續很長的範圍：切成每次不超過上限，而且沒有漏", len(bl) == 2 and all(n <= lim for _, _, n in bl) and all(any(s_ <= x < s_ + n for _, s_, n in bl) for x in range(0, lim + 40, 10)), bl)
    bk2 = [bk.point("aoi:D%d" % x, "int16", "x") for x in range(5000, 5000 + lim - 10, 10)]; eq("B20", "位址很大也一樣：範圍夠短就一次讀完", len(bk.plan(bk2)["aoi"]), 1)
    v = report._svg_line([[(0, 0), (5, 50), (10, 100)]]); import re; pl = [tuple(map(float, x.split(","))) for x in re.search(r"points='([^']+)'", v).group(1).split()]; ck("K02", "報告曲線：時間由左到右、數值大的在上面、都在圖框裡", pl[0][0] < pl[1][0] < pl[2][0] and pl[0][1] > pl[1][1] > pl[2][1] and abs(pl[1][0] - (pl[0][0] + pl[2][0]) / 2) < .2 and pl[0][0] >= 30, pl)
    for bh, s_, wn in ((12, 6, 6), (18, 6, 12), (13, 6, 6), (11, 6, 0)):
        q = sheetmap.ShotMapper(lambda m: 0); L_ = []; q._lost = lambda n_, t: L_.append(n_); q.k = 1000; q.shots.append(s_); q.sure = True; [q.long.append(bh) for _ in range(q.long.maxlen)]; q.prev = None; q._estimate_k(501, (1000 - bh + 500) % sheetmap.MOD, 500); eq("F07", "一直落後 %d 張照片、一張紙拍 %d 張：修正 %d 張（整張整張修，留一張）" % (bh, s_, wn), sum(L_), wn)
    sh = core.default_config()["shift"]; sh["list"][0]["end"] = "25:00"; ck("H04", "下班時間打錯會擋", any("第 1 班時間" in x for x in shifts.check_cfg(sh, {})), shifts.check_cfg(sh, {}))

def w_name():
    """名稱很長時的檔名：Windows 整個路徑 260 字以內，內容照樣寫完整名稱"""
    import aoi as A_; J = A_.join_name; L = ["很長的客戶名稱股份有限公司" * 3 + "甲", "很長的廠名第二廠區" * 4 + "南北東西", "V-2026-很長的版號-" * 3, "一號機"]
    eq("C03 F03", "一般名稱不動、特殊字元換掉、空的略過", (J(["甲公司", "一廠", "V001", "一號機"]), J(["A/B", "", None, "x:y"])), ("甲公司_一廠_V001_一號機", "A_B_x_y")); j = J(L); eq("C03 F03", "太長：縮到 70 字，四段都還在，短的不縮", (len(j), j.count("_"), j.endswith("_一號機")), (70, 3, True)); eq("C03", "剛好 70 字不縮、71 字縮 1 個", (J(["a" * 34, "b" * 35]), len(J(["a" * 35, "b" * 35]))), ("a" * 34 + "_" + "b" * 35, 70))
    e = engine(conn=True); wait(lambda: e.state == "已連線"); e.orders.quick(*L[:3]); e.press_toggle("start_btn"); ok = wait(lambda: e.rec_rows > 1, 6); n = e.rec_name; e.press_toggle("stop_btn"); wait(lambda: not e.collecting, 5); p = os.path.join(e.output_dir(), n or "x")
    R = list(csv.reader(open(p, encoding="utf-8-sig"))) if n else []; ck("C03 C02", "客戶、廠、版號都很長：記錄得到，內容是完整名稱", ok and len(n) <= 95 and R[1][1:4] == L[:3], (n, R[1][1:4] if R else "")); f = [x for x in e.list_files() if x["name"] == n][0]; eq("C15", "清單帶完整的客戶、廠、版號（給篩選用）", f["order"], L[:3])
    open(os.path.join(e.output_dir(), "x" * 80 + ".csv"), "w").write("a,b\n1,2\n"); open(os.path.join(e.output_dir(), "y" * 80 + ".csv"), "w").close(); eq("C15", "別的 CSV、空檔不會出錯", [x["order"] for x in e.list_files() if x["name"][0] in "xy"], [None, None])
    b = e.aoi.start_batch("測試"); e.aoi.on_mapped({"no": 1, "flags": 0, "why": None, "results": [{"judge": "NG", "tools": {}, "values": [], "no": 1}]}); e.aoi.on_file("x/" + "IV4_00001_003_NG_20261231_165006.jpg", b"1"); d = os.path.join(e.aoi.root(), b); ph = [x for x in os.listdir(d) if x.endswith(".jpg")]; rp = e.make_report(b); rp = rp if isinstance(rp, str) else e.last_report
    mx = max(len(os.path.join("C:\\AOI生產優化系統\\資料\\AOI影像", b, x)) for x in ph); rl = len("C:\\AOI生產優化系統\\資料\\" + os.path.relpath(rp, e.base)) + 4; ck("F03 K02", "照片、報告的完整路徑在 Windows 260 字以內", len(ph) == 1 and mx < 200 and rl < 240 and os.path.exists(rp), (b, ph, mx, rl)); stop(e)

def w_miss():
    """改壞測試第 4 批沒抓到的地方"""
    e = engine(conn=False); a = e.aoi; a.cache.clear(); a.cache_bytes = 0; [a._cache_put("p%d" % i, b"x" * 25 * 1024 * 1024) for i in range(3)]; eq("F20", "照片快取超過 60 MB：丟掉最舊的，記憶體不會一直長", (list(a.cache), a.cache_bytes), (["p1", "p2"], 50 * 1024 * 1024)); a._cache_put("大", b"x" * 61 * 1024 * 1024); eq("F20", "一張就超過 60 MB：至少留最新這張", list(a.cache), ["大"])
    wr = []; P_ = {"type": "uint16", "decimals": 2, "plc": "aoi", "space": "D", "addr": 420, "device": "D420", "wo": "low_first"}; ol, ow = e.cc.lsgain, e._write_value; e.cc.lsgain = P_; e._write_value = lambda p, v: wr.append((p["device"], v)); od = e.data
    try: e.lsgain_write(1.05)
    except Exception as x: wr.append(repr(x))
    e.cc.lsgain, e._write_value = ol, ow; eq("R04", "線速度校正係數用整數軟元件、2 位小數：1.05 寫進 PLC 是 105", wr[:1], [("D420", 105)])
    e.want_connected = False; n = len(e.events); ck("B14", "離線時按按鈕：不寫，並寫事件說明", e._queue(("x",)) is False and has(e, "離線中，無法寫入 PLC"), evs(e)[-2:])
    f = os.path.join(e.output_dir(), "舊.csv"); os.makedirs(e.output_dir(), exist_ok=True); open(f, "w").write("1"); eq("P04", "改名沒打副檔名：回報實際的新檔名", e.fm.rename("rec", "舊.csv", "新"), "新.csv")
    import main as M_; api = M_.Api(e); api._dialog = lambda *a_, **k: os.path.join(e.base, "NG另存"); e.aoi.ng_csv_bytes = lambda x: (b"a", "批"); eq("F17", "視窗匯出 NG 分析：回報存到哪裡", api.save_ng_csv(""), os.path.join(e.base, "NG另存.csv")); stop(e)

def w_trace():
    """固定劇本，每一步跟標準答案比（標準答案逐項看過才存）；糊箱機另外用隨機模擬對真正的答案"""
    import importlib.util, random
    sp = importlib.util.spec_from_file_location("play", os.path.join(HERE, "劇本.py")); t = importlib.util.module_from_spec(sp); sp.loader.exec_module(t); G_ = json.load(open(os.path.join(HERE, "標準答案.json"), encoding="utf-8")); N_ = lambda x: json.loads(json.dumps(x, ensure_ascii=False))
    a = N_(t.smap()); b = N_(t.srej())
    for k, v in G_["對位"].items(): d = [i for i, (x, y) in enumerate(zip(v, a[k])) if x != y]; ck("F05 F07", "照片對位：%s（%d 步）" % (k, len(v)), v == a[k], "每一步都一樣" if v == a[k] else "第 %s 步：應為 %s，實際 %s" % (d[:1], v[d[0]] if d else "", a[k][d[0]] if d else ""))
    for x, y in zip(G_["剔除"], b["剔除"]): ck("G04 G05", "剔除：" + x[0], x == y, "一樣" if x == y else y)
    e = engine(conn=False); L_ = web(e); L_.login(*VENDOR); import urllib.parse as U_; h0 = U_.unquote(L_.raw("GET", "/api/reject/csv")[2]["Content-Disposition"]); e.aoi.start_batch("甲"); bn = e.aoi.batch["name"]; wait(lambda: e.rejector.batch == bn, 4); s_, d_, h1 = L_.raw("GET", "/api/reject/csv"); ck("G10", "匯出剔除紀錄：檔名帶資料夾名稱，還沒開始檢查也能匯出", "剔除紀錄_AOI.csv" in h0 and s_ == 200 and "剔除紀錄_%s.csv" % bn in U_.unquote(h1["Content-Disposition"]), (h0, h1["Content-Disposition"])); stop(e)
    ck("G08", "捆的統計從什麼時候開始", str(reject.RejectTracker(lambda: {}, lambda: {}, lambda *a: 0).snapshot()["since"]).startswith(time.strftime("%Y-%m-%d ")), "")
    import sheetmap; m = sheetmap.ShotMapper(lambda m: 0); m.on_result({"no": 5, "judge": "OK"}); eq("F07", "一開程式機台就是停止檢查狀態：不會當掉", m.on_plc([0] * sheetmap.WORDS, 5, True), [])
    for x, y in zip(G_["糊面學習"], b["糊面學習"]): ck("R06", "糊面學習：" + x[0], x == y, "一樣" if x == y else y)
    def sim(seed, size, road, poll, force=.0, start=0, n=3000):
        R = random.Random(seed); cl = []; t = reject.RejectTracker(lambda: {"consec_ng": 0, "rate_pct": 100}, lambda: {}, lambda *a: 0, linked=lambda: True, on_close=cl.append); on = []; cnt = start; tot = 1; truth = []; cur = [None] * start; nxt = 0; t.on_glue(size, cnt, tot, 0)
        for step in range(n):
            ng = R.random() < .06; t.on_sheet(step + 1, ng); on.append((step + 1, ng))
            if len(on) > road:
                cur.append(on.pop(0)); cnt += 1
                if cnt >= size: truth.append((tot, "滿捆", len(cur), [(i + 1, q[0]) for i, q in enumerate(cur) if q and q[1]])); cur = []; cnt = 0; tot += 1
            if step >= nxt: t.on_glue(size, cnt, tot, 0); nxt = step + R.randint(1, poll)
        got = [(r["no"], r["end"], r["count"], [(z["at"], z["seq"]) for z in r["ng_at"]]) for r in cl]; return len(got), sum(x != y for x, y in zip(got, truth)), len(truth) - len(got)
    for size, road, poll, start in ((20, 6, 1, 0), (20, 6, 4, 0), (50, 6, 8, 0), (10, 9, 4, 0), (20, 6, 4, 7), (25, 0, 5, 24)):
        r = [sim(s, size, road, poll, start=start) for s in range(5)]; ck("G04 G05", "模擬 1.5 萬張：每捆 %d 張、路上 %d 張、每次讀隔 1～%d 張、從第 %d 張開始：捆號、張數、NG 第幾張全對" % (size, road, poll, start), all(x[0] > 50 and not x[1] and x[2] <= 1 for x in r), r)

ONLY = [x for x in os.environ.get("ONLY", "").split(",") if x]
for f in (w_aoi, w_auth, w_core, w_files, w_misc, w_two, w_three, w_name, w_miss, w_trace):
    if not ONLY or f.__name__ in ONLY: section(f)
sys.stdout.flush(); os._exit(done())
