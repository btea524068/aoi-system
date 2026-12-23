import os, json, time, threading, urllib.request, http.cookiejar
LOG = []
class FileDialog: OPEN = 10; FOLDER = 20; SAVE = 30
class _Ev:
    def __init__(self): self.h = []
    def __iadd__(self, f): self.h.append(f); return self
class Window:
    def __init__(self, title, url, **kw):
        self.title, self.url, self.kw = title, url, kw
        self.events = type("E", (), {})(); self.events.closed = _Ev()
    def create_file_dialog(self, kind, **kw):
        LOG.append(("dialog", kind, kw))
        return {30: (os.environ["WV_SAVE"],), 20: (os.environ["WV_DIR"],)}.get(kind)
    def destroy(self): LOG.append(("destroy",))
W = []
def create_window(title, url, **kw):
    w = Window(title, url, **kw); W.append(w); return w
def start(**kw):
    w = W[0]; LOG.append(("start", kw))
    # 模擬 WebView2 載入頁面：用 token 取得本機身分
    jar = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    op.open(w.url).read()
    who = json.loads(op.open(w.url.split("/?")[0] + "/api/whoami").read())
    api = w.kw["js_api"]
    res = {"role": who["role"], "title": w.title, "maximized": w.kw.get("maximized"),
           "folder": api.browse_folder(), "export": api.export_tags(json.dumps([{"device": "D1", "name": "a", "type": "int16", "decimals": 1}]))}
    open(os.environ["WV_OUT"], "w").write(json.dumps(res, ensure_ascii=False))
    for f in w.events.closed.h: f()   # 使用者關閉視窗
