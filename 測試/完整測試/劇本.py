# -*- coding: utf-8 -*-
"""照片對位、剔除、糊面學習：固定的劇本跑一遍，每一步的結果跟「標準答案.json」一字不差（標準答案逐項看過才存）"""
import sheetmap, reject, flap, tempfile, copy
def smap():
    out = {}
    class W:
        def __init__(s, k0=1000): s.c = [100.0]; s.ev = []; s.m = sheetmap.ShotMapper(s.ev.append, clock=lambda: s.c[0]); s.recs = []; s.wr = 5; s.t = 40; s.te = 0; s.r = k0 + s.t - 1; s.log = []; s.p = 0
        def blk(s): return [s.wr % 32768, s.t % 32768, s.te, 0, 0, 0, 0, 0] + sum((list(x) for x in s.recs[::-1][:32]), []) + [0] * (4 * max(0, 32 - len(s.recs)))
        def res(s, n=1, gap=.02, j="OK"):
            for _ in range(n): s.c[0] += gap; s.r += 1; s.m.on_result({"no": s.r % 32768, "judge": j})
        def sheet(s, n=3, flags=0): s.recs.append((s.wr + 1, s.t % 32768, n, flags)); s.wr += 1; s.t += n
        def poll(s, stopped=False, dt=.1):
            s.c[0] += dt; o = s.m.on_plc(s.blk(), s.m.snap(), stopped); m = s.m; s.log.append([[(x["no"], [r and r["no"] for r in x["results"]], x["why"]) for x in o], m.k, m.sure, m.bad[:], [len(m.win), len(m.long), len(m.gaps), len(m.queue)], s.ev[s.p:]]); s.p = len(s.ev)
        def run(s, k, n=3, lost=0):
            for _ in range(k): s.sheet(n); s.res(n - lost); lost = 0; s.c[0] += .08; s.poll()
    w = W(); w.poll(); w.poll(); w.res(1); w.t += 1; w.poll(); w.run(4); out["靜止開機、第一筆判定對位"] = w.log
    w = W(); w.res(1); w.t += 1; w.poll(); w.poll(); w.run(14); w.run(1, lost=1); w.run(24); out["少一次觸發：抓到並修回"] = w.log
    w = W(); w.res(1); w.t += 1; w.poll(); w.poll(); w.run(3); w.res(2); w.poll(); w.run(12); out["有人手動觸發 IV4"] = w.log
    w = W(); w.res(1); w.t += 1; w.poll(); w.poll(); w.run(3); w.m.on_stats({"trig_err": 5}); w.poll(); w.sheet(3); w.res(1); w.m.on_stats({"trig_err": 7}); w.poll(); w.run(12); w.m.on_stats({"trig_err": 1}); w.run(2); w.m.on_stats({"trig_err": 2}); w.poll(); out["IV4 觸發錯誤次數增加、歸零"] = w.log
    w = W(); w.res(1); w.t += 1; w.poll(); w.poll(); w.run(3); w.te = 2; w.sheet(3); w.res(3); w.poll(); w.run(12); out["PLC 拍照表來不及"] = w.log
    w = W(); w.res(1); w.t += 1; w.poll(); w.poll(); w.run(2); [w.sheet(3) for _ in range(40)]; w.res(120, .001); w.poll(); w.run(2); out["讀太慢漏讀 8 筆"] = w.log + [w.m.dropped]
    w = W(); w.res(1); w.t += 1; w.poll(); w.poll(); w.run(3); [(w.sheet(3), w.poll(dt=.3)) for _ in range(12)]; w.res(36, .01); w.poll(); w.run(3); out["判定一直沒來：等 3 秒才放棄"] = w.log
    w = W(); w.res(1); w.t += 1; w.poll(); w.poll(); w.run(3); w.sheet(6); w.res(3); [w.poll(True, .7) for _ in range(5)]; w.run(3); out["停止檢查靜止 2 秒核對"] = w.log
    w = W(); w.res(1); w.t += 1; w.poll(); w.poll(); w.run(2); w.t = 3; w.recs = []; w.wr = 0; w.poll(); w.res(1); w.t += 1; w.poll(); w.run(3); out["PLC 重新上電"] = w.log
    w = W(32760 - 45); w.res(1); w.t += 1; w.poll(); w.poll(); w.run(12); out["編號過 32767 循環"] = w.log
    w = W(); [(w.sheet(3), w.res(3), w.c.__setitem__(0, w.c[0] + .08), w.poll()) for _ in range(9)]; out["機台已經在跑才開程式"] = w.log
    w = W(); [(w.sheet(3), w.res(3), w.poll(dt=.0)) for _ in range(16)]; out["紙太近看不出來：提醒停 2 秒"] = w.log
    w = W(); w.poll(); w.sheet(4); [w.poll(dt=1.5) for _ in range(6)]; out["一直沒有判定：6 秒後判還沒對位"] = w.log
    w = W(); w.res(1); w.t += 1; w.poll(); w.poll(); w.run(3); w.r -= 900; [(w.sheet(3), w.res(3), w.c.__setitem__(0, w.c[0] + .08), w.poll()) for _ in range(30)]; out["IV4 重新上電編號跳掉"] = w.log
    w = W(); w.te = 65535; w.res(1); w.t += 1; w.poll(); w.poll(); w.run(2); w.te = 1; w.poll(); w.run(6); out["來不及次數過 65535"] = w.log
    w = W(); w.poll(); w.poll(); w.sheet(3); w.poll(); w.c[0] += 6; w.res(3); w.poll(); w.run(6); out["紙動了 6 秒才有第一筆判定：不能直接當對準"] = w.log
    w = W(); w.poll(); w.poll(); w.sheet(3); w.poll(); w.c[0] += 1; w.res(3); w.poll(); w.run(4); out["紙動了 1 秒就有第一筆判定：對準"] = w.log
    w = W(); w.poll()
    for _ in range(16): w.sheet(3); w.res(2); w.poll(dt=.01); w.res(1, .01); w.c[0] += .08
    w.poll(); out["機台在跑、判定慢一張，一開始估太小：自己修回來"] = w.log
    out["旗標文字"] = [sheetmap.flag_text(k) for k in range(8)]; return out
