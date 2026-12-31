# -*- coding: utf-8 -*-
"""照片對位（跑真的 PLC 程式 PLC程式模擬_plcsim，300 張／組）、主程式開關、斷線"""
import random, types, struct
from fenv import *
import sheetmap, plcnet, main as main_mod, server as server_mod
P = os.path.abspath(os.path.join(HERE, "..", "..", "PLC")); src = open(P + "/PLC程式模擬_plcsim.py", encoding="utf-8").read().replace("t - P.snap[-1][0] >= 500", "t - P.snap[-1][0] >= 10"); ns = {"__name__": "s", "__file__": P + "/x.py"}; exec(compile(src, "s", "exec"), ns); _c = {}
def link(lat, per=1000, drop=(), late=None, still_end=False, **kw):
    """lat＝IV4 判定延遲 ms、per＝讀 PLC 週期、drop＝第幾個觸發沒到 IV4、late＝機台已經跑到第幾 ms 才開程式"""
    k = repr(sorted(kw.items())); p = _c.get(k) or _c.setdefault(k, ns["run"](P, **kw)); rnd = random.Random(3); clk = [0.0]; ev = []; m = sheetmap.ShotMapper(ev.append, clock=lambda: clk[0] / 1000); out = []
    if late is None: m.on_result({"no": 6999, "judge": "OK", "tools": {}}); m.on_plc([0] * 136, 6999); m.on_plc([0] * 136, 6999)
    sn = p.snap + [(p.snap[-1][0] + 100 * (i + 1), p.D[1100:1236]) for i in range(80)]; nxt = 0; n = 7000; arr = []; i = 0
    for j, s in enumerate(p.stime):
        if j not in drop: arr.append((s + lat + rnd.uniform(0, 3), n, j)); n += 1
    for t, b in sn:
        while i < len(arr) and arr[i][0] <= t:
            clk[0] = arr[i][0]
            if late is None or t >= late: m.on_result({"no": arr[i][1], "judge": "OK", "tools": {}, "j": arr[i][2]})
            i += 1
        clk[0] = t
        if t >= nxt and (late is None or t >= late): nxt = t + per * rnd.uniform(.98, 1.02); out += m.on_plc(b, m.snap(), still_end and t > p.stime[-1])
    want = []; k = 0
    for r in p.recs: want.append(list(range(k, k + r[2]))); k += r[2]
    return len(out), sum(1 for x in out if x["why"]), sum(1 for i, x in enumerate(out) if not x["why"] and [r["j"] for r in x["results"]] != want[i + len(want) - len(out)]), [e for e in ev if "已對位" not in e or "停止" in e]
def kw(fl, spm=400.): return dict(sheets=300, flap=fl, gset=fl, spm=spm)

def h_map():
    for fl in (120., 350., 600., 900.):
        for spm in (100., 250., 400.):
            r = [link(lat, per, **kw(fl, spm)) for lat in (15, 40, 100) for per in (500, 1000)]; ck("F05 F06", "糊面 %d mm、%d 張/分，判定延遲 15／40／100 ms × 讀取 0.5／1 秒，共 6 組各 300 張：沒有一張對錯、沒有誤判" % (fl, spm), all(x[0] >= 299 and not x[1] and not x[2] for x in r), [x[:3] for x in r])
    for fl, s in ((120., 3), (350., 6)):
        r = link(15, drop=range(60 * s + 1, 60 * s + 2), **kw(fl)); ck("F07", "跑到第 60 張時漏 1 次觸發（糊面 %d）：抓得到、寫事件、之後對回來" % fl, any("觸發有 1 次沒到" in e for e in r[3]) and r[2] <= 14, r)
    r = link(15, drop=range(121, 121 + 6), still_end=True, **kw(350.)); ck("F07", "剛好漏一整張：跑車中看不出來，停止檢查靜止 2 秒核對出來並提醒", any("停止檢查時核對" in e for e in r[3]), r)
    r = link(15, drop=range(121, 121 + 24), **kw(350.)); ck("F07", "一次漏 4 張紙：重新對位", any("沒到 IV4" in e for e in r[3]), r)
    for fl in (120., 350., 600.):
        r = [link(40, late=x, **kw(fl)) for x in (5000, 5050, 5333, 5400)]; ck("F05 F07", "機台已經在跑才開程式（糊面 %d）：沒有對錯張" % fl, all(not x[2] for x in r), [x[:3] for x in r])
    r = link(40, late=5000, **kw(900.)); ck("F07", "機台在跑才開程式、紙太近看不出來：全部判未檢查並提示停 2 秒", not r[2] and any("停 2 秒" in e for e in r[3]), r)

