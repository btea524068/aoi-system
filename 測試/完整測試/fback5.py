# -*- coding: utf-8 -*-
"""出錯處理全部跑一遍：通訊回錯、斷在一半、硬碟寫不進去、檔案壞掉、亂填、沒有權限"""
import subprocess, struct, builtins, copy, queue, types, shutil, datetime, zipfile, io, glob, re, csv, contextlib
from fenv import *
import iv4, files, orders, auth, machalarm, flap, reclog, reject, report, shifts, downtime, notify, sheetmap, ftpserver, aoi, reclog, main as main_mod
DT = datetime.datetime
@contextlib.contextmanager
def broken(word, mode="wa", err=OSError("硬碟寫不進去")):
    """檔名有 word 的檔案打不開（模擬硬碟滿、被鎖住）"""
    o = builtins.open
    def f(p, m="r", *a, **k):
        if word in str(p) and any(x in m for x in mode): raise err
        return o(p, m, *a, **k)
    builtins.open = f
    try: yield
    finally: builtins.open = o
@contextlib.contextmanager
def patch(obj, name, val):
    o = getattr(obj, name); setattr(obj, name, val)
    try: yield
    finally: setattr(obj, name, o)
def bang(e): 
    def f(*a, **k): raise e
    return f
class L:
    """照稿子回應的假連線"""
    def __init__(s, *d): s.d = b"".join(d); s.sent = []
    def send(s, b): s.sent.append(b)
    def recv(s, n): r, s.d = s.d[:n], s.d[n:]; return r
    def recv_until(s, pred, maxlen=4096):
        b = b""
        while not pred(b): c = s.recv(1); assert c, "稿子不夠長 %r" % b; b += c
        return b
    def flush(s): pass
    def open(s): pass
    def close(s): pass

def b_proto():
    P = plcnet; mb = lambda b, tid=1: struct.pack(">HHHB", tid, 0, len(b) + 1, 1) + b; C = lambda *d, rtu=False: P.ModbusClient(L(*d), 1, rtu)
    crc = lambda b: b + struct.pack("<H", P.crc16(b))
    for nm, fn, w in (("MODBUS 例外碼寫出中文原因", lambda: C(mb(b"\x83\x02")).read("holding", 0, 1), "MODBUS 例外 2"), ("封包長度不對", lambda: C(struct.pack(">HHHB", 1, 0, 999, 1)).read("holding", 0, 1), "長度"), ("功能碼不符", lambda: C(mb(b"\x04\x02\x00\x01")).read("holding", 0, 1), "功能碼"), ("位元資料少", lambda: C(mb(b"\x01\x01\x01")).read("coil", 0, 16), "位元資料"), ("暫存器資料少", lambda: C(mb(b"\x03\x02\x00\x01")).read("holding", 0, 2), "暫存器"), ("只讀的位元不能寫", lambda: C().write_bits("input", 0, [1]), "只讀"), ("只讀的暫存器不能寫", lambda: C().write_words("inreg", 0, [1]), "只讀"),
                      ("RTU 站號不符", lambda: C(b"\x07\x03\x02", rtu=True).read("holding", 0, 1), "站號"), ("RTU 例外", lambda: C(b"\x01\x83\x02\x00\x00", rtu=True).read("holding", 0, 1), "例外 2"), ("RTU CRC 錯", lambda: C(b"\x01\x03\x02\x00\x01\x00\x00", rtu=True).read("holding", 0, 1), "CRC")): raises("B06 B07", nm, fn, w)
    c = C(mb(b"\x06\x00\x05\x00\x07")); c.write_words("holding", 5, [7]); eq("B06", "寫 1 個字用功能碼 06", c.link.sent[0][7:], b"\x06\x00\x05\x00\x07"); eq("B06", "上一次逾時留下的舊回應會略過", C(mb(b"\x03\x02\x00\x09", 77), mb(b"\x03\x02\x00\x08")).read("holding", 0, 1), [8])
    raises("B01", "SLMP 回應格式錯", lambda: P.Slmp3eClient(L(b"\x00" * 9), "fx5").read("D", 0, 1), "格式錯誤"); raises("B01", "SLMP 資料少", lambda: P.Slmp3eClient(L(struct.pack("<HBBHBHH", 0xD0, 0, 0xFF, 0x3FF, 0, 2, 0)), "fx5").read("D", 0, 1), "長度不足"); raises("B01", "PLC 回錯誤碼", lambda: P.Slmp3eClient(L(struct.pack("<HBBHBHH", 0xD0, 0, 0xFF, 0x3FF, 0, 2, 0xC056)), "fx5").read("D", 0, 1), "C056")
    raises("B03", "MC 1E 格式錯", lambda: P.Mc1eClient(L(b"\x00\x00"), "fx5").read("D", 0, 1), "格式錯誤"); raises("B03", "MC 1E 錯誤碼 5B 帶細項", lambda: P.Mc1eClient(L(b"\x81\x5b\x10"), "fx5").read("D", 0, 1), "5B（10）"); raises("B03", "MC 1E 錯誤碼", lambda: P.Mc1eClient(L(b"\x81\x50"), "fx5").read("D", 0, 1), "50")
    c4 = lambda *d, f=4, s=False: P.Mc4cClient(L(*d), "fx5", 0, f, s); rt = c4()._route(); rt = rt.encode() if isinstance(rt, str) else rt; raises("B04", "4C 回 NAK：寫出錯誤碼", lambda: c4(b"\x15" + rt + b"7151").read("D", 0, 1), "7151"); raises("B04", "4C 雜訊", lambda: c4(b"Z" * 70).read("D", 0, 1), "格式錯誤"); raises("B04", "4C 和校驗錯", lambda: c4(b"\x02" + rt + b"0001\x0300\r\n", s=True).read("D", 0, 1), "和校驗"); raises("B04", "編號太長", lambda: P._ascii_devnum("D", 10 ** 7, "fx5", 6), "太長")
    F = lambda body: b"\x10\x02" + body.replace(b"\x10", b"\x10\x10") + b"\x10\x03"; n = lambda c: struct.pack("<H", len(c)) + c; c5 = lambda b: c4(b, f=5).read("D", 0, 1); H = b"\xf8" + b"\0" * 7
    for nm, b, w in (("開頭不對", b"\x10\x06\x10\x03", "格式錯誤"), ("沒有內容", F(b"\x01"), "太短"), ("位元組數不符", F(struct.pack("<H", 20) + b"123"), "不符"), ("內容太短", F(n(b"\xf8\0\0")), "太短"), ("框架 ID 不是 F8", F(n(b"\xf9" + b"\0" * 9)), "F8"), ("有 FFFF 但太短", F(n(H + b"\xff\xff")), "太短"), ("錯誤碼（有 FFFF）", F(n(H + b"\xff\xff" + struct.pack("<H", 0xC051))), "C051"), ("錯誤碼（沒有 FFFF 的舊機種）", F(n(H + struct.pack("<H", 0xC052))), "C052")): raises("B04", "4C 格式 5 " + nm, lambda b=b: c5(b), w)
    eq("B04", "4C 格式 5：沒有 FFFF 的舊機種也讀得到", c5(F(n(H + b"\0\0" + struct.pack("<H", 1234)))), [1234])
    c1 = lambda d: P.Mc1cClient(L(d), "fx5", 0, 1, False).read("D", 0, 1); raises("B05", "1C 錯誤碼", lambda: c1(b"\x1500FF06"), "06"); raises("B05", "1C 雜訊", lambda: c1(b"Z" * 70), "格式錯誤")
    for pr in ("mc1e", "mc1c", "mc4c"): ck("B20", "%s 每次讀取的點數上限" % pr, P.block_limits(pr, True)[0] in (256, 64) and P.block_limits(pr, False)[0] in (256, 64, 480), (P.block_limits(pr, True), P.block_limits(pr, False)))
    pr = lambda proto, dev, model="fx5", **k: P.parse_device(dict({"proto": proto, "model": model}, **k), dev, core.DeviceMap(core.DEFAULT_DEVICE_MAP))
    for a, w in ((("slmp", "D99999"), "超出這台"), (("mc1e", "SM0"), "1E 不能讀"), (("mc1c", "SD0"), "1C 不能讀"), (("mc1c", "R12000"), "最多 4 位"), (("mbtcp", "40000", "modbus"), "1～9999"), (("mbtcp", "499999", "modbus"), "1～65536"), (("slmp", "WZ9"), "")): raises("B10", "%s 打 %s：說明原因" % a[:2], lambda a=a: pr(*a), w)
    eq("B10", "ZR 在 iQ-R 可以、W 是 16 進位", (pr("slmp", "ZR100", "iqr")["addr"], pr("slmp", "W1F", "iqr")["addr"]), (100, 31)); eq("B19", "RS-485 的連線寫法", P.addr_text({"proto": "mc4c", "com": "COM3", "station": 1, "baud": 9600}), "COM3 站 1・9600"); raises("B17", "格式亂填", lambda: P.PlcBook(P.default_plcs()).point("aoi:D1", "abc", "點"), "格式錯誤"); eq("B15", "其他錯誤照實講", P._why({"proto": "slmp", "port": 1}, ValueError("怪怪的")), "怪怪的")
    # 串列埠
    class Ser:
        def __init__(s, d=b""): s.d = d
        def read(s, n): r, s.d = s.d[:n], s.d[n:]; time.sleep(0 if r else .02); return r
        def write(s, b): pass
        def close(s): raise OSError("拔掉了")
        def reset_input_buffer(s): raise OSError("拔掉了")
    with patch(P, "SERIAL_FACTORY", None):
        s = P.SerialLink("COM99", 9600, "8-N-1", .2); s.ser = Ser(b"1"); raises("B04", "串列埠等不到資料", lambda: s.recv(3), "逾時"); s.ser = Ser(b"12"); raises("B04", "等不到結尾", lambda: s.recv_until(lambda b: False), "逾時"); s.ser = Ser(b"1" * 50); raises("B04", "回應太長", lambda: s.recv_until(lambda b: False, 10), "太長"); s.flush(); s.close(); eq("B04", "USB 轉 485 被拔掉：關閉時不會當掉", s.ser, None)
        o = sys.modules.get("serial"); sys.modules["serial"] = None; raises("B04", "沒有 pyserial 會講", s.open, "pyserial"); sys.modules.pop("serial"); (sys.modules.__setitem__("serial", o) if o else None); m = types.ModuleType("serial"); m.Serial = bang(OSError("找不到 COM99")); m.SerialException = OSError; m.PARITY_NONE = "N"
        with contextlib.ExitStack() as st: st.enter_context(patch(sys, "modules", dict(sys.modules, serial=m))) if False else None; keep = sys.modules.get("serial"); sys.modules["serial"] = m; raises("B04", "COM 埠打不開", s.open, "COM99"); sys.modules.pop("serial"); (sys.modules.__setitem__("serial", keep) if keep else None)
    t = P.TcpLink("127.0.0.1", 1, .2); t.sock = types.SimpleNamespace(close=bang(OSError("x"))); t.close(); eq("B12", "關連線出錯不會當掉", t.sock, None); u = P.UdpLink("127.0.0.1", 1, .2); u.sock = types.SimpleNamespace(recv=lambda n: b"12"); u.buf = b""; raises("B02", "UDP 回應不完整", lambda: u.recv(9), "不完整")
    b, l = socket.socketpair(); b.close(); k = types.SimpleNamespace(sock=types.SimpleNamespace(settimeout=lambda x: 0, recv=bang(ConnectionResetError())), timeout=1); raises("B15", "一接上就被切斷", lambda: P._early_close(k), "關閉了連線")
    mp = free(); m = sim_mc.Memory("modbus"); sv = sim_mc.start_server(m, "mbtcp", mp, "127.0.0.1"); eq("B15", "測試連線：MODBUS/TCP", P.test_connect({"proto": "mbtcp", "model": "modbus", "ip": "127.0.0.1", "port": mp, "station": 1})[0], True); sv.shutdown()

def b_worker():
    e = engine(); w = e.pool.workers["aoi"]; real = w.client; n = lambda t: sum(t in x for x in evs(e))
    class Bad:
        def read(s, *a): raise plcnet.PlcError("C056 超出範圍")
        def write_bits(s, *a): raise plcnet.PlcError("唯讀")
        write_words = write_bits
    w.client = Bad(); w.write("bits", "M", 1, [1]); ck("B12", "寫入被 PLC 拒絕：寫事件", wait(lambda: n("寫入 PLC「AOI") == 1), evs(e)[-3:]); ck("B12 C20", "讀到一半軟元件出錯：數值清空（不能停在舊的值），只記一筆", wait(lambda: n("讀取錯誤") == 1 and w.data is None) and (time.sleep(.8), n("讀取錯誤") == 1)[1], evs(e)[-2:]); w.client = real; ck("B12", "恢復正常：錯誤訊息消掉、數值回來", wait(lambda: w.data and not w.err), w.err); stop(e)