def srej():
    out = {}; ev = []; wr = []; nt = []; cl = []; cfg = {"consec_ng": 3, "rate_n": 10, "rate_pct": 40, "action": "reject", "stop_on_alarm": True}; t = reject.RejectTracker(lambda: cfg, lambda: {"pulse_s": .5}, lambda m, c="": ev.append(m), writer=lambda k, on, p=None: wr.append([k, on, p]) or True, notify=lambda k, x: nt.append([k, x]), on_close=lambda r: cl.append(r["no"])); L = []
    def st(name): s = copy.deepcopy(t.snapshot()); [s.pop(k) for k in ("since", "marks", "road")]; [r.pop("time") for r in s["recent"]]; [r.pop("time") for r in s["bad"]]; L.append([name, s, ev[:], wr[:], nt[:], cl[:]]); ev.clear(); wr.clear(); nt.clear(); cl.clear()
    st("剛開"); t.on_glue(10, 4, 7, 0); st("開程式時這捆已經 4 張"); [t.on_sheet(k, k in (2, 9), pos="前角") for k in range(1, 13)]; st("AOI 判 12 張，2、9 有問題"); t.on_glue(10, 7, 7, 0); st("數到 7"); t.on_glue(10, 1, 8, 0); st("滿捆換捆，補算沒看到的 3 張"); t.on_glue(10, 4, 8, 0); t.on_glue(10, 4, 8, 1); t.on_glue(10, 0, 9, 1); st("強制排出"); t.on_glue(10, 1, 9, 1); t.on_glue(10, 2, 9, 0); [t.on_sheet(k, True) for k in (13, 14)]; st("連續 2 張"); t.on_sheet(15, False, unchecked=True); st("第 3 張未檢查：連續 3 張警報＋停機"); t.on_sheet(16, True); t.alarm_reset("王"); st("復歸"); t.seq_alarm("未檢查 1 張"); t.seq_alarm("再一次"); st("未檢查警報只亮一次"); t.alarm_reset()
    cfg["consec_ng"] = 0; [t.on_sheet(20 + k, k % 2 == 0) for k in range(10)]; st("NG 率"); cfg["action"] = "alarm"; [t.on_glue(10, k, 9, 0) for k in (5, 8, 9)]; t.on_glue(10, 0, 10, 0); st("只警報"); cfg["action"] = "stop"; [t.on_glue(10, k, 10, 0) for k in (4, 8)]; t.on_glue(10, 1, 11, 0); st("停機"); [t.on_sheet(40 + k, k == 3) for k in range(30)]; t.on_glue(10, 3, 14, 0); st("中間兩捆沒看到"); t.on_glue(10, 2, 0, 0); st("總捆數歸零，路上的紙還在"); t.on_glue(10, 6, 1, 0); st("新的一批"); t.on_glue(None, 0, 2, 0); t.writer = None; cfg["action"] = "reject"; [t.on_sheet(90 + k, True) for k in range(2)]; [t.on_glue(10, k, 2, 0) for k in (3, 6, 9)]; t.on_glue(10, 0, 3, 0); st("沒有設定剔除信號"); [t.on_glue(10, k, 3, 0) for k in (5, 6, 7)]; t.on_glue(10, 3, 4, 0); st("慢慢讀的時候 7 張跳到 3 張"); t.on_glue(10, 4, 4, 0); t.on_glue(10, 4, 4, 1); t.on_glue(10, 0, 5, 1); [t.on_glue(10, k, 5, 1) for k in (1, 2, 3)]; [t.on_glue(10, k, 5, 0) for k in (4, 5, 6, 7, 8, 9)]; t.on_glue(10, 0, 6, 0); st("上一捆的強制排出信號還 ON 著：下一捆照樣是滿捆"); [t.on_glue(10, k, 6, 0) for k in (1, 2, 3)]; t.on_glue(10, 0, 7, 0); t.on_glue(10, 1, 7, 1); [t.on_glue(10, k, 7, 0) for k in range(2, 10)]; t.on_glue(10, 0, 8, 0); st("換捆後才看到的排出信號不算到下一捆"); t.reset(); st("清除"); [t.on_glue(10, k, 3, 0) for k in range(8)]; t.on_glue(10, 3, 4, 0); st("一次只多 1 張，7 跳到 3：不可能是滿捆，算強制排出（信號沒看到）"); out["剔除"] = L
    e2 = []; F = []; q = tempfile.mkdtemp() + "/f.json"; mk = lambda: flap.FlapLearner(q, lambda m, *a: e2.append(m)); f = mk(); fs = lambda n, r=None: (F.append([n, r, f.snapshot(), f.want(), f.key, e2[:]]), e2.clear())
    [fs("第 %d 次量 %s" % (i, v), f.feed(v, i, "A", 10.0)) for i, v in enumerate((300, 350, 0, 351, 356.5, 350, 349, 350, 350, 350))]; fs("沒讀到", f.feed(None, 3, "A", 10.0)); f = mk(); fs("重開程式：基準還在"); [fs("變長 %d" % i, f.feed(380, 20 + i, "A", 10.0)) for i in range(8)]; fs("換版號", f.feed(380, 40, "B", 10.0)); f = mk(); fs("換版號後重開：要重學"); [f.feed(200 + d, 50 + i, "B", 10.0) for i, d in enumerate((0, 1, 9, 1, 0, 1, 0, 1, 0))]; fs("差太多不學，穩了才學"); f.relearn("按了重新學"); fs("重新學"); out["糊面學習"] = F; return out
