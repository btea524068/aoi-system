# -*- coding: utf-8 -*-
import os, sys, json, time, tempfile, socket, http.client, threading, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
D = os.environ.get("DAQ4") or os.path.abspath(os.path.join(HERE, "..", "..", "程式碼", "daq4"))
sys.path.insert(0, D); sys.path.insert(0, HERE)
SRC = D if os.path.exists(D + "/server.py") else os.path.abspath(os.path.join(HERE, "..", "..", "程式碼", "daq4"))   # 測從 EXE 拆出來的程式（只有 .pyc）時，原始碼看這裡
OUT = os.path.abspath(os.environ.get("FOUT", "/tmp/fout")); os.makedirs(os.path.join(OUT, "圖"), exist_ok=True)
from flist import ITEMS
_f = open(os.path.join(OUT, "證據_%s.jsonl" % (os.path.basename(sys.argv[0]).split(".")[0] + os.environ.get("UT", ""))), "w", encoding="utf-8")
BAD = []; N = [0]
FUNCS = set(); APIS = set(); LINES = set()     # 這次真的執行到的函式、打過的網址（給 fcheck.py 核對有沒有漏）
def _watch():
    m = getattr(sys, "monitoring", None)
    if not m: return
    def start(code, off):
        f = code.co_filename
        if f.startswith(D) or (SRC != D and os.sep not in f and os.path.exists(os.path.join(SRC, f))): FUNCS.add("%s:%s" % (os.path.basename(f), code.co_qualname))
        return m.DISABLE
    def line(code, no):
        f = code.co_filename
        if f.startswith(D) or (SRC != D and os.sep not in f and os.path.exists(os.path.join(SRC, f))): LINES.add((os.path.basename(f), no))
        return m.DISABLE
    m.use_tool_id(3, "aoi"); m.register_callback(3, m.events.PY_START, start); m.register_callback(3, m.events.LINE, line); m.set_events(3, m.events.PY_START | m.events.LINE)
_watch()
custs = lambda o: o.snapshot()["customers"]
facs = lambda o, c: next(x for x in custs(o) if x["id"] == c)["factories"]

def ck(i, what, cond, got="", shot=""):
    """一筆證據：清單編號、檢查什麼、實際看到什麼、過不過"""
    for k in i.split():
        assert k in ITEMS, k
        _f.write(json.dumps({"id": k, "what": what, "ok": bool(cond), "got": str(got)[:600], "shot": shot, "t": time.strftime("%H:%M:%S")}, ensure_ascii=False) + "\n")
    _f.flush(); N[0] += 1
    if not cond:
        BAD.append((i, what, str(got)[:300])); print("  ✗", i, what, "｜實際：", str(got)[:300], flush=True)
    return bool(cond)
def eq(i, what, got, want, shot=""):
    return ck(i, what, got == want, "%r" % (got,) if got == want else "%r，應為 %r" % (got, want), shot)
def raises(i, what, fn, word=""):
    try:
        r = fn()
    except Exception as e:
        return ck(i, what, word in str(e), "%s" % e)
    return ck(i, what, False, "沒有擋下來：%r" % (r,))
def wait(fn, t=8.0, step=0.05):
    end = time.monotonic() + t
    while time.monotonic() < end:
        try:
            r = fn()
        except Exception:
            r = None
        if r:
            return r
        time.sleep(step)
    return None
def free(udp=False):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM if udp else socket.SOCK_STREAM); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
def section(fn):
    if os.environ.get("SEC") and fn.__name__ not in os.environ["SEC"].split(","): return      # 只跑指定的段落
    t = time.time()
    try:
        fn()
    except Exception:
        BAD.append((fn.__name__, "測試程式例外", traceback.format_exc()[-900:])); print("  ✗ 例外", fn.__name__, traceback.format_exc()[-900:], flush=True)
    print("%-14s %.1fs" % (fn.__name__, time.time() - t), flush=True)
def done():
    json.dump({"funcs": sorted(FUNCS), "apis": sorted(APIS), "lines": sorted(LINES)}, open(os.path.join(OUT, "涵蓋_%s.json" % (os.path.basename(sys.argv[0]).split(".")[0] + os.environ.get("UT", ""))), "w", encoding="utf-8"), ensure_ascii=False)
    print("證據 %d 筆，不過 %d 筆" % (N[0], len(BAD)), flush=True); _f.close()
    return 1 if BAD else 0
class Http:
    """像瀏覽器一樣帶 cookie 的用戶端"""
    def __init__(self, port, token=None, host="127.0.0.1"):
        self.host, self.port, self.ck = host, port, {}
        if token:
            self.ck["daq_local"] = token
    def raw(self, method, path, body=None, hdr=None):
        c = http.client.HTTPConnection(self.host, self.port, timeout=30); APIS.add(method + " " + path.split("?")[0])
        h = {"Cookie": "; ".join("%s=%s" % x for x in self.ck.items())}; h.update(hdr or {})
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode(); h["Content-Type"] = "application/json"
        import urllib.parse
        c.request(method, urllib.parse.quote(path, safe="/?&=%:+"), body, h); r = c.getresponse(); d = r.read()
        for v in r.headers.get_all("Set-Cookie") or []:
            k, _, x = v.split(";")[0].partition("="); self.ck[k] = x
            if not x: self.ck.pop(k)
        c.close(); return r.status, d, r.headers
    def j(self, method, path, body=None, hdr=None):
        s, d, _ = self.raw(method, path, body, hdr)
        try: return s, json.loads(d.decode("utf-8") or "{}")
        except ValueError: return s, d
    def get(self, p): return self.j("GET", p)[1]
    def post(self, p, b=None): return self.j("POST", p, b if b is not None else {})[1]
    def login(self, u, p="12345678"): return self.j("POST", "/api/login", {"user": u, "password": p})
VENDOR = ("siong", "siongtech106")