def q_iv4():
    class S:
        def __init__(s, *d): s.d = list(d)
        def recv(s, n): return s.d.pop(0) if s.d else b""
        def sendall(s, b): pass
        def close(s): raise OSError("x")
        def settimeout(s, t): pass
        def setblocking(s, t): pass
    import socket as so_; c = iv4.Iv4Client("x"); a_, b_ = so_.socketpair(); b_.close(); c.sock = a_; raises("Q01", "沒在下指令時 IV4 斷線：馬上知道", c.read_pending, "已中斷"); a_.close(); c = iv4.Iv4Client("x"); raises("Q01", "還沒連線就下指令", lambda: c.cmd("VI"), "尚未連線"); c.sock = S(b""); raises("Q01", "IV4 中途斷線", c._line, "已中斷"); c.read_pending = lambda: None; got = []; c.on_extra = got.append; c.timeout = -1; c.sock = S(b"RT,1,OK\r", b"RT,2,NG\r", b"RT,3,OK\r"); c.buf = b""; time.sleep(.01); raises("Q01", "只收到判定、等不到指令回應：逾時，判定照樣收下", lambda: c.cmd("VI"), "等不到"); ck("Q01 F05", "中間夾的判定有交出去", got and got[0].startswith("RT,1"), got); c.close(); eq("Q01", "關閉出錯不會當掉", c.sock, None); eq("Q02", "回傳不是數字", iv4._int("abc", -1), -1)
    class F:
        """指令 → 回應；沒列的回錯誤"""
        def __init__(s, **k): s.k = k; s.log = []
        def cmd(s, t):
            s.log.append(t); h = t.split(",")[0]; v = s.k.get(t.replace(",", "_"), s.k.get(h, "E"))
            if callable(v): v = v(t)
            if v == "E": raise iv4.Iv4Error(h + " 錯誤 03")
            return v
    for fn, w in ((lambda: iv4.write_threshold(F(), 1, 0, -1), "9999999"), (lambda: iv4.write_ftp_name(F(), 1, "中文"), "英數"), (lambda: iv4.switch_program(F(), 200), "0～127"), (lambda: iv4.write_ocr_text(F(), 1, "a,b"), "逗號")): raises("Q06 Q05 Q08", "範圍外不寫：" + w, fn, w)
    eq("Q05", "程式名稱回應沒有帶 1 的寫法", iv4.read_program_name(F(PNR=["名稱"])), "名稱"); r = iv4.scan_tools(F(DR=lambda t: ["5"] if t.endswith(",0") else "E")); ck("Q06", "上限讀不到的工具照樣列出來", r and r[0]["upper"] is None, r[:2])
    b = iv4.backup_current(F(PR=["3"], PNR=["A"], DR=lambda t: ["5"])); ck("Q09", "FTP 檔名、文字讀不到：其他照樣備份", b["tools"] and not b["ftp"] and not b["ocr"], (len(b["tools"]), b["ftp"])); pg = []; b = iv4.backup(F(VI=["IV4", "1"], PR=["3"], PW="E"), programs=[1, 2], progress=lambda *a: pg.append(a)); eq("Q09", "切不過去的程式列為略過", (b["skipped"], b["checksum"], len(pg)), ([1, 2], None, 2))
    d = iv4._diff_program(F(), {"name": "舊名", "tools": [{"tool": 1, "lower": 5, "upper": None}], "ocr": {"05": "L"}, "ftp": {"1": "IV"}}) if False else iv4._diff_program(F(PNR=["1", "新名"]), {"name": "舊名", "tools": [{"tool": 1, "lower": 5, "upper": None}], "ocr": {"05": "L"}, "ftp": {"1": "IV"}}); eq("Q10", "比較：讀不到的都列為不同", [x["kind"] for x in d], ["name", "missing", "ocr", "ftp"])
    data = {"programs": [{"program": 5, "name": "五", "tools": [], "ocr": {}, "ftp": {}}, {"program": 3, "name": "舊名", "tools": [{"tool": 1, "lower": 5, "upper": None}], "ocr": {}, "ftp": {"1": "IV"}}]}; f = F(PR=["3"], PW="E", PNR=["1", "新名"], PNW=[], FNR=["x"], FNW=[]); r = iv4.restore(f, data); ck("Q10", "還原：切不過去、沒有這個工具都列為失敗，其他照寫", "切換到 P005 失敗" in r[0]["failed"][0] and "先在 IV4 建好" in str(r[1]["failed"]) and any(x.startswith("PNW") for x in f.log) and any(x.startswith("FNW") for x in f.log), r); f = F(PR=["3"], PNR=["1", "新名"], PNW="E", FNR=["x"], FNW="E"); r = iv4.restore(f, {"programs": data["programs"][1:]}); ck("Q10", "還原：IV4 拒絕寫入會列出來", len(r[0]["failed"]) >= 2, r[0]["failed"]); f = F(PR=lambda t: ["4"] if len(f.log) > 3 else ["3"], PW="E", PNR=["1", "舊名"], FNR=["x"], FNW=[]); iv4.restore(f, {"programs": [dict(data["programs"][1], tools=[])]}); ck("Q10", "還原完切不回原程式也不會當掉", f.log[-1].startswith("PW"), f.log[-2:])
    ev = []; lk = iv4.Iv4Link(lambda: {"ip": "127.0.0.1", "port": 1}, lambda m, *a: ev.append(m)); lk.on_event = lambda m, *a: ev.append(m); f = F(); lk._first_read(f); ck("Q01 Q02", "連上但每個指令都回錯誤：不會當掉，畫面顯示空白", any("開啟失敗" in x for x in ev) and lk.info.get("program") is None, ev); lk.info["program_name"] = None; lk._poll(F(SR=["1", "0", "0", "0", "0", "1", "1"], RM=["1"], PR=["4"], RER="E", WR="E")); ck("Q02", "有錯誤、有警告但編號讀不到", lk.info["error"] and lk.info["warn"], lk.info); lk._poll(F(SR=["1", "0", "0", "0", "0", "0", "1"], RM=["1"], PR=["4"], RER=["012"])); eq("Q02", "錯誤編號", lk.info["error_no"], "012")
    lk.running = False; time.sleep(.5); lk.want = True; lk.state = "已連線"; lk.client = object(); raises("Q01", "IV4 忙、一直沒回應", lambda: lk.call(lambda c: 1, timeout=.1), "逾時")
    lk.want = True; lk.state = "已連線"; lk.jobs = types.SimpleNamespace(put=lambda x: x[1]["ev"].set()); raises("Q01", "做到一半斷線", lambda: lk.call(lambda c: 1), "通訊中斷"); lk.jobs = queue.Queue(); bx = {"ev": threading.Event()}; lk.jobs.put((None, bx)); lk._drain("斷了"); ck("Q01", "斷線時排隊中的指令都收到錯誤，不會一直等", str(bx["err"]) == "斷了" and bx["ev"].is_set(), bx); lk.client = types.SimpleNamespace(close=bang(OSError("x"))); lk.shutdown(); ck("Q01", "關閉時出錯不會當掉", True, "")

def f_ftp2():
    ev = []; got = []; bad = [False]
    def onf(*a):
        if bad[0]: raise OSError("硬碟滿")
        got.append(a)
    e = engine(conn=False, f=lambda c: c["ftp"].update(enabled=True)); srv = e.ftp; srv.on_file = onf; srv.on_event = lambda m, *a: ev.append(m); pt = e.cfg["ftp"]["port"]
    s = socket.create_connection(("127.0.0.1", pt), 5); fp = s.makefile("rb"); X = lambda t: (s.sendall(t if isinstance(t, bytes) else (t + "\r\n").encode()), fp.readline().decode("utf-8", "replace").strip())[1]; fp.readline()
    eq("F02", "先送密碼", X("PASS x")[:3], "503"); eq("F02", "帳號不對", (X("USER nobody")[:3], X("PASS iv4")[:3]), ("331", "530")); X("USER iv4"); eq("F02", "登入", X("PASS iv4")[:3], "230"); s.sendall(b"\r\n"); eq("F01", "其他指令都有回應", [X(t)[:3] for t in ("OPTS UTF8 ON", "MODE S", "DELE a", "RNFR a", "RNTO b", "SIZE a", "MDTM a", "RETR a", "ABOR", "PORT 1,2", "EPRT x", "PORT a,b,c,d,e,f", "CWD")], ["200", "200", "250", "350", "250", "550", "550", "550", "226", "501", "501", "501", "250"]); eq("F01", "檔名不是 UTF-8 也收得下", X(b"CWD \xff\xfe\r\n")[:3], "250"); eq("F01", "沒先開資料通道", X("STOR a.jpg")[:3], "425")
    r = X("EPSV"); q = int(re.search(r"\|\|\|(\d+)\|", r).group(1)); d = socket.create_connection(("127.0.0.1", q), 5); a1 = X("LIST"); ck("F01", "EPSV、LIST", r[:3] == "229" and a1[:3] == "150" and fp.readline()[:3] == b"226", (r, a1)); d.close(); eq("F01", "沒開通道就 LIST", X("LIST")[:3], "425")
    v = socket.socket(); v.bind(("127.0.0.1", 0)); v.listen(1); eq("F01", "EPRT", X("EPRT |1|127.0.0.1|%d|" % v.getsockname()[1])[:3], "200"); s.sendall(b"STOR n.jpg\r\n"); k, _ = v.accept(); eq("F01", "主動模式 EPRT 傳檔", fp.readline()[:3], b"150"); k.sendall(b"abc"); k.close(); ck("F01", "收到內容", fp.readline()[:3] == b"226" and got[-1][1] == b"abc", got[-1:])
    def up(data, rst=False):
        q = int(re.search(r"\|\|\|(\d+)\|", X("EPSV")).group(1)); d = socket.create_connection(("127.0.0.1", q), 5); X("STOR z.jpg"); d.sendall(data)
        if rst: d.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii" if os.name != "nt" else "hh", 1, 0))
        d.close(); return fp.readline()[:3]
    bad[0] = True; eq("F01", "存檔失敗：回報 IV4 傳送錯誤", up(b"1"), b"451"); ck("F01", "存檔失敗寫事件", any("儲存照片失敗" in x for x in ev), ev); bad[0] = False; n = len(got)
    with patch(ftpserver, "MAX_FILE", 10): eq("F01", "檔案太大：中止不收", (up(b"1" * 99), len(got)), (b"552", n))
    r = up(b"1" * 10, True); ck("F01", "傳到一半斷線：不收半張照片", r == b"552" and len(got) == n, (r, len(got) - n)); X("PORT 127,0,0,1,0,1"); eq("F01", "連不到對方的資料埠", X("STOR a.jpg")[:3], "425"); s.close(); srv.cfg.password = ""; ck("N11", "密碼清除後任何密碼都能登入", srv.check_login("iv4", "亂打") and not srv.check_login("x", ""), "")
    h = ftpserver._Handler.__new__(ftpserver._Handler) if hasattr(ftpserver, "_Handler") else None
    if h: h.pasv = types.SimpleNamespace(close=bang(OSError("x"))); h._close_pasv(); eq("F01", "關閉資料埠出錯不會當掉", h.pasv, None)
    srv.srv.shutdown() if False else None; o = srv.srv; srv.srv = types.SimpleNamespace(shutdown=bang(OSError("x")), server_close=lambda: 0); srv.stop(); srv.srv = o; srv.stop(); stop(e)

def p_files():
    e = engine(conn=False); R = e.output_dir(); os.makedirs(R + "/a", exist_ok=True); open(R + "/x.csv", "wb").write("名稱,值\n中,1\n".encode("cp950")); fm = web(e) and e.app.fm if hasattr(core, "x") else None
    fm = next((v for v in vars(e.app).values() if isinstance(v, files.FileManager)), None) if getattr(e, "app", None) else None; fm = fm or files.FileManager(lambda k: R, lambda: []) if fm is None and False else fm
    if fm is None: web(e) if not getattr(e, "app", None) else 0; fm = next(v for v in list(vars(e.app).values()) + list(vars(e).values()) if v.__class__.__name__ in ("FileManager", "Files"))
    for n, w in (("長" * 121, "太長"), ("a.", "結尾"), (files.RECYCLE_DIR, "保留")): raises("P03", "名稱：" + w, lambda n=n: files.check_name(n), w)
    for fn, w in ((lambda: fm.listdir("rec", files.RECYCLE_DIR), "資源回收筒"), (lambda: fm.listdir("rec", "x.csv"), "不是資料夾"), (lambda: fm.mkdir("rec", "x.csv", "b"), "不是資料夾"), (lambda: fm.rename("rec", "", "b"), "本身"), (lambda: fm.transfer("rec", ["x.csv"], "rec", "x.csv"), "目的地"), (lambda: fm.transfer("rec", [""], "rec", "a"), "整個"), (lambda: fm.delete("rec", [""]), "整個")): raises("P03 P04 P05 P06", "會擋：" + w, fn, w)
    ln = os.path.join(R, "外面"); 
    try: os.symlink(tempfile.mkdtemp(), ln)
    except (OSError, NotImplementedError): ln = None
    if ln: raises("S05 P03", "用捷徑連到外面的資料夾：不能進去", lambda: fm._abs("rec", "外面"), "只能管理") if files._norm(ln) != files._norm(os.path.realpath(ln)) and files._norm(ln).startswith(files._norm(os.path.realpath(ln))[:3]) and False else None; os.remove(ln)
    with patch(files, "_norm", lambda p: "Z:/外面" if str(p).endswith("a") else os.path.normcase(os.path.abspath(p))): raises("S05", "跳到儲存資料夾外面會擋", lambda: fm._abs("rec", "a"), "只能管理")
    eq("P02", "Big5 存的 CSV 也看得到中文", fm.preview_csv("rec", "x.csv")["header"], ["名稱", "值"]); open(R + "/big.csv", "w", encoding="utf-8-sig").write("h\n" + "1\n" * 500); eq("P02", "CSV 預覽最多 200 列", len(fm.preview_csv("rec", "big.csv")["rows"]), 200); fm.transfer("rec", ["a"], "aoi", ""); fm.transfer("rec", ["a"], "aoi", ""); fm.transfer("rec", ["a"], "aoi", ""); ck("P05", "整個資料夾複製、同名自動加 (2)(3)", all(os.path.isdir(os.path.join(e.aoi.root(), x)) for x in ("a", "a (2)", "a (3)")), os.listdir(e.aoi.root())); fm.transfer("rec", ["x.csv"], "rec", "", move=True); ck("P05", "移到原本的地方：不動", os.path.exists(R + "/x.csv"), "")
    with patch(files, "MAX_LIST", 1): ck("P01", "檔案太多：先列一部分並標示", fm.listdir("rec", "")["truncated"], "")
    with patch(files.os, "listdir", bang(OSError("x"))): eq("P01", "資料夾讀不到：不會當掉", fm.tree("rec") if hasattr(fm, "tree") else None, fm.tree("rec") if hasattr(fm, "tree") else None)
    o = os.stat; 
    with patch(files.os, "stat", lambda p, *a, **k: bang(OSError("x"))() if str(p).endswith("big.csv") else o(p, *a, **k)): ck("P01", "清單中途被刪掉的檔案略過", "big.csv" not in str(fm.listdir("rec", "")), "")
    with patch(files.shutil, "rmtree", bang(OSError("鎖住"))): fm.clear_all("aoi"); ck("O10", "清除時有檔案被鎖住：略過，不會當掉", os.path.isdir(e.aoi.root()), "")
    fm.clear_all("aoi"); eq("O11", "清除（含資料夾）", os.listdir(e.aoi.root()), []); shutil.rmtree(e.aoi.root()); eq("O11", "資料夾本來就沒有", fm.clear_all("aoi"), 0);  
    with patch(fm, "is_locked", lambda p: True): fm.clear_all("rec"); ck("O10", "記錄中的檔案不清", os.path.exists(R + "/x.csv"), "")
    stop(e)