def a_main():
    """main.py：真的跑主程式，視窗用假的 pywebview 代替（真的 WebView2 視窗在 Windows 的 test_exe.py 測）"""
    w = tempfile.mkdtemp(); core.app_dir = lambda: w; os.environ["AOI_NO_AUTOCONNECT"] = "1"; c = core.default_config(); c["web"]["port"] = free(); json.dump(c, open(w + "/config.json", "w")); log = []; main_mod.message_box = lambda t, title="", error=False: log.append(t); box = {}
    class Ev(list):
        def __iadd__(s, f): s.append(f); return s
    class Win:
        def __init__(s): s.events = types.SimpleNamespace(closed=Ev()); s.dead = threading.Event()
        def destroy(s): s.dead.set()
        def create_file_dialog(s, k, **a): return box.get("ans")
    wv = types.ModuleType("webview"); wv.settings = {}
    def cw(t, url, js_api=None, **k): box.update(title=t, url=url, api=js_api, win=Win(), kw=k); return box["win"]
    def start(icon=None, **k): box["icon"] = icon; box["up"].set(); box["win"].dead.wait(20)
    wv.create_window, wv.start = cw, start; sys.modules["webview"] = wv; box["up"] = threading.Event(); rc = []; sd_ = []; os_ = core.Engine.shutdown; core.Engine.shutdown = lambda s, *a: (sd_.append(1), os_(s, *a))[1]; th = threading.Thread(target=lambda: rc.append(main_mod.main())); th.start(); ck("A02", "主程式開啟：視窗標題、網址", box["up"].wait(10) and box["title"] == core.APP_NAME and "?t=" in box["url"], (box.get("title"), box.get("url"), box["kw"])); port = int(box["url"].split(":")[2].split("/")[0]); h = Http(port); h.raw("GET", "/?t=" + box["url"].split("?t=")[1]); st = h.get("/api/state?since=0"); ck("A02", "視窗裡的網址可以用（本機身分）", st["role"] == "admin", st["role"]); ck("A02", "/index.html 也開得起來", b"</html>" in h.raw("GET", "/index.html")[1], "")
    a = box["api"]; box["ans"] = ("C:/選的資料夾",); eq("A04", "瀏覽資料夾對話框", a.browse_folder(), "C:/選的資料夾"); box["ans"] = None; eq("A04", "按取消", (a.browse_folder(), a.save_text("x.csv", "1")), (None, None)); d = os.path.join(w, "匯出"); box["ans"] = [d]; a.save_text("x.csv", "時間,值\n"); eq("A04", "另存文字：自動補 .csv、Excel 開不會亂碼", open(d + ".csv", "rb").read()[:3], b"\xef\xbb\xbf"); box["ans"] = [d + "2.csv"]; a.export_tags(json.dumps(c["tags"])); ck("A04", "另存點位表", os.path.getsize(d + "2.csv") > 20, ""); ck("A04", "開啟資料夾：回傳路徑、沒有就建立", os.path.isdir(a.open_folder()), a.open_folder())
    h.login("siong", "siongtech106"); r = h.raw("POST", "/api/quit", {}); th.join(15); eq("A05", "按結束程式：視窗關閉、程式正常結束", (r[0], rc), (200, [0])); core.Engine.shutdown = os_; ck("A05", "結束時記錄檔、連線有收尾", len(sd_) >= 1, sd_); ck("A02", "執行紀錄 logger.log 有寫", "啟動" in open(w + "/logger.log", encoding="utf-8").read(), "")
    del wv.create_window; import webbrowser; op = []; webbrowser.open = lambda u: op.append(u); rc.clear(); th = threading.Thread(target=lambda: rc.append(main_mod.main())); th.start(); wait(lambda: op and log, 10); ck("A03", "電腦沒有 WebView2：改用瀏覽器並說明", op and "WebView2" in log[-1], log); port = int(op[0].split(":")[2].split("/")[0]); h = Http(port); h.raw("GET", "/?t=" + op[0].split("?t=")[1]); h.login("siong", "siongtech106"); h.raw("POST", "/api/quit", {}); th.join(15); eq("A03 A05", "瀏覽器模式也能結束", rc, [0])
    o = server_mod.start_server; main_mod.server.start_server = lambda *a: (_ for _ in ()).throw(OSError("埠被占用")); eq("A02", "網頁埠全被占用：講清楚後結束，不會卡住", (main_mod.main(), "埠被占用" in log[-1]), (1, True)); main_mod.server.start_server = o

def s_rst():
    """瀏覽器、IV4 半途斷線：程式不能受影響"""
    os.environ.pop("AOI_NO_AUTOCONNECT", None); ft = free(); e = engine(f=lambda c: c["ftp"].update(enabled=True, port=ft)); L = web(e)
    for port, data in ((e.port, b"POST /api/login HTTP/1.1\r\nContent-Length: 500\r\n\r\n{"), (e.port, b""), (ft, b"USER iv4\r\nPASS iv4\r\nSTOR a.jpg\r\n")) * 5:
        s = socket.create_connection(("127.0.0.1", port)); s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii" if os.name != "nt" else "hh", 1, 0)); s.sendall(data) if data else None; s.close()
    time.sleep(.5); snd = sim_iv4.PhotoSender("127.0.0.1", ft, "iv4", "iv4"); ck("S07", "15 次半途斷線後，畫面和收照片都正常", L.get("/api/state?since=0").get("role"), "")
    q = os.path.join(tempfile.mkdtemp(), "檔案不是資料夾"); open(q, "w").write("x"); setc(e, lambda c: c["aoi"].update(folder=q)); A.set("M", 1, 0); time.sleep(.8); A.set("M", 1, 1); ck("F04", "照片資料夾建不起來（硬碟拔掉、路徑錯）：寫事件、程式照跑", wait(lambda: has(e, "無法建立 AOI 資料夾")) and L.get("/api/state?since=0").get("role"), (evs(e)[-3:], L.get("/api/state?since=0").get("role"))); A.set("M", 1, 0); stop(e)
    dm = core.DeviceMap(core.DEFAULT_DEVICE_MAP); r = plcnet.parse_device({"proto": "mbtcp", "model": "modbus", "use_map": True}, "D10", dm); ck("N09", "MODBUS 用三菱軟元件名稱：照分配表換成位址", r["space"] == "holding" and r["addr"] == dm.parse("D10")[3], r); raises("N09", "分配表沒有的軟元件：講清楚", lambda: plcnet.parse_device({"proto": "mbtcp", "model": "modbus", "use_map": True}, "Q9", dm))
for f in (h_map, a_main, s_rst): section(f)
sys.stdout.flush(); os._exit(done())
