# -*- coding: utf-8 -*-
"""開一個完整的程式（引擎＋網頁伺服器），接模擬的 PLC、IV4"""
import os, json, tempfile, copy
from flib import *
import core, server, sim_mc, sim_iv4, plcnet
AOI_P, GLUE_P = free(), free()
A, G = sim_mc.Memory("fx5"), sim_mc.Memory("iqr")
SRV = [sim_mc.start_server(A, "slmp", AOI_P, "127.0.0.1"), sim_mc.start_server(G, "slmp", GLUE_P, "127.0.0.1")]
IV_P = free(); sim_iv4.start(IV_P, "127.0.0.1"); IV = sim_iv4.STATE
def base_cfg(w, mode="link", **kw):
    c = core.default_config(); c["run_mode"] = mode; c["plc"].update(poll_ms=200, timeout_ms=1000)
    c["plcs"][0].update(ip="127.0.0.1", port=AOI_P); c["plcs"][1].update(ip="127.0.0.1", port=GLUE_P)
    c["file"]["folder"] = os.path.join(w, "rec"); c["aoi"]["folder"] = os.path.join(w, "img"); c["report"].update(pdf=False, auto=False)
    c["ftp"].update(port=free(), enabled=False); c["iv4"].update(ip="127.0.0.1", port=IV_P); c["web"]["port"] = free(); c["backup"]["on"] = False
    c["shift"]["remind"] = False
    for k, v in kw.items():
        c[k].update(v) if isinstance(v, dict) else c.__setitem__(k, v)
    return c
def engine(mode="link", conn=True, iv4=False, f=None, w=None, **kw):
    w = w or tempfile.mkdtemp(prefix="aoi_"); c = base_cfg(w, mode, **kw)
    c["ui"].update(plc_on=conn, iv4_on=iv4)
    if f: f(c)
    p = os.path.join(w, "config.json"); json.dump(c, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    e = core.Engine(p); e.w = w
    if conn: assert wait(lambda: e.state == "已連線" and e.data), e.plc_status()
    if iv4: assert wait(lambda: e.iv4.state == "已連線"), e.iv4.last_error
    return e
def web(e):
    h, port, app = server.start_server(e, os.path.join(D, "ui")); e.httpd = h; e.app = app; e.port = port
    return Http(port, app.local_token)
def setc(e, f):
    c = e.get_config(); f(c); e.apply_config(c, quiet=True)
def evs(e): return [x["msg"] for x in e.events]
def has(e, *w): return any(all(x in m for x in w) for m in evs(e))
def stop(e):
    if getattr(e, "httpd", None): e.httpd.shutdown(); e.httpd.server_close()
    e.shutdown()