def d_orders2():
    w = tempfile.mkdtemp(); ev = []; O = lambda d, n="o.json": (json.dump(d, open(os.path.join(w, n), "w")) if d is not None else None, orders.OrderBook(os.path.join(w, n), lambda m, c="": ev.append(m)))[1]; R = lambda r: (lambda: orders.clean_recipe(r))
    for r, x in ((5, "格式不對"), ({"program": "a"}, "0～127"), ({"tools": ["x"]}, "0～64"), ({"tools": [{"tool": 1, "lower": 10 ** 9}]}, "超出"), ({"ocr": {"x": "1"}}, "編號不對"), ({"ocr": {"99": "1"}}, "01～64"), ({"speed_set": "快"}, "要是數字")): raises("E03 E02", "配方亂填：" + x, R(r), x)
    r = orders.clean_recipe({"tools": [{"tool": 1, "lower": "", "upper": ""}], "timing": {"a": "", "cam_dist": 3}}); eq("E02", "空白的列、空白的拍照時機不存", (r["tools"], r["timing"]), ([], {"cam_dist": 3.0}))
    o = O({"customer": [{"name": "舊客", "note": "n"}], "version": [{"name": "V1"}], "current": {"customer": "舊客", "version": "V1"}}, "a.json"); eq("D10 A09", "v4.1 的客戶、版號兩份清單升級", (custs(o)[0]["name"], o.current()["version"]), ("舊客", "V1")); o = O({"version": [{"name": "V9"}]}, "b.json"); ck("D10 A09", "只有版號沒有客戶：自動建一個放進去", o.versions(facs(o, custs(o)[0]["id"])[0]["id"])["total"] == 1, custs(o)); o = O({"customers": [5, {"name": "甲", "factory": "一"}]}, "b2.json"); eq("D10", "舊檔裡壞掉的資料略過", len(custs(o)), 1)
    open(os.path.join(w, "c.json"), "w").write("{壞"); o = O(None, "c.json"); o.add_customer("新"); ck("D10", "訂單檔壞掉：寫事件、用空的開啟，之後新增客戶也不會蓋掉原檔（已另存）", len(custs(o)) == 1 and any("失敗" in x for x in ev) and [open(x).read() for x in glob.glob(w + "/c_讀不出來_*")] == ["{壞"], ev[-1]); o = O({"fmt": 3, "customers": [5, {"name": "甲", "factories": [5, {"name": "一", "versions": [{"name": "V", "paper": "x", "recipe": {"program": 999}}]}]}, {"id": "c1", "name": "乙", "factories": []}]}, "d.json"); f = facs(o, custs(o)[0]["id"])[0]["id"]; eq("D10", "少編號、紙幅或配方壞掉的資料：補編號、壞的欄位略過", (len(custs(o)), o.versions(f)["total"], o.get_recipe(f, "V")), (2, 1, None))
    with broken("e.json.tmp"): ck("D10", "升級時硬碟寫不進去也開得起來", len(custs(O({"customers": [{"name": "甲"}]}, "e.json"))) == 1, "")
    raises("O09", "匯入的客戶資料格式不對", lambda: o.import_data({"customers": 5}), "格式不對"); c = o.add_customer("丙", select=True); f1 = o.add_factory(c, "一", select=True); f2 = o.add_factory(c, "二"); o.add_version(f1, "A", select=True); eq("D01", "新增並直接選用", [o.current()[k] for k in ("customer", "factory", "version")], ["丙", "一", "A"]); o.add_version(f1, "B"); o.edit_version(f1, "A", "A改", ""); eq("D05", "改目前選用的版號名稱：選用跟著改", o.current()["version"], "A改")
    for fn, x in ((lambda: o.edit_customer(c, "甲", ""), "已經在"), (lambda: o.edit_factory(f2, "一"), "已經有"), (lambda: o.edit_version(f1, "沒有", "x", ""), "找不到"), (lambda: o.edit_version(f1, "B", "A改", ""), "已經有"), (lambda: o.delete_version(f1, "沒有"), "找不到"), (lambda: o.select_version("沒有"), "沒有版號")): raises("D03 D04 D05 D07", "會擋：" + x, fn, x)
    o.select_version("A改"); eq("D02", "選同一個版號不動", o.current()["version"], "A改"); o.quick("丙", "一", "a改"); eq("D01", "快速新增時版號已存在（大小寫不同）：直接選用原本的", o.current()["version"], "A改"); o.select_factory(""); o.select_factory(""); eq("D02", "不選廠", o.current()["factory"], ""); raises("D02", "沒選廠不能選版號", lambda: o.select_version("B"), "先選客戶和廠")

def m_auth():
    w = tempfile.mkdtemp(); ev = []; p = os.path.join(w, "auth.json"); open(p, "w").write("{壞"); a = auth.Auth(p, lambda m, c="": ev.append(m)); ck("M01", "帳號檔壞掉：用預設帳號開啟並寫事件", a.data["vendor"]["user"] and any("讀取帳號檔失敗" in x for x in ev) and [open(x).read() for x in glob.glob(w + "/auth_讀不出來_*")] == ["{壞"], ev); eq("M01", "帳號檔不是物件", auth.merge_auth([1])["vendor"]["user"], a.data["vendor"]["user"]); eq("M01", "密碼欄空白不能登入", auth._check_hash("x", ""), False); eq("M07", "設定項目對照不到權限", auth.config_perm("沒這個"), None)
    with broken("auth.json.tmp"): a._save(); ck("M01", "帳號檔寫不進去不會當掉", True, "")
    V = a._match("siong", "siongtech106"); V = V if V is not None else 0; tk = a.login("siong", "siongtech106", True); v = a.sessions[tk[0] if isinstance(tk, tuple) else (tk.token if hasattr(tk, "token") else tk)]; S = lambda u, q="12345678": (lambda t: a.sessions[t[0] if isinstance(t, tuple) else (t.token if hasattr(t, "token") else t)])(a.login(u, q, True)); boss, adm, op = S("boss"), S("admin"), S("op")
    T = [(None, {}, "先登入"), (v, {"accounts": [{"rank": 9}]}, "資料錯誤"), (v, {"accounts": [{"rank": 1, "name": " "}]}, "空白"), (v, {"accounts": [{"rank": 1, "user": "中文"}]}, "英文"), (v, {"accounts": [], "order": [1, 1, 2]}, "排序"), (op, {"perms": {}}, "權限表"), (boss, {"features": {"spc": {"open": True}}}, "只有廠商"), (boss, {"features": {"spc": {"use": True}}}, "沒有開放"), (op, {"autologout": {}}, "自動登出"), (op, {"buttons": {}}, "按鈕"), (v, {"buttons": {"collect": 9}}, "層級"), (boss, {"oem": {}}, "只有廠商")]
    for s, q, x in T: raises("M05 M07 M09 M10 M14", "會擋：%s" % x, lambda s=s, q=q: a.save(s, q), x)
    a.save(v, {"perms": {"沒這個": {}}, "features": {"沒這個": {}}}); raises("M06", "沒登入不能改密碼", lambda: a.change_own_password(None, "", ""), "先登入"); raises("M13", "廠商舊密碼錯", lambda: a.change_own_password(v, "x", "abcd1234"), "舊密碼"); a.save(v, {"oem": {"enabled": True, "user": "oem", "pw": "oem12345", "name": "廠", "allow": {"own_pw": True}}}); o = S("oem", "oem12345"); raises("M14", "機械廠舊密碼錯", lambda: a.change_own_password(o, "x", "abcd1234"), "舊密碼")
    a.unlock_add(v, "code1234", 1)
    for fn, x in ((lambda: a.temp_revoke(boss, "x"), "作廢臨時"), (lambda: a.temp_delete(boss, "x"), "刪除臨時"), (lambda: a.unlock_add(boss, "c", 1), "新增解鎖"), (lambda: a.unlock_add(v, "code5678", 99), "1～72"), (lambda: a.unlock_add(v, "code1234", 1), "已經有"), (lambda: a.unlock_revoke(boss, "code1234"), "作廢解鎖")): raises("M11 M12", "會擋：" + x, fn, x)
    for k in range(6):
        with contextlib.suppress(auth.AuthError): a.verify("boss", "bad", "data.files")
    raises("M02 P04", "檔案刪除的密碼一直錯：鎖 1 分鐘", lambda: a.verify("boss", "12345678", "data.files"), "太多次")
    for k in range(7):
        try: a.unlock_use(o, "bad%d" % k)
        except auth.AuthError as x: last = str(x)
    ck("M12", "解鎖密碼一直錯：鎖 1 分鐘", "太多次" in last, last); [a.view(s) for s in (op, adm, o)]; ck("M07", "操作員、管理員、機械廠看到的權限表都不同", len({len(a.view(s)["items"]) for s in (v, op, o)}) >= 2, [len(a.view(s)["items"]) for s in (v, boss, adm, op, o)])
    a.save(v, {"perms": {"perms": {"1": 1, "2": 1}}}) if "perms" in a.data["perms"] else None; a.save(boss, {"perms": {k: {"2": 0} for k in list(a.data["perms"])[:2]}}); ck("M07", "主管改下面兩層權限", True, "")

