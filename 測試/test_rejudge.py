# -*- coding: utf-8 -*-
"""v4.2 人工複判、順序異常數量（不連 PLC，直接驅動 AoiManager）"""
import sys, os, time, tempfile, csv, datetime, io
import os; sys.path.insert(0, os.environ.get("DAQ4", "/home/claude/daq4"))
import aoi, core
PASS = []
def ok(c, m):
    if not c:
        print("  FAIL", m); raise SystemExit(1)
    PASS.append(m); print("  OK", m)

work = tempfile.mkdtemp(prefix="rj_")
cfg = core.default_config()["aoi"]
cfg.update(folder=os.path.join(work, "img"), name="測試機", capacity_gb=500)
cfg["position"] = dict(cfg["position"], enabled=False)
evs = []
M = aoi.AoiManager(lambda: cfg, work, lambda m, c="": evs.append(m), lambda: [])
M.start_batch("測試")
t0 = datetime.datetime.now()
M.on_sheet_count(100, now=t0)
def sheet(no, judges, t):
    time.sleep(0.05)
    M.on_sheet_count(no)
    time.sleep(0.05)
    for i, j in enumerate(judges):
        M.on_file("/IV4_%05d_%03d_%s_x.jpeg" % (no, i, j), b"\xff\xd8jpg")
    time.sleep(0.05)
for k, js in enumerate([["OK", "OK"], ["OK", "NG"], ["OK", "OK"]]):
    sheet(101 + k, js, t0 + datetime.timedelta(seconds=k + 1))
time.sleep(0.05); M.on_sheet_count(104)
with M.lock:
    M._finalize_all_locked()
b = M.snapshot()["batch_counts"]
ok(b["ok"] == 2 and b["ng"] == 1, "原本 2 OK、1 NG：%s" % b)
s1 = next(s for s in M.sheets if s.no == 101); s2 = next(s for s in M.sheets if s.no == 102)
v = M.rejudge(s1.sid, "NG", "操作員")
b = M.snapshot()["batch_counts"]
ok(v["judge"] == "NG" and v["iv4"] == "OK" and v["manual"] == "NG", "OK 紙改判 NG")
ok(b["ok"] == 1 and b["ng"] == 2 and b["rejudged"] == 1, "數量立即重算：%s" % b)
ok(any(r["seq"] == s1.seq for r in M.ng_list()["rows"]), "改判 NG 後出現在 NG 分析")
v = M.rejudge(s2.sid, "OK", "操作員")
b = M.snapshot()["batch_counts"]
ok(b["ok"] == 2 and b["ng"] == 1 and b["rejudged"] == 2, "NG 紙改判 OK：%s" % b)
ok(not any(r["seq"] == s2.seq for r in M.ng_list()["rows"]), "改判 OK 後從 NG 分析拿掉")
v = M.rejudge(s1.sid, None, "主管")
b = M.snapshot()["batch_counts"]
ok(v["manual"] is None and v["judge"] == "OK" and b["ok"] == 3 and b["ng"] == 0 and b["rejudged"] == 1, "還原 IV4 判定：%s" % b)
v = M.rejudge(s2.sid, "NG")
ok(v["manual"] is None and M.snapshot()["batch_counts"]["rejudged"] == 0, "改回跟 IV4 一樣就等於還原")
try:
    M.rejudge(s1.sid, "XX"); ok(False, "錯誤的判定要拒絕")
except ValueError:
    ok(True, "錯誤的判定拒絕")
try:
    M.rejudge(99999, "OK"); ok(False, "找不到的紙要拒絕")
except ValueError:
    ok(True, "不是本批的紙拒絕")
p = os.path.join(M.batch["path"], aoi.REJUDGE_CSV)
rows = list(csv.reader(io.open(p, encoding="utf-8-sig")))
ok(rows[0][:4] == ["改判時間", "紙張序號", "紙張計數", "IV4 判定"] and len(rows) == 5 and rows[1][6] == "操作員", "人工複判.csv 記錄改判時間、原判定和帳號")
ok(sum("人工複判" in (e[0] if isinstance(e, tuple) else e) for e in evs) == 4, "事件紀錄有 4 筆人工複判")
# 順序異常不算 OK
cfg["position"] = {"enabled": True, "shots": 3, "action": "alarm",
                   "masters": [{"master": 0, "order": 1, "name": "前角"}, {"master": 1, "order": 2, "name": "糊面"}, {"master": 2, "order": 3, "name": "後角"}]}
sheet(105, ["OK", "OK"], t0 + datetime.timedelta(seconds=10))  # 只拍 2 張，應為 3 張
time.sleep(0.05); M.on_sheet_count(106)
with M.lock:
    M._finalize_all_locked()
b = M.snapshot()["batch_counts"]
s5 = next(s for s in M.sheets if s.no == 105)
ok(s5.seq_err and b.get("seq") == 1 and b["ok"] == 2, "順序異常的紙算到順序異常，不算 OK：%s" % b)
view = M._sheet_view(s5)
ok(view["order"] == ["前角", "糊面", "後角"], "畫面拿到應有的拍攝順序")
M.rejudge(s5.sid, "OK", "主管")
b = M.snapshot()["batch_counts"]
ok(b.get("seq") == 0 and b["ok"] == 3, "順序異常的紙人工判為 OK：%s" % b)
M.shutdown()
print("全部通過：%d 項" % len(PASS))