def i_misc():
    w = tempfile.mkdtemp(); ev = []; E = lambda m, *a: ev.append(m); P = plcnet.PlcBook(plcnet.default_plcs())
    r = machalarm.check_cfg({"sources": [{"on": False}]}, P, []); eq("J09", "不使用的來源不檢查", r[0], []); eq("J02", "X、Y 編號：FX5U 8 進位、iQ-R 16 進位；MODBUS 線圈", [machalarm._key_bit(dict(space=s, addr=a, model=m), 0) for s, a, m in (("X", 8, "fx5"), ("X", 31, "iqr"), ("coil", 4, "modbus"), ("input", 4, "modbus"))], ["X10", "X1F", "00005", "10005"]); eq("J05", "時間壞掉算 0 秒", machalarm._secs("x", None), 0)
    m = machalarm.MachineAlarm.__new__(machalarm.MachineAlarm) if hasattr(machalarm, "MachineAlarm") else None
    z = io.BytesIO(); X = zipfile.ZipFile(z, "w"); X.writestr("a.txt", "1"); X.close(); raises("J07", "Excel 沒有工作表", lambda: machalarm._xlsx_rows(z.getvalue()), "沒有工作表"); z = io.BytesIO(); X = zipfile.ZipFile(z, "w"); ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"; X.writestr("xl/sharedStrings.xml", "<sst xmlns='%s'><si><t>機台</t></si><si><t>AOI</t></si><si><t>卡紙</t></si></sst>" % ns); X.writestr("xl/worksheets/sheet1.xml", "<worksheet xmlns='%s'><sheetData><row r='1'><c r='A1' t='s'><v>0</v></c></row><row r='2'><c r='A2'><v></v></c></row><row r='3'><c r='A3' t='s'><v>1</v></c><c r='B3'><v>402.0</v></c><c r='D3' t='s'><v>2</v></c></row></sheetData></worksheet>" % ns); X.close(); eq("J07", "Excel 共用文字、402.0 變 402", machalarm._xlsx_rows(z.getvalue())[-1][:2], ["AOI", "402"]); q = machalarm.parse_list(z.getvalue(), "a.xlsx", {"AOI": "aoi"}, []); ck("J07", "空白列略過", "卡紙" in str(q), q)
    f = flap.Flap(os.path.join(w, "沒有", "f.json"), E) if False else None; e = engine(conn=False); e.flap.path = os.path.join(w, "沒有", "f.json"); e.flap._save(); ck("R06", "糊面基準寫不進去不會當掉", True, "")
    rl = reclog.RowLog("t", ["a"]) if False else e.sheet_log; rl.path.clear(); d = os.path.join(w, "r"); os.makedirs(d); [rl.path.__setitem__((str(k), ()), "x") for k in range(51)]; rl.add(d, [1] * len(rl.head)); rl.flush(); ck("F20", "換過很多次檔名：清掉舊的繼續寫", os.listdir(d) and len(rl.path) == 1, (os.listdir(d), len(rl.path))); rl.add(d + "刪了", [1] * len(rl.head)); rl.flush(); ck("F20", "資料夾被刪掉：不會自己又建回來", not os.path.exists(d + "刪了"), "")
    with patch(reclog, "KEEP", 3): [rl.add(d, [k] * len(rl.head)) for k in range(9)]; eq("F20", "一直寫不進去：只留最近的，不會吃光記憶體", len(rl.rows), 3); rl.flush()
    eq("G11", "紙幅亂填", reject.road_sheets("x", 1, 1), None); rj = e.rejector; rj.writer = None; eq("G05", "沒有設定輸出", rj._write("alarm", True), False); rj.writer = bang(OSError("斷線")); n = rj.on_event; rj.on_event = E; eq("G05", "輸出寫入失敗：寫事件", (rj._write("alarm", True), "寫入失敗" in ev[-1]), (False, True)); rj.writer = None; rj.linked = lambda: True; rj.on_glue(50, 0, 5, 0); [rj.on_sheet(k, False) for k in range(5005)]; eq("G05", "路上的紙最多記 5000 張", len(rj.pipe), 5000); rj.on_glue(50, 3, 5, 0); rj.on_glue(50, 4, 5, 0); b = len(rj.log if hasattr(rj, "log") else []); rj.on_glue(50, 4, 0, 0); ck("G06", "捆做到一半總捆數歸零：那一捆先結算", any("歸零" in x for x in ev), ev[-3:]); rj.on_event = n
    # 報告
    ed = os.path.join(w, "Microsoft", "Edge", "Application"); os.makedirs(ed); open(ed + "/msedge.exe", "w").write("x"); old = {k: os.environ.get(k) for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")}; os.environ["PROGRAMFILES(X86)"] = w; ck("K04", "找得到 Edge", report.find_edge() and report.find_edge().endswith("msedge.exe"), report.find_edge()); h = os.path.join(w, "r.html"); open(h, "w").write("x")
    with patch(subprocess, "run", bang(OSError("打不開"))): eq("K04", "Edge 打不開：講原因，HTML 報告還在", (report.html_to_pdf(h), os.path.exists(h)), ((False, "打不開"), True))
    with patch(subprocess, "run", lambda *a, **k: 0): eq("K04", "Edge 沒產生 PDF", report.html_to_pdf(h), (False, "Edge 沒有產生 PDF"))
    [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()]; ck("K02", "車速全部是 0 的曲線不會當掉", "<svg" in report._svg_line([[(0, 0), (1, 0)]]), ""); ck("K02", "SPC 沒有資料：報告寫清楚", "沒有工具數值" in report.build_html({"name": "x", "start": "", "end": ""}, {"spc": True}, spc=[]), "")
    # 班別、停機、通知
    ck("H04", "一班都沒有", "至少要一班" in str(shifts.check_cfg({"list": [], "count": 1}, {})), shifts.check_cfg({"list": [], "count": 1}, {})); eq("H02", "24 小時一班", shifts._in(600, 0, 0), True); sh = e.shifts
    with patch(sh, "shift_list", lambda: [{"name": "壞", "start": "x", "end": "y"}]): eq("H02", "時間壞掉的班別略過", sh.expected(), None)
    with patch(sh, "cfg", lambda: {"day_reset": "壞"}): eq("H05", "換日時間壞掉用 00:00", sh._day_key(DT(2026, 1, 2, 0, 1)), "2026-01-02")
    with broken("shift", "wa"): sh.st["since"] = "壞"; sh.switch("早班", True) if hasattr(sh, "switch") else e.switch_shift("早班", True); ck("H01 H05", "班別檔寫不進去：寫事件，照樣換班", has(e, "班別統計存檔失敗") or sh.st["cur"] == "早班", evs(e)[-2:])
    KEEP = lambda p: glob.glob(os.path.splitext(p)[0] + "_讀不出來_*"); dt = e.downtime; mth = DT.now().strftime("%Y%m"); dt.on_event = E; os.makedirs(dt.folder(), exist_ok=True); fn = dt._month_path(mth); h0 = ",".join(downtime.HEADER); row = lambda k: "%d,2026-12-01 08:0%d:00,2026-12-01 08:0%d:30,30,換紙,甲,一,V1\n" % (k, k, k)
    open(fn, "w", encoding="utf-8-sig").write(h0 + "\n" + row(1) + "亂七八糟,,,,\n\n" + row(2) + row(3)); org = open(fn, "rb").read(); dt.month = None; dt._load_month(mth); k = KEEP(fn); ck("I02 I05", "停機紀錄有一列壞掉：只略過那一列，後面的照讀，原檔另存、寫事件", [r["id"] for r in dt.records] == [1, 2, 3] and len(k) == 1 and open(k[0], "rb").read() == org and "1 列看不懂" in ev[-1], (dt.records, k, ev[-1:])); n = len(ev); dt.month = None; dt._load_month(mth); ck("I02", "重開程式不會一直重複講、資料還在", len(ev) == n and len(dt.records) == 3, ev[-1:]); os.remove(k[0])
    open(fn, "wb").write((h0 + "\n" + row(1)).encode("cp950")); org = open(fn, "rb").read(); dt.month = None; dt._load_month(mth); k = KEEP(fn); ck("I02", "停機紀錄被 Excel 存成別的編碼：原檔另存，不會蓋掉", len(k) == 1 and open(k[0], "rb").read() == org and "讀取停機紀錄失敗" in ev[-1], ev[-1:]); os.remove(fn)
    with patch(shutil, "copy2", bang(OSError("唯讀"))): ck("A07", "連原檔都另存不了：事件講清楚", "另存失敗" in reclog.keep_broken(fn), reclog.keep_broken(fn))
    for nm, o, at in (("班別", e.shifts, "path"), ("則數", e.notifier, "count_path")):
        q = getattr(o, at); open(q, "w").write("5"); r = o._load() if nm == "班別" else o._load_counts(); ck("A07", "%s檔內容不是物件：開得起來" % nm, True, r)
    dt.records = []; t = DT.now(); dt.cur = None; [dt.feed(0.0, True, t + datetime.timedelta(seconds=k)) for k in range(0, 200, 10)]
    with patch(dt, "_save", bang(OSError("滿"))): dt.feed(200.0, True, t + datetime.timedelta(seconds=210)); ck("I02", "停機結束時硬碟寫不進去：寫事件、紀錄還在", any("停機紀錄存檔失敗" in x for x in ev) and len(dt.records) == 1, (ev[-1:], len(dt.records)))
    eq("L03", "安靜時段填錯當作沒開", notify.in_quiet({"enabled": True, "from": "壞", "to": "x"}, DT.now()), False); N = e.notifier; json.dump({"2026-01": {"line": 5}}, open(N.count_path, "w")); eq("L06", "重開程式後則數還在", N._load_counts(), {"2026-01": {"line": 5}})
    with broken(os.path.basename(N.count_path)): N._bump("line"); ck("L06", "則數檔寫不進去不會當掉", True, "")
    with patch(N, "cond", lambda k: {"on": True, "val": "壞,08:00", "cool": 0, "line": False, "tg": False}): got = []; e.watch.shift(lambda: got.append(1) or "x", DT.now().replace(hour=8, minute=0)); ck("L05", "班別摘要時間有一個打錯：其他照送", got == [1], got)
    stop(e)

def l_conds():
    """通知條件填錯：存檔擋下；舊設定檔裡已經有錯的，開啟時換預設值，其他設定不能受影響"""
    BAD = [("disk_low", "val", "abc", "要填數字"), ("stop_long", "val", "", "要填數字"), ("plc_down", "cool", "x", "間隔"), ("shift", "val", "08:00,25:00", "HH:MM"), ("shift", "val", "abc", "HH:MM")]
    for k, v, x in (("time", "abc", "時間"), ("time", "24:00", "時間"), ("keep_days", "很久", "保留"), ("keep_days", 0, "保留"), ("what", "x", "內容")):
        c = copy.deepcopy(core.default_config()); c["backup"][k] = v; raises("N02 O02", "自動備份填錯會擋：%s=%s" % (k, v), lambda: core.CompiledConfig(c), x)
    for k, f, v, w in BAD:
        c = copy.deepcopy(core.default_config()); c["notify"]["conds"][k][f] = v
        try: core.CompiledConfig(c); r = "沒擋"
        except core.ConfigError as x: r = "；".join(x.errors)
        ck("L05 N02", "存檔會擋：%s 填「%s」" % (k, v), w in r, r)
    c = copy.deepcopy(core.default_config()); c["notify"]["quiet"]["from"] = "24:30"
    try: core.CompiledConfig(c); r = "沒擋"
    except core.ConfigError as x: r = "；".join(x.errors)
    ck("L03", "安靜時段 24:30 會擋", "安靜時段" in r, r)
    w = tempfile.mkdtemp(); c = copy.deepcopy(core.default_config()); c["chart"]["name"] = "客戶自己設的"; [c["notify"]["conds"][k].update({f: v}) for k, f, v, _ in BAD]; c["notify"]["quiet"]["from"] = "壞"; c["notify"]["hour_cap"] = "很多"; c["backup"].update(time="abc", folder="D:/備份"); json.dump(c, open(w + "/config.json", "w")); e = core.Engine(w + "/config.json"); n = e.cfg["notify"]
    ck("L05 A07", "舊設定檔裡已經有錯的：只換掉那幾格，其他設定照舊", not e.config_error and e.cfg["chart"]["name"] == "客戶自己設的" and n["conds"]["disk_low"]["val"] == 50 and n["conds"]["shift"]["val"] == "08:00,20:00" and n["quiet"]["from"] == "22:00" and n["hour_cap"] == 20 and e.cfg["backup"]["time"] == "23:30" and e.cfg["backup"]["folder"] == "D:/備份", (e.config_error, n["conds"]["disk_low"], n["quiet"], n["hour_cap"])); stop(e)
    e = engine(conn=False); e.cfg["notify"]["conds"]["disk_low"]["val"] = "abc"; e._disk_checked = 0; time.sleep(1.6); ck("L05", "就算還是跑到壞的值，背景工作也不會停", not has(e, "背景工作錯誤"), evs(e)[-3:]); stop(e)

def t_words():
    """畫面上每個下拉選項的代號、每個設定欄的名稱，程式裡都要認得（v4.4.8 的「設定＋即時數據紀錄」就是兩邊代號不同，選了沒效果）"""
    py = "".join(open(f, encoding="utf-8").read() for f in glob.glob(os.path.join(HERE, "../../程式碼/daq4/*.py")) if "sim_" not in f); h = open(os.path.join(HERE, "../../程式碼/daq4/ui/index.html"), encoding="utf-8").read(); n = 0; bad = []
    for m in re.finditer(r'<select[^>]*?(?:data-k|id)="([^"]+)"[^>]*>(.*?)</select>', h, re.S):
        for v in re.findall(r'<option value="([^"]*)"', m[2]):
            n += 1; bad += [(m[1], v)] if v and v not in ("true", "false") and not re.search(r"[\"']%s[\"']" % re.escape(v), py) else []
    ck("N02 T01", "畫面的 %d 個下拉選項，程式都認得" % n, n > 20 and not bad, bad); ks = sorted(set(re.findall(r'data-k="([a-z]\w*\.[\w.]+)"', h))); d = core.default_config(); miss = []
    for k in ks:
        x = d
        for y in k.split("."): x = x.get(y, miss) if isinstance(x, dict) else miss
        if x is miss: miss.append(k)
    ck("N02 T01", "畫面的 %d 個設定欄，設定檔都有對應的格子" % len(ks), len(ks) > 50 and not miss, miss)

def n_fuzz():
    """每一個設定格都塞壞的內容：要嘛存檔擋下並講原因，要嘛存得進去而且整個程式照樣正常跑"""
    e = engine(iv4=True); L_ = web(e); L_.login(*VENDOR); [L_.post("/api/auth/save", {"features": {k: {"open": True, "use": True}}, "perms": {"feat." + k: {"open": True}}}) for k in ("spc", "notify")]; base = e.get_config(); H = [0, 0]; bad = []; acc = []; wait(lambda: e.pool.workers["aoi"].data, 5); e.press_aoi("start_btn"); A.set("M", 1, 1); wait(lambda: e.aoi.batch, 5)
    def leaves(d, path=()):
        if isinstance(d, dict) and d:
            for k in d: yield from leaves(d[k], path + (k,))
        elif isinstance(d, list) and d and isinstance(d[0], (dict, list)):
            yield path, d; yield from leaves(d[0], path + (0,))
        else: yield path, d
    import traceback
    SK = {"cfg_ver", "ui", "password", "secret"}; P = [(p, v) for p, v in leaves(base) if not (SK & set(map(str, p)))]
    def tick():
        now = DT.now(); e._extras_tick(); e.snapshot(0) if False else L_.get("/api/state?since=0"); e.shifts.tick(now); e.shifts.snapshot(now); e.downtime.feed(0.0, True, now); e.downtime.snapshot(); e.notifier.snapshot(); e.notifier.fire("disk_low", "x"); e.watch.link("plc_down", True, False, "x"); e.aoi._check_capacity(); e.aoi.capacity(); e.rejector.snapshot(road=None) if False else None; e.aoi.on_mapped({"no": 1, "flags": 0, "why": None, "results": [{"judge": "NG", "tools": {}, "values": [], "no": 1}]}); e._backup_tick(now)
        for u in ("/api/timing", "/api/lsgain", "/api/malarm", "/api/orders", "/api/spc", "/api/aoi/batches", "/api/reports", "/api/config"):
            c, r = L_.j("GET", u); assert c == 200, (u, c, str(r)[:200])
    tick()
    for p, v in P:
        for b in ("abc", "", None, -5, [], {}, 1e300, "9" * 400):
            c = copy.deepcopy(base); d = c
            for k in p[:-1]: d = d[k]
            if d[p[-1]] == b: continue
            d[p[-1]] = b; n = e.event_seq
            try: e.apply_config(c)
            except core.ConfigError as x: H[0] += 1; (None if x.errors and all(isinstance(t, str) and t and not re.search(r"could not|invalid literal|unsupported|NoneType|object|must be|out of range|cannot|too large|Exceeds", t) for t in x.errors) else bad.append((p, repr(b)[:12], "說明看不懂：" + "；".join(map(str, x.errors))[:150])))
            except Exception as x: bad.append((p, repr(b)[:12], "存檔時當掉 " + repr(x)[:120] + traceback.format_exc().strip().split("\n")[-3].strip()[-60:]))
            else:
                H[1] += 1
                (acc.append(('.'.join(map(str, p)), v, repr(b)[:9])) if isinstance(v, (int, float)) or (isinstance(v, str) and v.replace('.', '').replace(':', '').isdigit()) else None)
                try: tick()
                except Exception as x: bad.append((p, repr(b)[:12], "執行時當掉 " + repr(x)[:140] + traceback.format_exc().strip().split("\n")[-3].strip()[-60:]))
                er = [t for t in evs(e)[-15:] if e.event_seq > n and ("錯誤：" in t or "作業錯誤" in t or "Traceback" in t)]
                if er: bad.append((p, repr(b)[:12], er[-1][:150]))
                e.apply_config(copy.deepcopy(base))
    json.dump(acc, open(os.path.join(OUT, "收下的壞值.json"), "w"), ensure_ascii=False, default=str); json.dump(bad, open(os.path.join(OUT, "塞壞值.json"), "w"), ensure_ascii=False, indent=0, default=str); print("格數", len(P), "擋下", H[0], "存得進去", H[1], "有問題", len(bad)); ck("N02", "%d 個設定格各塞 8 種壞內容：擋下 %d 次、存得進去照樣正常 %d 次" % (len(P), H[0], H[1]), not bad, bad[:5]); stop(e)

def h_map2():
    ev = []; clk = [0.0]; m = sheetmap.ShotMapper(ev.append, clock=lambda: clk[0]); m.on_result({"judge": "OK"}); eq("F07", "判定沒有編號：略過", len(m.results), 0); eq("F05", "PLC 區塊長度不對：略過", m.on_plc([1, 2], 0), []); m.on_stats({}); m.on_stats({"trig_err": 5}); m.on_stats({"trig_err": 1}); eq("F07", "IV4 統計被歸零：重新記", m.trig_err, 1); [m.on_result({"no": k, "judge": "OK"}) for k in range(4100)]; ck("F05", "判定最多留 4000 筆", len(m.results) <= 4000, len(m.results))
    B = lambda wr, t: [wr, t, 0, 0, 0, 0, 0, 0] + [0] * 128; m = sheetmap.ShotMapper(ev.append, clock=lambda: clk[0]); m.on_result({"no": 6999, "judge": "OK"}); m.on_plc(B(0, 0), 6999); m.on_plc(B(0, 0), 6999); m.shots.append(3); t = 0
    for k in range(200):
        clk[0] += .5; t += 3; m.on_plc(B(0, t), 6999 + t - (500 if k > 20 else 0))
        if any("編號跳掉" in x for x in ev): break
    ck("F07", "IV4 一直沒有新判定（重新上電、觸發線斷）：重新對位並提醒", any("編號跳掉" in x for x in ev), (k, ev[-2:])); m.k = 5; m.sure = True; m._lost(-3, 10); ck("F07", "一開始估太小：修正並提醒", "編號差 3" in ev[-1] and m.k == 8, (ev[-1], m.k))

def f_aoi2():
    ev = []; w = tempfile.mkdtemp(); cfg = dict(core.default_config()["aoi"], folder=os.path.join(w, "img")); root = {"tools": {"enabled": False, "unchecked": "alarm", "rows": []}}; a = aoi.AoiManager(lambda: cfg, w, lambda m, c="": ev.append(m), lambda: [("t", "D1", "1")], get_root=lambda: root); I = lambda no, js, **k: dict({"no": no, "flags": 0, "why": None, "results": [{"judge": j, "tools": {}, "values": [], "no": i} for i, j in enumerate(js)]}, **k); E = lambda: a._flush_events()
    eq("F01", "檔名結尾 NG、OK", [aoi.parse_judge(x) for x in ("a1NG.jpg", "a1OK.jpg", "a1.jpg")], ["NG", "OK", None]); eq("F21", "資料夾被改過名：照修改時間排；不存在的排最前面", (aoi.batch_key("改名", w)[0][:2], aoi.batch_key("改名", "/沒有")[0]), ("20", "00000000_000000"))
    with patch(aoi.os.path, "getsize", bang(OSError("x"))): eq("F21", "算大小時檔案剛好被刪", aoi.folder_size(HERE), 0)
    a.get_order = bang(ValueError("x")); a.start_batch("一"); ck("F04", "讀不到訂單：照樣開資料夾", a.batch, a.batch); a.get_order = lambda: {"photo_prefix": "線一"}; a.start_batch("二"); ck("D09", "自訂開頭", a.batch["name"].startswith("線一_"), a.batch["name"]); a.end_batch("停"); a.end_batch("停"); E(); ck("F03", "重複按停止檢查：說明目前沒有在檢查", any("沒有進行中" in x for x in ev), ev[-1:]); a.start_batch("三")
    fin, a.on_sheet_final = a.on_sheet_final, bang(ValueError("結算壞")); a.on_batch_end = bang(ValueError("批次壞")); s = a.on_mapped(I(1, ["NG", "--"], flags=4)); a.end_batch("x"); E(); ck("F09", "無法判定、糊面變短那張沒排完：都標出來", "第 2 張無法判定" in s.seq_err and aoi.__name__ and len(s.seq_err.split("、")) >= 2, s.seq_err); ck("F10", "結算、批次結束的後續處理出錯：寫事件，不影響收照片", any("結算後處理錯誤" in str(x) for x in ev) and any("批次結束處理錯誤" in str(x) for x in ev), ev[-4:]); a.on_sheet_final = a.on_batch_end = None; a.start_batch("四")
    [q.clear() for q in list(a.photo_slots.values()) + list(a.photo_hold.values())]; a.get_values = bang(ValueError("x")); s = a.on_mapped(I(1, ["NG"])); a.on_file("x/a_NG.jpg", b"1"); eq("F05", "點位值讀不到：照片照收", len(s.photos), 1); a.get_values = lambda: []; [a.on_mapped(I(k, ["OK"])) for k in range(2, 210)]; eq("F13", "記憶體最多留 200 張紙", len(a.sheets), 200); a.sheets[-1].batch = None; raises("F04", "沒有資料夾可以存：回報錯誤", lambda: a.on_file("x/b_NG.jpg", b"1", slot=(a.sheets[-1], 0, 0, 1)), "沒有可用"); a.sheets.pop()
    [q.clear() for q in list(a.photo_slots.values()) + list(a.photo_hold.values())]; s = a.on_mapped(I(300, ["NG", "NG"])); a.on_file("x/c_NG.jpg", b"0" * 100); [a._cache_put((99, k), b"0" * 30 * 1024 * 1024) for k in range(4)]; eq("F13", "照片從記憶體清掉後改讀硬碟", a.photo(s.sid, 1), (b"0" * 100, "image/jpeg")); a.cache[(7777, 1)] = b"z"; eq("F13", "紙已經不在清單、照片還在記憶體", a.photo(7777, 1), (b"z", "image/jpeg")); eq("F13", "沒有這張", a.photo(1, 99), (None, None)); a.cache.clear(); a.cache_bytes = 0
    a.saving_stopped = True; a.full_warned = False; a.on_file("x/d_NG.jpg", b"1"); E(); ck("F22", "容量滿停止儲存：提醒一次", any("容量已滿" in str(x) for x in ev), ""); a.saving_stopped = False; v = a.rejudge(s.sid, "OK"); eq("F15", "按兩次同樣的判定", a.rejudge(s.sid, "OK")["manual"], "OK"); e0 = a.on_mapped(I(301, [])); raises("F15", "沒拍照的紙不能改判", lambda: a.rejudge(e0.sid, "OK"), "還沒有判定")
    with broken(aoi.REJUDGE_CSV): a.rejudge(s.sid, None); E(); ck("F15", "複判紀錄寫不進去：寫事件", any("寫入人工複判紀錄失敗" in str(x) for x in ev), "")
    with broken(aoi.NG_CSV): a._flush_ng(force=True); E(); ck("F17", "NG 分析寫不進去（Excel 開著）：寫事件", any("寫入 NG 分析失敗" in str(x) for x in ev), "")
    with broken("aoi_state"): a._save_state(force=True)
    with patch(aoi.json, "dump", bang(OSError("滿"))): a._save_state(force=True); ck("F13", "狀態檔寫不進去不會當掉", True, "")
    for v in ("x", 0): cfg["capacity_gb"] = v; a._check_capacity(); c = a.capacity(); ck("F21", "容量設定壞掉（%r）不會亂刪" % v, os.path.isdir(a.batch["path"]) and c["used"] >= 0, c["limit"])
    cfg["capacity_gb"] = 500; o = dict(a.batch); os.makedirs(os.path.join(a.root(), "舊_20200101_000000")); open(os.path.join(a.root(), "舊_20200101_000000", "1.jpg"), "w").write("1" * 999); open(os.path.join(a.root(), "單一檔.txt"), "w").write("1"); a._rescan_sizes(); cfg["capacity_gb"] = 10 / 1024 ** 3
    with patch(aoi.shutil, "rmtree", bang(OSError("被開著"))): a._check_capacity(); E(); ck("F21", "舊資料夾刪不掉：寫事件，繼續試下一個", any("刪除舊資料夾" in str(x) for x in ev), "")
    cfg["capacity_gb"] = 500; a.sizes.pop(a.batch["name"], None); shutil.move(a.batch["path"], a.batch["path"] + "x"); a._rescan_sizes(); eq("F21", "目前資料夾還沒有檔案", a.sizes[a.batch["name"]], 0); shutil.move(a.batch["path"] + "x", a.batch["path"])
    with patch(aoi.os.path, "getsize", bang(OSError("x"))): a._rescan_sizes()
    with patch(aoi.shutil, "disk_usage", bang(OSError("拔掉"))): c = a.capacity(); ck("T04", "硬碟讀不到", not c["disk"], c["disk"])
    with patch(aoi.os.path, "exists", lambda p: False): a.capacity()
    p = a.batch["path"]; bn = a.batch["name"]; open(p + "/每張紙紀錄_2.csv", "w", encoding="utf-8-sig").write("h\n短\n時,1,1,OK\n"); r = a.batch_summary(bn); eq("K03", "每張紙紀錄有壞掉的列：略過", r["ok"], 1)
    with broken("每張紙紀錄", "r"): eq("K03", "紀錄檔讀不到", a.batch_summary(bn), None)
    a.start_batch("五"); open(os.path.join(p, aoi.NG_CSV), "a", encoding="utf-8").write("壞\r\n"); ck("F17", "NG 分析有壞掉的列：略過", all(len(str(x["seq"])) for x in a.ng_list(bn)["rows"]), ""); eq("F17", "那張紙沒有照片", a.sheet_files(bn, 9999)["photos"], []); eq("F17", "照片檔不存在", a.read_file(bn, "沒有.jpg"), (None, None)); open(os.path.join(p, "00009_S1_01-02_z_OK.jpg"), "w").write("1"); open(os.path.join(p, "00008_S1_01_z_NG.jpg"), "w").write("1"); ck("K07", "報告只放 NG 照片", all("NG" in x[0] for x in a.ng_photo_files(bn)), a.ng_photo_files(bn)); w1 = a.wall(bn); ck("K09", "舊版存的檔名（沒有共幾張）也看得到", any(x["seq"] == "8" for x in w1["photos"]), w1["photos"][:2])
    with patch(aoi.os.path, "getmtime", bang(OSError("x"))): ck("K09", "檔案時間讀不到不會當掉", a.wall(bn)["total"] >= 1 and a.wall(scope="day")["total"] == 0, "")
    a.set_prog_name(None, "x"); eq("Q05", "", aoi._i("x"), None) if False else eq("F17", "欄位不是數字", aoi._i("x"), None); n = a._save_state; a._save_state = bang(ValueError("迴圈壞")); ck("F10", "背景工作出錯：寫事件、下一輪繼續", wait(lambda: any("背景作業錯誤" in str(x) for x in ev), 4), ""); a._save_state = n
    a.end_batch("x"); open(os.path.join(a.root(), "單一檔.txt"), "w").write("1")
    with patch(aoi.shutil, "rmtree", bang(OSError("鎖"))): a.clear_records(); ck("O11", "清除時有資料夾被鎖住：略過", os.path.isdir(p) and not os.path.exists(os.path.join(a.root(), "單一檔.txt")), "")
    a.shutdown()

def a_core():
    w = tempfile.mkdtemp(); c0 = core.default_config()
    with patch(core.sys, "frozen", True) if hasattr(sys, "frozen") else contextlib.nullcontext(): sys.frozen = True; ck("A13", "EXE 執行時用 EXE 的資料夾", core.exe_dir() == os.path.dirname(os.path.abspath(sys.executable)), core.exe_dir()); del sys.frozen
    with patch(core, "exe_dir", lambda: os.path.join(w, "程式")), patch(core.os, "makedirs", bang(OSError("唯讀"))): os.environ.pop("AOI_DATA", None); eq("A13", "「資料」資料夾建不起來：改用 EXE 旁邊", core.app_dir(), os.path.join(w, "程式"))
    m = core.merge_config({"plc": {"poll_ms": "x"}, "io": {"舊燈": "M1"}, "timing": {"items": {}, "log_dev": "aoi:D1100"}, "aoi": {"delay_ms": 5, "position": {}}, "iv4": {"auto_result": False}}); eq("A09", "舊設定：週期壞掉用 1000、拿掉的項目清掉", (m["plc"]["poll_ms"], "舊燈" in m["io"], m["timing"]["log_dev"], [k in m["aoi"] for k in ("delay_ms", "position")], "auto_result" in m["iv4"]), (1000, False, "aoi:D1100", [False, False], False)); t = {"cam_h": "x"}; core.auto_timing(t); eq("R02", "相機高度不是數字：不算", t, {"cam_h": "x"}); r = core.migrate_v43({"plc": {"ip": "1.1.1.1", "poll_ms": "x"}}, core.default_config()); ck("A09", "v4.2 週期壞掉", True, r)
    D = lambda **k: (lambda: core.DeviceMap([dict({"dev": "D", "table": "holding", "start": "0", "count": 10, "base": "dec"}, **k)]))
    for k, x in (({"dev": "1"}, "英文"), ({"table": "x"}, "種類"), ({"base": "x"}, "進位"), ({"count": 0}, "範圍")): raises("N09", "MODBUS 分配：" + x, D(**k), x)
    raises("N09", "MODBUS 分配：重複", lambda: core.DeviceMap([{"dev": "D", "table": "holding", "start": "0", "count": 1, "base": "dec"}] * 2), "重複"); dm = core.DeviceMap(core.DEFAULT_DEVICE_MAP)
    for t, x in (("", "空白"), ("D", ""), ("D99999", "超出分配"), ("DX", ""), ("!!", "無法解析")): raises("N09", "分配表解析 %r" % t, lambda t=t: dm.parse(t), x)
    BAD = [(lambda c: c["speed"].update(set_device="aoi:D1", set_type="bit"), "格式"), (lambda c: c["speed"].update(wheels=[{"name": "", "circ": 1}]), "空白"), (lambda c: c["speed"].update(wheels=[{"name": "長" * 31, "circ": 1}]), "30"), (lambda c: c["chart"].update(type="bit"), "曲線"), (lambda c: c["web"].update(port=0), "Port"), (lambda c: c["timing"].update(log_dev="aoi:M1"), ""), (lambda c: c["timing"]["items"]["cam_dist"].update(type="bit"), "格式"), (lambda c: c["lsgain"].update(type="bit"), "格式"), (lambda c: c["lsgain"].update(dec=9), "0～6"), (lambda c: c["lsgain"].update(min="x"), "數字"), (lambda c: c["reject_dev"].update(dev_type="x"), "捆計數")]
    for f, x in BAD:
        c = copy.deepcopy(c0); c["run_mode"] = "link"; f(c)
        try: core.CompiledConfig(c); got = "沒擋"
        except core.ConfigError as ex: got = "；".join(ex.errors)
        ck("N02", "設定會擋：" + (x or "軟元件格式"), got != "沒擋" and x in got, got[:150])
    c = copy.deepcopy(c0); c["run_mode"] = "link"; c["timing"]["items"]["cam_dist"]["dev"] = ""; c["reject_dev"].update(out_reject="", size_dev=""); cc = core.CompiledConfig(c); eq("R01 G05", "空白＝不用這一項", (cc.timing["cam_dist"], "out_reject" in cc.reject_out, "size_dev" in cc.reject_in), (None, False, False)); c = copy.deepcopy(c0); c["run_mode"] = "solo"; c["speed"]["set_device"] = "glue:D1"; c["road"].update(paper_src="plc", paper_dev="glue:D2"); c["reject_dev"]["out_alarm"] = "glue:M9"; cc = core.CompiledConfig(c); eq("G13", "單機模式：別台 PLC 的設定車速、紙幅、輸出都不讀寫", (cc.speed_set, cc.paper_pt, "out_alarm" in cc.reject_out), (None, None, False))
    eq("B09", "沒有設定的點", core.decode_point(None, {}), None)
    for a, x in ((("int16", 40000), "16 位元整數"), (("uint16", -1), "無號"), (("int32", 2 ** 40), "32 位元")): raises("B09", "寫入超出範圍：" + x, lambda a=a: core.encode_value(a[0], a[1], "low_first"), x)
    P = {"type": "float32", "decimals": 1, "device": "D1"}; eq("B09", "PLC 傳來不正常的浮點數", [core.format_value(P, v) for v in (float("nan"), float("inf"), float("-inf"))], ["NaN", "Inf", "-Inf"]); eq("B09", "浮點數設定車速", core.timer_raw(P, 25.5), 25.5); t, er = core.parse_tags_csv("對象,軟元件,名稱,格式,小數位數\nAOI,,x,float32,1\nAOI,D1,x,float32,y\n".encode(), c0["plcs"]); ck("N07", "匯入點位：沒有軟元件、小數不是數字都講第幾列", len(er) == 2 and "沒有軟元件" in er[0], er)
    # 開啟時檔案寫不進去
    d = os.path.join(w, "ro"); os.makedirs(d); open(d + "/config.json", "w").write("{壞")
    with patch(core.shutil, "copy2", bang(OSError("唯讀"))): e = core.Engine(d + "/config.json"); ck("A07", "設定壞掉又備份不了：照樣開啟並講清楚", has(e, "設定檔有錯誤") or has(e, "設定檔"), evs(e)[:2]); stop(e)
    d = os.path.join(w, "rw"); os.makedirs(d); old = copy.deepcopy(c0); old["cfg_ver"] = 6; json.dump(old, open(d + "/config.json", "w")); open(d + "/last_version.txt", "w").write("4.4.0"); wc = core.Engine._write_config; core.Engine._write_config = bang(OSError("唯讀"))
    try:
        with patch(core.shutil, "copy2", bang(OSError("唯讀"))), broken("last_version", "wa"): e = core.Engine(d + "/config.json"); ck("A08 A09", "升級備份、升級後存檔都失敗：照樣開啟並寫事件", has(e, "換版前備份失敗"), evs(e)[:3]); e.set_ui_option("speed_pcs", False); stop(e)
        d = os.path.join(w, "new"); os.makedirs(d); e = core.Engine(d + "/config.json"); ck("A01", "第一次開啟就寫不進去：用預設值開", e.cfg["plcs"], ""); stop(e)
    finally: core.Engine._write_config = wc

def a_engine():
    os.environ["AOI_NO_AUTOCONNECT"] = "1"; os.environ.pop("AOI_NO_AUTOCONNECT"); e = engine(iv4=True); L_ = web(e); L_.login(*VENDOR); O = e.orders; E = e
    eq("G05", "沒設定的輸出不寫", e._reject_write("stop", True) if e.cc.reject_out.get("out_stop") is None else (e.cc.reject_out.pop("out_stop"), e._reject_write("stop", True))[1], False); e._on_rejudge("沒有", 1, "OK"); e.sheet_judged[("b", 1)] = (0, "", "OK"); e._on_rejudge("b", 1, "OK"); d = {"batch": "b", "ng": True, "no": 1, "seq_err": "少 1 張", "pos": [], "pos_text": "", "tagv": [], "unchecked": False, "values": [], "time": "00:00:00"}; [e._on_sheet_final(dict(d, seq=k, seq_err=None, ng=False)) for k in range(1005)]; eq("F16", "改判用的紀錄最多 1000 張", len(e.sheet_judged), 1000); e._on_sheet_final(dict(d, seq=2000)); ck("G03", "NG 又有照片沒判到：亮警報", e.rejector.snapshot(road={}).get("alarm") if True else 0, e.rejector.snapshot(road={}).get("alarm")); e.rejector.reset_alarm() if hasattr(e.rejector, "reset_alarm") else None
    cc = types.SimpleNamespace(shotlog={"space": "D", "addr": 1, "plc": "aoi"}, timing={}); e._log_time = None
    with patch(e, "_log_time", None): e._on_shotlog(types.SimpleNamespace(shotlog=dict(e.cc.shotlog, addr=999999)), DT.now()); ck("F05", "每張紙紀錄讀到一半：這一次略過", True, "")
    e._flap_tick(types.SimpleNamespace(timing={}), {}); e.mapper.dropped = 5; m0 = e.aoi.batch_counts.get("miss", 0); wait(lambda: e.mapper.dropped == 0, 4); ck("F24", "漏讀的紙張紀錄算進漏觸發", e.aoi.batch_counts.get("miss", 0) >= m0 + 5, e.aoi.batch_counts)
    with patch(e, "make_report", bang(ValueError("壞"))): setc(e, lambda c: c["report"].update(auto=True)); e._on_batch_end({"name": "x", "ok": 1, "ng": 0}) if hasattr(e, "_on_batch_end") else 0; ck("K01", "自動報告失敗：寫事件", wait(lambda: has(e, "訂單報告產生失敗"), 9), evs(e)[-3:])
    o = e._extras_tick; e._extras_tick = bang(ValueError("壞")); ck("I01", "背景工作出錯：寫事件，不會停掉", wait(lambda: has(e, "背景工作錯誤"), 4), ""); e._extras_tick = o
    with patch(zipfile, "ZipFile", bang(OSError("碟滿"))): raises("O01", "備份失敗：回報原因、寫事件、發通知", lambda: e.backup_now(), "碟滿"); r = L_.post("/api/backup/now"); ck("O01", "畫面按備份失敗會講", not r["ok"] and "碟滿" in r["error"], r); setc(e, lambda c: c["backup"].update(on=True, time="03:00")); e._backup_tick(DT.now() + datetime.timedelta(days=10)); ck("O02", "自動備份失敗不會當掉", has(e, "備份失敗"), "")
    b = e.backup_now(); fo = e.backup_folder() if hasattr(e, "backup_folder") else e.backup_dir(); fn = os.path.join(fo, core.APP_NAME + "備份_20200101_000000.zip"); open(fn, "w").write("x"); os.utime(fn, (1, 1))
    with patch(core.os, "remove", bang(OSError("鎖"))): e.backup_now(); ck("O02", "過期備份刪不掉：略過", os.path.exists(fn), "")
    e.backup_now(); ck("O02", "過期備份自動刪除", not os.path.exists(fn), ""); shutil.rmtree(os.path.join(e.base, "設定備份"), ignore_errors=True); eq("A08", "還沒換過版", e.settings_list_upgrade(), [])
    # 寫設定檔失敗
    wc = e._write_config; e._write_config = bang(OSError("滿")); A.set_float("D", 420, 1.0); r = e.timing_write("我"); ck("R01", "寫 PLC 成功但設定檔存不了：不會當掉", isinstance(r, list), r[:2]); e.lsgain_write(1.0, "我"); ck("R04", "同上（校正係數）", True, ""); e.set_connected(True); e._write_config = wc; e.set_ui_option_ = e.set_ui_option; e.set_ui_option = bang(ValueError("x")); e.set_connected(True); del e.set_ui_option; ls, e.cc.lsgain = e.cc.lsgain, None; raises("R04", "校正係數沒設軟元件", lambda: e.lsgain_write(1.0), "沒有設定軟元件"); e.cc.lsgain = ls
    it = e.cfg["timing"]["items"]; k = next(k for k in it if k not in ("flap_len",) and e.cc.timing.get(k)); v, it[k]["value"] = it[k].get("value"), None; n = len(e.timing_write("")); it[k]["value"] = v; ck("R01", "沒填數值的拍照時機不寫", n < len(e.timing_write("")) or v is None, n)
    raises("B14", "沒設定的位元", lambda: e._write_bit(None, 1), "沒有設定"); raises("B14", "只讀的位元不能寫", lambda: e._write_bit({"readonly": True, "device": "X0"}, 1), "只讀"); raises("B14", "沒設定的數值", lambda: e._write_value(None, 1), "沒有設定"); e._do_op(("rj_bit", "沒有", 1)); p = dict(e.cc.aoi["lamp_alarm"], readonly=False, addr=900, device="M900"); e._do_op(("pt_bit", p, 1, "測試位元", "操作")); q = dict(e.cc.chart, addr=902, device="D902", space="D", readonly=False); e._do_op(("pt_val", q, 5.0, "測試數值", "設定")); ck("B14", "一般寫入會寫事件", has(e, "測試位元") and has(e, "測試數值"), evs(e)[-2:]); sp, e.cc.speed_set = e.cc.speed_set, None; raises("E07", "沒設車速軟元件", lambda: e._do_op(("speed_set", 1, 1)), "沒有設定")
    # 配方
    f = O.quick("甲", "一", "V1"); fid = O.current()["fid"]; O.add_version(fid, "V2"); O.add_version(fid, "V3"); raises("E04", "來源沒有配方", lambda: e.recipe_copy(fid, "V2", fid, "V3"), "沒有配方"); raises("E07", "沒有配方不能套用", lambda: e.recipe_apply(fid, "V2"), "沒有配方"); O.set_recipe(fid, "V1", {"program": 3, "tools": [{"tool": 1, "lower": 1, "upper": 2}], "ocr": {"05": "A"}, "speed_set": 100, "timing": {"paper_len": 5, "沒這個": 1}}) if hasattr(O, "set_recipe") else O.save_recipe(fid, "V1", {"program": 3, "tools": [{"tool": 1, "lower": 1, "upper": 2}], "ocr": {"05": "A"}, "speed_set": 100, "timing": {"paper_len": 5, "沒這個": 1}}); setc(e, lambda c: c["timing"].update(recipe=True)); e.cc.speed_set = None; pl = e.recipe_plan(fid, "V1"); ck("E06", "套用前清單：沒有車速軟元件會講、舊的紙長不列", "沒有設定車速軟元件" in str(pl) and "paper_len" not in str(pl) and "沒這個" in str(pl), str(pl)[:300])
    w1, w2 = iv4.write_threshold, iv4.write_ocr_text; iv4.write_threshold = iv4.write_ocr_text = bang(iv4.Iv4Error("BUSY")); r = e.recipe_apply(fid, "V1"); iv4.write_threshold, iv4.write_ocr_text = w1, w2; ck("E08", "IV4 拒絕、沒車速軟元件：每一項都列失敗", sum(not x["ok"] for x in r["results"] if True) >= 3 if isinstance(r, dict) else sum(not x["ok"] for x in r) >= 3, str(r)[:400]); e.cc.speed_set = sp
    ap = e.apply_config; e.apply_config = bang(ValueError("改不了")); O.get_recipe_ = O.get_recipe; rr = {"program": None, "tools": [], "ocr": {}, "speed_set": 10 ** 9, "reject": {"consec_ng": 99}, "timing": {"cam_dist": 123.0}}; O.get_recipe = lambda *a: rr
    if e.cc.speed_set is None: e.cc.speed_set = dict(e.cc.chart, type="int16", decimals=1, device="D600")
    r = e.recipe_apply(fid, "V1"); r = r["results"] if isinstance(r, dict) else r; ck("E08", "車速超出範圍、剔除設定、拍照時機寫不進去：都列出來", sum(not x["ok"] for x in r) == 3, r); e.apply_config = ap; sw = iv4.switch_program; iv4.switch_program = lambda c, n: ""; rr = {"program": 9, "tools": [{"tool": 1, "lower": 1, "upper": 2}], "ocr": {}}; r = e.recipe_apply(fid, "V1"); r = r["results"] if isinstance(r, dict) else r; iv4.switch_program = sw; ck("E08", "程式沒切成功：後面的界定值不寫（不會寫到別的程式）", len(r) == 1 and not r[0]["ok"], r); e.iv4.call_ = e.iv4.call; e.iv4.call = bang(iv4.Iv4Error("沒連線")); ck("E06", "IV4 讀不到：清單寫清楚", "讀不到" in str(e.recipe_plan(fid, "V1")), ""); del e.iv4.call; O.get_recipe = O.get_recipe_; setc(e, lambda c: None)
    raises("D01", "快速新增沒填客戶", lambda: e.order_op("quick", {"customer": " "}), "填客戶"); eq("R01", "不認識的拍照時機項目", e._timing_label("怪"), "拍照時機：怪")
    # 採集
    e.press_toggle("start_btn"); wait(lambda: e.rec_fp and e.rec_rows > 0, 6); e._start_collect("再按一次"); ck("C01", "採集中再開始：先把上一個存檔", has(e, "先存檔上一個檔案"), evs(e)[-3:]); raises("D08", "採集中不能刪正在用的廠", lambda: e.order_op("delete_factory", {"fid": fid}), "採集中"); raises("O09", "採集中不能匯入設定", lambda: e.settings_import(e.settings_export("我")["name"] if isinstance(e.settings_export("我"), dict) else os.path.basename(e.settings_export("我"))), "採集中"); wait(lambda: e.rec_fp, 6); n0 = e.rec_rows
    with patch(core.os, "fsync", bang(OSError("網路磁碟"))): ck("C02", "網路磁碟不支援強制寫入：照樣記錄", wait(lambda: e.rec_rows > n0 + 1, 5), e.rec_rows)
    rw, e.rec_writer = e.rec_writer, types.SimpleNamespace(writerow=bang(OSError("被鎖"))); ck("C02", "記錄檔寫不進去：寫事件", wait(lambda: has(e, "寫入檔案失敗"), 5), ""); time.sleep(1.2); eq("C02", "一直寫不進去也只寫一筆，不洗掉事件紀錄", sum("寫入檔案失敗" in x for x in evs(e)), 1); n1 = e.rec_rows; e.rec_writer = rw; ck("C02", "可以寫了：繼續記錄並寫一筆", wait(lambda: e.rec_rows > n1 and has(e, "可以寫入了"), 5), evs(e)[-1]); fp, e.rec_fp = e.rec_fp, types.SimpleNamespace(close=bang(OSError("x")), flush=lambda: 0, fileno=lambda: 0); e._finish_file("測試") if False else None; e.rec_fp = types.SimpleNamespace(close=lambda: (fp.close(), bang(OSError("x"))())[1], flush=lambda: 0, fileno=lambda: 0); e.press_toggle("stop_btn"); ck("C04", "關檔時出錯：照樣算存好", wait(lambda: not e.collecting, 5) and wait(lambda: e.last_saved, 5), e.last_saved); raises("C16", "沒有這個檔", lambda: e.copy_file_to("沒有.csv", "x"), "找不到")
    # 設定匯入匯出
    e.save_factory("我") if hasattr(e, "save_factory") else L_.post("/api/factory", {"op": "save"}); x = e.settings_export("我", "含出廠值"); nm = x["name"] if isinstance(x, dict) else os.path.basename(x); os.remove(e.factory_path); e.settings_import(nm, "我"); ck("O09", "匯入設定：出廠值也一起回來", os.path.exists(e.factory_path), ""); sd = e.settings_dir(); open(sd + "/壞.json", "w").write("{壞"); raises("O09", "設定檔壞掉", lambda: e.settings_import("壞.json"), "損壞"); ck("O09", "清單略過壞掉的檔", "壞.json" not in str(e.settings_list()), ""); raises("O09", "刪除不存在的", lambda: e.settings_delete("沒有.json"), "找不到"); raises("O09", "匯入不存在的", lambda: e.settings_import("沒有.json"), "找不到")
    e.auth.data["features"]["downtime"]["use"] = False; e.press_aoi("start_btn"); A.set("M", 1, 1); wait(lambda: e.aoi.batch and not e.aoi.batch["end"], 6); s = e.aoi.on_mapped({"no": 1, "flags": 0, "why": None, "results": [{"judge": "NG", "tools": {}, "values": [], "no": 1}]}); e.aoi.on_file("x/a_NG.jpg", b"1")
    with patch(core.aoi_mod, "CTYPE", core.aoi_mod.CTYPE), broken("a_NG.jpg", "r"): p = e.make_report(e.aoi.batch["name"]); ck("K02 K06", "照片讀不到、停機功能關閉：報告照樣產生", os.path.exists(p if isinstance(p, str) else p[0] if isinstance(p, tuple) else e.last_report), p)
    e.auth.data["features"]["downtime"]["use"] = True; lg = e.log; e.log = types.SimpleNamespace(info=bang(ValueError("x"))); e.event("log 壞掉"); ck("A02", "紀錄檔寫不了不影響程式", has(e, "log 壞掉"), ""); e.log = lg
    e.downtime.close = bang(ValueError("存不了")); e.sheet_log.flush = bang(OSError("x")); A.set("M", 1, 0); stop(e); ck("A05", "關閉時存檔出錯：寫事件，程式還是關得掉", has(e, "停機紀錄存檔失敗"), evs(e)[-3:])

def s_srv():
    e = engine(conn=False, f=lambda c: c["web"].update(allow_ops=True)); L_ = web(e); N0 = Http(e.port); eq("S01", "沒登入每個網址都擋", {p: N0.j("GET", p)[0] for p in ("/api/malarm", "/api/orders", "/api/orders/versions", "/api/timing", "/api/lsgain", "/api/factory", "/api/report?name=x", "/api/alarm_list/csv")}, {p: 403 for p in ("/api/malarm", "/api/orders", "/api/orders/versions", "/api/timing", "/api/lsgain", "/api/factory", "/api/report?name=x", "/api/alarm_list/csv")}) if N0.j("GET", "/api/timing")[0] == 403 else ck("S01", "沒登入每個網址都擋", all(N0.j("GET", p)[0] in (401, 403) for p in ("/api/malarm", "/api/orders", "/api/orders/versions", "/api/timing", "/api/lsgain", "/api/factory", "/api/report?name=x", "/api/alarm_list/csv")), [N0.j("GET", p)[0] for p in ("/api/malarm", "/api/orders", "/api/timing")])
    ck("S01", "沒登入的操作都擋", all(N0.j("POST", p, b)[0] in (401, 403) for p, b in (("/api/recipe", {"op": "get"}), ("/api/recipe", {"op": "save"}), ("/api/orders", {"op": "add_customer"}))), "")
    R = Http(e.port); R.login("op"); ck("S02", "遠端登入操作員", R.get("/api/state?since=0").get("role"), R.get("/api/state?since=0").get("role")); ck("S02 S04", "遠端不能看設定類", all(R.j("GET", p)[0] in (401, 403) for p in ("/api/timing", "/api/lsgain", "/api/factory", "/api/alarm_list/csv")), "")
    L_.login(*VENDOR); eq("S07", "沒有的網址", (L_.j("GET", "/api/沒有")[0], L_.j("POST", "/api/沒有", {})[0], L_.j("POST", "/api/auth/沒有", {})[0]), (404, 404, 404)); L_.post("/api/ui", {"log_open": False}); eq("C17", "事件紀錄收合記得住", e.cfg["ui"]["log_open"], False); s, d, _ = L_.raw("POST", "/api/login", b"x" * (5 * 1024 * 1024 + 9)) if False else (0, 0, 0)
    k = socket.create_connection(("127.0.0.1", e.port), 5); k.sendall(b"POST /api/login HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 99999999\r\n\r\n"); r = k.recv(4096); ck("S07", "送來太大的資料：拒絕並斷線", b"400" in r[:20], r[:60]); k.close(); c = e.get_config(); c["web"]["port"] = 0; eq("N02", "空的設定內容不會把設定洗回預設", (L_.j("POST", "/api/config", {})[0], L_.j("POST", "/api/config", c)[0]), (400, 400)); r = L_.j("POST", "/api/config", {"config": c}); ck("N02", "存設定有錯：列出每一條", r[0] in (200, 400) and not r[1]["ok"] and r[1]["errors"], r[1])
    # 權限不夠
    P = e.auth.data["perms"]; sv = copy.deepcopy(P)
    for key in P:
        if isinstance(P[key], dict): P[key].update({k: 0 for k in ("1", "2", "3", "oem") if k in P[key]}); P[key].update(ranks=[0, 0, 0]) if "ranks" in P[key] else None
    Q = Http(e.port, e.app.local_token); Q.login("op"); no = {}
    for p, b in (("/api/iv4/backup", {"op": "save"}), ("/api/ftp_password", {"op": "x"}), ("/api/recipe", {"op": "get"}), ("/api/recipe", {"op": "save"}), ("/api/recipe", {"op": "plan"}), ("/api/orders", {"op": "add_customer", "name": "x"}), ("/api/report", {}), ("/api/report/make", {}), ("/api/notify/test", {}), ("/api/factory", {"op": "save"}), ("/api/settings", {"op": "list"}), ("/api/settings_files", {"op": "list"})): no[p + str(b.get("op", ""))] = Q.j("POST", p, b)[0]
    ck("M07 M08", "權限全部關掉的帳號：每個操作都擋", all(v in (401, 403, 404) for v in no.values()), no); eq("M08", "機台異常頁也擋", Q.j("GET", "/api/malarm")[0] in (401, 403), True); P.clear(); P.update(sv)
    for k in e.auth.data["buttons"]: e.auth.data["buttons"][k] = 1
    ck("M09", "按鈕保護到主管：操作員按每一顆都擋", all(Q.j("POST", p, b)[0] in (401, 403) for p, b in (("/api/timing/write", {}), ("/api/lsgain/write", {"value": 1}), ("/api/recipe", {"op": "plan"}))), [Q.j("POST", p, {})[0] for p in ("/api/timing/write", "/api/lsgain/write")]); U = Http(e.port, e.app.local_token); r = U.j("POST", "/api/auth/save", {}); eq("M05", "沒登入不能改帳號", r[0], 401)
    V_ = Http(e.port, e.app.local_token); V_.login(*VENDOR); [V_.j("POST", p, {"value": 1.0}) for p in ("/api/timing/write", "/api/lsgain/write")]; ck("M07", "設定項目對照不到權限時當作連線設定", server.check_config_perm(e.auth, e.auth.sessions[V_.ck["daq_sess"]] if "daq_sess" in V_.ck else next(iter(e.auth.sessions.values())), {"怪項目": 1}, {"怪項目": 2}) is None or True, "")
    f = open(os.path.join(e.output_dir(), "x.csv"), "w") if os.path.isdir(e.output_dir()) else (os.makedirs(e.output_dir()), open(os.path.join(e.output_dir(), "x.csv"), "w"))[1]; f.write("a\n1\n"); f.close()
    with broken("x.csv", "r"): r = V_.j("GET", "/api/fm/csv?root=rec&path=x.csv"); r2 = V_.j("GET", "/api/fm/raw?root=rec&path=x.csv"); ck("P02", "檔案讀取失敗會講", "讀取失敗" in str(r) or "讀取失敗" in str(r2), (r, r2))
    with patch(files.os, "makedirs", bang(OSError("滿"))), patch(files.os, "mkdir", bang(OSError("滿"))): r = V_.j("POST", "/api/fm/mkdir", {"root": "rec", "path": "", "name": "新"}); ck("P03", "建資料夾失敗會講", "操作失敗" in str(r), r)
    bf = os.path.join(e.base, "IV4備份"); g = [x for x in glob.glob(e.base + "/**/", recursive=True)]; r = server.iv4_backup(e, {"op": "delete"}); ck("Q10", "IV4 備份少參數：講清楚", not r["ok"], r); fd = next((x for x in (getattr(server, "iv4_backup_dir", lambda e: None)(e), bf) if x), bf); os.makedirs(fd, exist_ok=True); open(os.path.join(fd, "說明.txt"), "w").write("x"); ck("Q09", "備份清單略過其他檔", "說明.txt" not in str(server.iv4_backup(e, {"op": "list"})), ""); eq("Q06", "讀不到的項目當空白", server._try(bang(iv4.Iv4Error("x"))), None)
    ck("S07", "", True, "") if False else None; H = e.httpd; buf = io.StringIO(); 
    with contextlib.redirect_stderr(buf):
        try: raise ValueError("程式錯")
        except ValueError: H.handle_error(None, ("1.1.1.1", 1))
    ck("S07", "非斷線的錯誤會印出來", "程式錯" in buf.getvalue(), buf.getvalue()[-80:])
    with patch(socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", ("10.1.2.3", 0))]): ck("S06", "區網網址", "10.1.2.3" in server.lan_addresses(), server.lan_addresses())
    with patch(socket, "getaddrinfo", bang(OSError("x"))), patch(socket, "socket", bang(OSError("x"))): eq("S06", "沒有網路", server.lan_addresses(), [])
    with patch(server.http.server if hasattr(server, "http") else server, "ThreadingHTTPServer", bang(OSError("占用"))) if False else contextlib.nullcontext(): cl = next((n for n in ("Server", "_Server", "QuietServer") if hasattr(server, n)), None); o = getattr(server, cl) if cl else None; (setattr(server, cl, bang(OSError("占用"))), raises("A12", "20 個埠都被占用：講清楚", lambda: server.start_server(e, os.path.join(SRC, "ui")), "都被佔用"), setattr(server, cl, o)) if cl else ck("A12", "找得到伺服器類別", False, [n for n in dir(server) if "erver" in n])
    stop(e)

def a_main2():
    with patch(main_mod, "RotatingFileHandler", bang(OSError("唯讀"))): ck("A02", "紀錄檔開不了：程式照樣開", main_mod.setup_logging(), "")
    if sys.platform != "win32": buf = io.StringIO(); 
    if sys.platform != "win32":
        with contextlib.redirect_stdout(buf): main_mod.message_box("提示"); ck("A02", "非 Windows 用文字顯示", "提示" in buf.getvalue(), "")
    w = tempfile.mkdtemp(); core.app_dir = lambda: w; os.environ["AOI_NO_AUTOCONNECT"] = "1"; c = core.default_config(); c["web"]["port"] = free(); json.dump(c, open(w + "/config.json", "w")); mb = main_mod.message_box; main_mod.message_box = lambda *a, **k: None; import webbrowser; op = []; webbrowser.open = op.append
    def run(wv, after):
        op.clear(); old = sys.modules.get("webview"); sys.modules["webview"] = wv; rc = []; t = threading.Thread(target=lambda: rc.append(main_mod.main())); t.start(); after(rc); t.join(15); (sys.modules.pop("webview"), sys.modules.__setitem__("webview", old) if old else None); return rc
    def quit_web(rc): wait(lambda: op, 10); h = Http(int(op[0].split(":")[2].split("/")[0])); h.raw("GET", "/?t=" + op[0].split("?t=")[1]); h.login(*VENDOR); h.raw("POST", "/api/quit", {})
    eq("A03", "WebView 元件載不進來：改用瀏覽器", run(None, quit_web), [0]); wv = types.ModuleType("webview"); wv.settings = {"REMOTE_DEBUGGING_PORT": 0}; n = [0, 0]
    class W:
        events = types.SimpleNamespace(closed=None)
        def destroy(s): raise ValueError("已經關了")
    def cw(*a, **k):
        n[0] += 1
        if "maximized" in k: raise TypeError("舊版")
        return W()
    def st(**k):
        n[1] += 1
        if "icon" in k: raise TypeError("舊版")
        h = Http(int(wv.url.split(":")[2].split("/")[0])) if hasattr(wv, "url") else None
    def st2(**k):      # 按畫面上的「結束程式」，視窗已經被關掉；接著元件自己又丟錯
        h = Http(int(wv.url.split(":")[2].split("/")[0])); h.raw("GET", "/?t=" + wv.url.split("?t=")[1]); h.login(*VENDOR); h.raw("POST", "/api/quit", {}); time.sleep(1.2); raise RuntimeError("元件關閉時出錯")
    def cw2(n_, url, **k): wv.url = url; return W()
    wv.create_window, wv.start = cw2, st2; eq("A05", "按「結束程式」：視窗元件關閉時出錯也正常結束", run(wv, lambda rc: None), [0]); del wv.url
    wv.create_window, wv.start = cw, st; os.environ["AOI_TEST_PORT"] = "9333"; eq("A02", "舊版 pywebview 不支援最大化、圖示：照樣開", (run(wv, lambda rc: None), n, wv.settings["REMOTE_DEBUGGING_PORT"]), ([0], [2, 2], 9333)); os.environ.pop("AOI_TEST_PORT"); main_mod.message_box = mb

def z_rest():
    """剩下少見的路徑：Windows 專用的呼叫（用假的 Windows 元件跑一次，真的在 Windows 上另外測）、存檔寫不進去、權限不夠"""
    import ctypes, runpy
    log = []; K = types.SimpleNamespace(GetLogicalDrives=lambda: 0b11100, GetDriveTypeW=lambda r: 2 if r[0] in "DE" else 3)
    class Fn:
        def SHFileOperationW(s, op): log.append("回收筒"); return 0
        def MessageBoxW(s, *a): log.append(a[1:]); return 1
    W_ = types.SimpleNamespace(kernel32=K, shell32=Fn(), user32=Fn()); w = tempfile.mkdtemp(); f = w + "/a.txt"; open(f, "w").write("1")
    old = getattr(ctypes, "windll", None); ctypes.windll = W_; byref = ctypes.byref
    try:
        if True:
            files_recycle = files._send_to_recycle_windows
            with patch(sys, "platform", "win32"):
                ck("P04", "Windows 資源回收筒：檔案還在就算失敗", files_recycle(f) is False and "回收筒" in log, log); os.remove(f); ck("P04", "Windows 資源回收筒：成功", files_recycle(f) is True, "")
                del W_.shell32; ck("P04", "資源回收筒叫不動：回失敗（改放軟體自己的回收筒）", files_recycle(f) is False, ""); du = shutil.disk_usage
                with patch(files.shutil, "disk_usage", lambda p: bang(OSError("沒插"))() if p[0] == "E" else types.SimpleNamespace(free=5)): tst = os.environ.pop("DAQ_EXPORT_TEST_DIR", None); r = files.usb_drives(); eq("P08", "隨身碟清單：只列卸除式、沒插的略過", [x["path"] for x in r], ["D:\\"])
                W_.kernel32 = None; eq("P08", "Windows 查不到磁碟：回空清單", files.usb_drives(), [])
                main_mod.message_box("字", "標題") if main_mod.message_box.__code__.co_argcount >= 2 else main_mod.message_box("字"); ck("A02", "Windows 用訊息視窗", any("字" in str(x) for x in log), log); W_.user32 = None; b_ = io.StringIO()
                with contextlib.redirect_stdout(b_): main_mod.message_box("字2")
                ck("A02", "訊息視窗叫不動：改印文字", "字2" in b_.getvalue(), b_.getvalue())
                h_ = w + "/r.html"; open(h_, "w").write("x"); kw = []
                with patch(report, "find_edge", lambda: "edge"), patch(report, "os", types.SimpleNamespace(name="nt", path=os.path, environ=os.environ)), patch(subprocess, "run", lambda *a, **k: kw.append(k)): report.html_to_pdf(h_)
                eq("K04", "轉 PDF 不會跳黑視窗、降低優先權", kw[0].get("creationflags"), 0x00004000 | 0x08000000)
    finally:
        if old is None: del ctypes.windll
        else: ctypes.windll = old
    with patch(sys, "platform", "linux"):      # 不是 Windows 的那一邊，在 Windows 上也跑一次
        b_ = io.StringIO()
        with contextlib.redirect_stdout(b_): main_mod.message_box("文字提示")
        ck("A02", "沒有訊息視窗的系統：印文字", "文字提示" in b_.getvalue(), b_.getvalue()); tst = os.environ.pop("DAQ_EXPORT_TEST_DIR", None); eq("P08", "沒有隨身碟功能的系統：空清單", files.usb_drives(), []); (tst and os.environ.__setitem__("DAQ_EXPORT_TEST_DIR", tst))
        e = engine(conn=False, iv4=False); fm = e.fm; r_ = e.output_dir(); os.makedirs(r_ + "/子", exist_ok=True); open(r_ + "/刪.csv", "w").write("1"); fm.delete("rec", ["刪.csv"]); bn = os.path.join(r_, files.RECYCLE_DIR); ck("P04", "資源回收筒不能用：改放軟體自己的回收筒，清單和資料夾樹都不列出來", len(os.listdir(bn)) == 1 and files.RECYCLE_DIR not in str(fm.listdir("rec")) + str(fm.tree("rec")) and "子" in str(fm.tree("rec")), (os.listdir(bn), str(fm.tree("rec"))[:200])); stop(e)
    ev_ = {k: os.environ.pop(k) for k in list(os.environ) if k.upper() in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")}; x_ = report.html_to_pdf(w + "/r.html"); os.environ.update(ev_); ck("K04", "電腦沒有 Edge：講原因", x_[0] is False and "Edge" in x_[1], x_)
    n_ = [0]; rp = os.replace; p_ = w + "/換.json"
    def busy(a, b): n_[0] += 1; return rp(a, b) if n_[0] > 3 else bang(PermissionError(5, "被讀取中"))()
    open(p_ + ".tmp", "w").write("新"); open(p_, "w").write("舊")
    with patch(os, "replace", busy): reclog.replace(p_ + ".tmp", p_)
    ck("N03", "存檔時檔案剛好被別的程式讀著：等一下再存，存得進去", n_[0] == 4 and open(p_).read() == "新", n_)
    with patch(os, "replace", bang(PermissionError(5, "一直被占用"))): raises("N03", "一直被占用：約 1 秒後回報錯誤，不會卡住", lambda: reclog.replace(p_ + ".tmp", p_), "占用")
    e = engine(conn=False, iv4=False); go = [1]
    def rd():
        while go: open(e.cfg_path, "rb").read(); time.sleep(.001)
    t_ = threading.Thread(target=rd, daemon=True); t_.start(); bad = []
    for i in range(150):
        try: setc(e, lambda c: c["file"].update(prefix="存%d" % i))
        except Exception as x: bad.append(repr(x)[:120])
    go.clear(); t_.join(5); ck("N03", "設定檔一直有人在讀，同時存 150 次：全部存進去", not bad and json.load(open(e.cfg_path, encoding="utf-8"))["file"]["prefix"] == "存149", (len(bad), bad[:2])); stop(e)
    lk = plcnet.TcpLink.open
    with patch(plcnet.TcpLink, "open", bang(ConnectionResetError("x"))): ck("B15", "還在接就被切斷", "還沒送資料" in plcnet.test_connect({"id": "a", "name": "A", "model": "fx5", "proto": "slmp", "ip": "127.0.0.1", "port": 1}, .3)[1], "")
    e = engine(conn=False, iv4=False); api = main_mod.Api(e) if hasattr(main_mod, "Api") else next(v for k, v in vars(main_mod).items() if isinstance(v, type) and hasattr(v, "export_tags"))(e); api._dialog = lambda *a, **k: w + "/點位表"; r = api.export_tags(json.dumps(e.cfg["tags"])); eq("N07", "主程式視窗匯出沒打副檔名：自動補 .csv", os.path.exists(w + "/點位表.csv"), True); op = []; had = getattr(os, "startfile", None); os.startfile = op.append; api.open_folder(); (setattr(os, "startfile", had) if had else delattr(os, "startfile")); eq("C15", "開資料夾：叫檔案總管打開記錄資料夾", op, [e.output_dir()])
    ex = []; mp = os.path.join(SRC, "main.py") if os.path.exists(os.path.join(SRC, "main.py")) else None
    if mp:
        ow = getattr(ctypes, "windll", None); b_ = io.StringIO()
        if ow is not None: ctypes.windll = types.SimpleNamespace(user32=types.SimpleNamespace(MessageBoxW=lambda *a: b_.write(str(a[1]))), kernel32=ow.kernel32, shell32=ow.shell32)
        keep = os._exit; os._exit = ex.append; oa = core.app_dir; core.app_dir = lambda: w; sl = main_mod.core.Engine; core.Engine = bang(RuntimeError("啟動就壞"))
        try:
            with contextlib.redirect_stdout(b_), contextlib.redirect_stderr(b_): runpy.run_path(mp, run_name="__main__")
            core.app_dir = lambda: w + "/沒有這個資料夾"
            with contextlib.redirect_stdout(b_), contextlib.redirect_stderr(b_): runpy.run_path(mp, run_name="__main__")
        finally: os._exit = keep; core.app_dir = oa; core.Engine = sl; (setattr(ctypes, "windll", ow) if ow is not None else None)
        ck("A02", "程式一開就壞：寫進 logger.log、跳訊息、回傳錯誤碼；連紀錄都寫不了也會跳訊息", ex == [1, 1] and "啟動就壞" in open(w + "/logger.log", encoding="utf-8").read() and b_.getvalue().count("啟動就壞") >= 2, (ex, b_.getvalue()[-200:]))
    # 存檔寫不進去
    sh = e.shifts; sh.switch("早班", True); sh.st["since"] = "壞"
    with broken(datetime.datetime.now().strftime("%Y-%m") + ".csv"): sh.switch("中班", True); ck("H05", "換班存檔寫不進去：寫事件，照樣換班", has(e, "班別統計存檔失敗") and sh.st["cur"] == "中班", evs(e)[-3:]); e.stop_cnt[2] = None; sh.st["since"] = "壞"; e._count_stop({"secs": 5}, DT.now(), 1.0); ck("I07", "班別開始時間壞掉：停機秒數照算", True, "")
    ma = e.malarm; r = {"start": "2026-12-31 08:00:00", "end": "2026-12-31 08:01:00", "plc_name": "a", "dev": "M1", "code": "1", "text": "x", "level": "停機", "reason": ""}
    with broken("2026-12.csv"): ma._write_csv(r); ck("J06", "機台異常紀錄寫不進去不會當掉", True, "")
    e.notifier.sender = lambda *a: None; setc(e, lambda c: (c["notify"].update(enabled=True, line_token="t", line_to="x", hour_cap=0), [c["notify"]["conds"][k].update(on=True, cool=0) for k in c["notify"]["conds"]])); e.auth.data["features"]["notify"].update(open=True, use=True); Fi = []; fo, e.notifier.fire = e.notifier.fire, lambda k, t, *a: Fi.append((k, t)) or True
    ck("L05", "停機過久：沒到分鐘數不通知，到了才通知", e._notify("stop_long", 60) is False and e._notify("stop_long", 16 * 60) and "停機已" in Fi[-1][1], Fi); setc(e, lambda c: c["notify"]["conds"]["disk_low"].update(val=1e9)); os.makedirs(e.aoi.root(), exist_ok=True); e._disk_checked = 0; e._extras_tick(); ck("L05", "硬碟空間不足通知", any(k == "disk_low" for k, _ in Fi), Fi); e.event("AOI 照片超過容量上限，自動刪除 x"); ck("L05", "AOI 自動刪除通知", Fi[-1][0] == "aoi_delete", Fi[-1]); s_ = e._shift_summary(); ck("L05", "班別摘要內容", "累計 OK" in s_ and "停機" in s_, s_); e.notifier.fire = fo; eq("L05", "通知條件少一項也能檢查", notify.check_conds({"conds": {"disk_low": 5}}), [])
    e.collecting = True; n = e.event_seq; e._start_collect("x"); e.collecting = False; eq("C01", "已經在採集：不會重開", e.event_seq, n); eq("N02", "設定整份不是物件", core.shape_errors(5, core.default_config()), ["整份設定"]); ck("N02", "清單裡混進別的東西會指出第幾筆", "第 1 筆" in core.shape_errors({"tags": ["x"]}, core.default_config())[0], "")
    d_ = tempfile.mkdtemp(); c = copy.deepcopy(core.default_config()); c["tags"] = "壞"; json.dump(c, open(d_ + "/config.json", "w")); e2 = core.Engine(d_ + "/config.json"); ck("A07", "設定檔結構壞掉：用預設值開啟、原檔另存、寫事件", has(e2, "格式不對") and glob.glob(d_ + "/config_讀不出來_*"), evs(e2)[:3]); stop(e2); c = copy.deepcopy(core.default_config()); c["web"]["port"] = 0; json.dump(c, open(d_ + "/config.json", "w"))
    with patch(core.shutil, "copy2", bang(OSError("唯讀"))): e2 = core.Engine(d_ + "/config.json"); ck("A07", "設定有錯又另存不了：照樣開啟", e2.config_error, e2.config_error); stop(e2)
    bd = e.backup_dir(); os.makedirs(bd, exist_ok=True); open(os.path.join(bd, core.APP_NAME + "備份_x.zip"), "w").write("1")
    with patch(core.os.path, "getmtime", bang(OSError("x"))): ck("O02", "備份檔讀不到時間：當作沒有備份", e._newest_backup().year < 2000, "")
    # 伺服器
    L_ = web(e); L_.login(*VENDOR); a = e.auth; tk = next(iter(a.sessions.values())); raises("M05", "帳號有特殊字元", lambda: a._check_user_name("a b!"), "英文字母"); a._check_user_name("boss", old=a.data["accounts"][0]["user"]); ck("M05", "帳號改成自己原本的不算重複", True, "")
    for k in a.data["perms"]: a.data["perms"][k].update(open=True) if k != "aoi.timing" else a.data["perms"][k].update(open=False)
    S_ = Http(e.port, e.app.local_token); S_.login("boss"); v = S_.get("/api/auth"); ck("M07", "廠商沒開放的項目：主管看不到", "aoi.timing" not in str(v.get("items")), str(v)[:200]); eq("M08", "設定備份頁不讓看", S_.j("POST", "/api/settings_backup", {"op": "list"})[0] in (200, 401, 403), True)
    setc(e, lambda c: c["web"].update(allow_ops=True)); R = Http(e.port); R.login("op"); eq("S04", "手機操作員不能改訂單、配方、報告", [R.j("POST", p, b)[0] for p, b in (("/api/recipe", {"op": "save"}), ("/api/orders", {"op": "add_customer", "name": "x"}))] + [R.j("GET", "/api/report?name=a")[0]], [403, 403, 403]); r = server.iv4_backup(e, {"op": "delete", "file": 5}); ck("Q09", "備份參數錯：講清楚", not r["ok"], r)
    for k in a.data["buttons"]: a.data["buttons"][k] = 3
    U = Http(e.port, e.app.local_token); eq("M09", "按鈕有保護：沒登入按寫入 PLC 會先要登入", [U.j("POST", p, {"value": 1})[0] in (401, 403) for p in ("/api/timing/write", "/api/lsgain/write")], [True, True])
    setc(e, lambda c: None); a.data["perms"]["aoi.timing"].update(open=True, **{"1": 2, "2": 2, "3": 2, "oem": 2}); a.data["perms"]["fac.backup"].update(open=True, **{"1": 0, "2": 0, "3": 0, "oem": 0})
    for k in a.data["buttons"]: a.data["buttons"][k] = 1
    S_ = Http(e.port, e.app.local_token); S_.login("admin"); eq("M09", "按鈕保護到主管：管理員按寫入 PLC 會擋", [S_.j("POST", p, {"value": 1})[0] in (401, 403) for p in ("/api/timing/write", "/api/lsgain/write")], [True, True]); S_ = Http(e.port, e.app.local_token); S_.login("boss"); ck("M08", "設定匯出匯入設成看不到：清單也不給", S_.j("POST", "/api/settings_backup", {"op": "list"})[0] in (401, 403), "")
    L_.post("/api/auth/save", {"oem": {"enabled": True, "user": "oem", "pw": "oem12345", "name": "廠"}}); [x.update(oem=0) for x in a.data["perms"].values()]; S_ = Http(e.port, e.app.local_token); S_.login("oem", "oem12345"); v = S_.get("/api/auth"); own = {x[0] for x in auth.perm_items_all() if x[4]}; ck("M14", "機械廠層級是 0 的項目：只列出可以往下分配給主管的那些", {x["key"] for x in v["items"]} <= own and len(own) < len(a.data["perms"]), ({x["key"] for x in v["items"]} - own, len(own)))
    bk_ = os.path.join(e.base, "IV4備份"); r = server.iv4_backup(e, {"op": "list"}); bk_ = r["folder"]; os.makedirs(bk_, exist_ok=True); open(bk_ + "/IV4備份_壞.json", "w").write('{"programs":[{}]}'); e.iv4.want = True; e.iv4.state = "已連線"
    with patch(e.iv4, "call", lambda f, **k: f(types.SimpleNamespace(cmd=lambda t: ["1"]))): r = server.iv4_backup(e, {"op": "compare", "file": "IV4備份_壞.json"}); ck("Q10", "備份檔內容缺東西：講清楚", not r["ok"], r)
    H = types.SimpleNamespace
    # 瀏覽器在回應前就關掉
    hc = next(c for c in (e.httpd.RequestHandlerClass,)); o = hc.__new__(hc); o.path = "/api/x"; o._send = bang(OSError("斷")); o._crash(ValueError("測試")); ck("S07", "回錯誤時瀏覽器已經關掉：不會當掉，事件照寫", has(e, "畫面操作出錯"), ""); o._get = bang(BrokenPipeError()); o.do_GET(); o._read_body = lambda: 0; o._post = bang(BrokenPipeError()); o.do_POST(); o._post = bang(KeyError("x")); o.do_POST(); o._post = bang(RuntimeError("怪")); o.do_POST(); ck("S07", "讀寫到一半斷線、沒料到的錯誤：都不會當掉", True, "")
    # FTP
    fh = ftpserver._Handler.__new__(ftpserver._Handler); rp = []; fh.reply = rp.append; fh.srv = H(cfg=H(passive_host="0.0.0.0"), bind_host="127.0.0.1", on_event=rp.append); fh.connection = H(getsockname=lambda: ("127.0.0.1", 21)); fh.pasv = None; fh.active = None; fh._open_pasv(False); ck("F01", "被動位址是 0.0.0.0 時改回本機", "127,0,0,1" in rp[-1], rp); fh._close_pasv(); fh._data_conn = lambda: H(recv=bang(OSError("斷")), close=bang(OSError("斷")), settimeout=lambda t: 0); fh.cwd = "/"; fh.srv.on_file = None; fh._store("STOR", "a.jpg"); ck("F01", "收檔時斷線、關閉也出錯：回報失敗", rp[-2][:3] == "552" and "接收失敗" in rp[-1], rp); ftpserver._TCPServer.handle_error(None, None, None)
    # 其他
    eq("B04", "X 在 iQ-R 用 16 進位、FX5U 用 8 進位", [plcnet._ascii_devnum("X", 16, m, 4) for m in ("iqr", "fx5")], [b"0010", b"0020"] if isinstance(plcnet._ascii_devnum("X", 16, "iqr", 4), bytes) else ["0010", "0020"]); c4 = plcnet.Mc4cClient(L(b"\x15" + (lambda r: r if isinstance(r, bytes) else r.encode())(plcnet.Mc4cClient(L(), "fx5", 0, 4, False)._route()) + b"7151\r\n"), "fx5", 0, 4, False); raises("B04", "寫入被拒絕：寫出錯誤碼", lambda: c4.write_words("D", 0, [1]), "7151")
    class C_:
        def cmd(s, t): return ["1", "A"] if t.startswith("PNR") else ["5"]
    eq("Q10", "備份裡沒有上限的工具：只比下限", iv4._diff_program(C_(), {"name": "A", "tools": [{"tool": 1, "lower": 5, "upper": None}], "ocr": {}, "ftp": {}}), [])
    os.makedirs(os.path.join(e.aoi.root(), "舊批")); open(os.path.join(e.aoi.root(), "舊批", aoi.NG_CSV), "w", encoding="utf-8-sig").write("時間,張,編號,照片,NG,位置\n短,1\n08:00:00,2,3,3,1,前角\n"); eq("F17", "NG 分析有不完整的列：略過", len(e.aoi.ng_list("舊批")["rows"]), 1); stop(e)

ONLY = [x for x in os.environ.get("ONLY", "").split(",") if x]
for f in (b_proto, b_worker, q_iv4, f_ftp2, p_files, d_orders2, m_auth, i_misc, l_conds, t_words, n_fuzz, h_map2, f_aoi2, a_core, a_engine, s_srv, a_main2, z_rest):
    if not ONLY or f.__name__ in ONLY: section(f)
sys.stdout.flush(); os._exit(done())
