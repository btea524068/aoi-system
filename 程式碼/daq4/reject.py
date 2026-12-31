# -*- coding: utf-8 -*-
"""AOI生產優化系統 剔除與警報（v4.3）

捆數與張數只讀糊箱機，不寫（2026-12-19 阿量定案）：
  每捆張數、目前捆內張數、總捆數、強制排出信號（可不填）。
  目前張數變回 0（或變小）＝這捆結束（滿捆或強制排出），之後算下一捆。讀取有間隔，滿捆前最後幾張沒看到的會補算（v4.4.9）。
  總捆數變回 0（或變小）＝不管誤按、換單、換班，這批存檔、另開新批（只換捆的記錄）。
AOI 判完的紙先排進「路上」的佇列；糊箱機計數每 +1 就從佇列前面拿一張 → 知道它是第幾捆的第幾張。
路上幾張紙 ＝ AOI 到計數光電距離 ÷（紙幅＋紙間隙），畫面顯示用；佇列自然就是路上的紙。
警報：連續 NG、最近 N 張 NG 率、未檢查 → 警報輸出 ON（保持），可要求停機；按「警報復歸」才 OFF。

兩種模式（v4.4.4，run_mode）：
  solo 單機：不算捆數，只有警報，另外列出最近有問題的紙。
  link 連線：讀糊箱機，上面那一套。
"""
import csv
import io
import threading
import time
from collections import deque



def default_reject():
    return {"consec_ng": 5, "rate_n": 500, "rate_pct": 3.0,
            "stop_on_alarm": False, "action": "reject"}


def default_reject_dev():
    # 糊箱機（R04EN，SLMP）：每捆張數 D400、目前張數 D402、總捆數 D404、強制排出 M410（2026-12-19 示意圖）
    return {"size_dev": "glue:D400", "in_dev": "glue:D402", "total_dev": "glue:D404",
            "eject_dev": "glue:M410", "dev_type": "uint16",
            "out_reject": "aoi:M60", "out_alarm": "aoi:M61", "out_stop": "aoi:M62", "pulse_s": 1.0}


def default_road():
    return {"distance": 5600.0, "gap": 123.2, "paper_src": "version", "paper_dev": ""}


def road_sheets(distance, paper, gap):
    try:
        pitch = float(paper) + float(gap)
        return float(distance) / pitch if pitch > 0 else None
    except (TypeError, ValueError):
        return None


class RejectTracker:
    """writer(kind, on, pulse)：kind = reject / alarm / stop，由主程式寫到 PLC（沒設定軟元件就不寫）"""

    def __init__(self, get_cfg, get_dev, on_event, writer=None, notify=None, linked=None, on_close=None):
        self.get_cfg = get_cfg
        self.get_dev = get_dev
        self.on_event = on_event
        self.writer = writer
        self.notify = notify
        self.linked = linked or (lambda: True)      # 連線模式＝讀糊箱機算捆數
        self.on_close = on_close                    # 一捆結束（存「每捆紀錄」用）
        self.lock = threading.Lock()
        self.alarm = None
        self.batch = ""
        self.batch_since = time.strftime("%H:%M:%S")
        self._reset_locked(first=True)

    def _reset_locked(self, first=False):
        self.bundle = {"no": 1, "count": 0, "ng": 0, "ng_at": [], "first": None, "last": None, "size": None}
        self.history = deque(maxlen=300)
        self.window = deque()
        self.consec = 0
        self.stats = {"bundles": 0, "rejected": 0, "alarms": 0, "ejected": 0}
        self.bad = deque(maxlen=100)      # 最近有問題的紙
        self.pipe = deque()       # 路上的紙：(seq, ng, pos文字)
        self.g_in = self.g_total = self.g_size = None
        self.eject_seen = self.eject_on = False
        self.polls, self.close_poll = 0, 0
        self.steps = deque(maxlen=30)     # 最近每讀一次多了幾張
        self.batch_since = time.strftime("%Y-%m-%d %H:%M:%S")
        self.marks = []           # 「總捆數歸零，另開新批」的分隔線
        if not first:
            self.alarm = None

    # ---- 數值
    def _cfg(self):
        c = default_reject()
        c.update(self.get_cfg() or {})
        return c

    def _dev(self):
        d = default_reject_dev()
        d.update(self.get_dev() or {})
        return d

    def reset(self, batch=""):
        with self.lock:
            self._reset_locked()

    def on_batch(self, batch):
        """AOI 換批次：捆的記錄不清（停車再啟動，同一捆要接著數）"""
        self.batch = batch or ""

    def _new_batch_locked(self):
        """只換捆的記錄；路上的紙、警報、NG 率照舊，不然後面的 NG 會對到別張"""
        self.bundle = {"no": 1, "count": 0, "ng": 0, "ng_at": [], "first": None, "last": None, "size": self.g_size}
        self.history = deque(list(self.history)[:50], maxlen=300)
        self.stats = {"bundles": 0, "rejected": 0, "alarms": 0, "ejected": 0}
        self.batch_since = time.strftime("%Y-%m-%d %H:%M:%S")
        self.marks = [time.strftime("%H:%M:%S")]

    # ---- 糊箱機
    def on_glue(self, size, in_count, total, eject):
        """每次讀 PLC 呼叫（沒設定的給 None）"""
        if not self.linked():
            return
        closed, newbatch = [], None
        with self.lock:
            self.polls += 1
            # 強制排出信號只看 OFF→ON；剛換完捆才看到的是上一捆的，不能算到下一捆
            if eject and not self.eject_on and self.polls - self.close_poll > 1:
                self.eject_seen = True
            self.eject_on = bool(eject)
            if size:
                self.bundle["size"] = int(size)
                self.g_size = int(size)
            if in_count is not None:
                in_count = int(in_count)
                zero = total is not None and self.g_total is not None and total < self.g_total      # 總捆數歸零，下面處理
                if self.g_in is None:
                    self.bundle["count"] = in_count      # 開程式時這捆已經數到第幾張
                elif zero:
                    pass
                elif in_count < self.g_in or (total or 0) - (self.g_total or total or 0) >= 2:
                    # 兩次讀取中間換捆了：歸零前最後幾張沒看到，滿捆的要補算，不然後面每一捆都會差掉
                    left = max(0, (self.g_size or 0) - self.g_in)
                    fast = max(self.steps or [0]) * 2 + 2      # 讀一次的時間最多可能過幾張
                    full = bool(self.g_size) and not self.eject_seen and left + in_count <= fast
                    skip = max(0, (total or 0) - (self.g_total or total or 0) - 1)      # 中間整捆都沒看到
                    if full or skip:
                        self._consume_locked(left)
                    if self.bundle["count"]:
                        closed.append(self._close_locked("滿捆" if full or skip or not (self.eject_seen or self.g_size) else "強制排出"))
                    for _ in range(min(skip, 100) if self.g_size else 0):
                        self._consume_locked(self.g_size)
                        closed.append(self._close_locked("滿捆"))
                    self.eject_seen = False
                    self.close_poll = self.polls
                    self._consume_locked(in_count)       # 新的一捆已經數到的紙
                elif in_count > self.g_in:
                    self.steps.append(in_count - self.g_in)
                    self._consume_locked(in_count - self.g_in)
                self.g_in = in_count
            if total is not None:
                if self.g_total is not None and total < self.g_total:
                    if self.bundle["count"]:
                        closed.append(self._close_locked("換批前"))
                    old = (self.stats["bundles"], self.g_total)
                    self._new_batch_locked()
                    self._consume_locked(in_count or 0)
                    newbatch = old
                self.g_total = total
                if total:
                    self.bundle["no"] = total
        if newbatch:
            self.on_event("糊箱機總捆數歸零：上一批（第 1～%s 捆）已存檔，另開新批" % newbatch[1], "AOI")
        for row in closed:
            self._after_close(row)

    def _consume_locked(self, k):
        b = self.bundle
        for _ in range(int(k)):
            b["count"] += 1
            if self.pipe:
                seq, ng, pos = self.pipe.popleft()
                if b["first"] is None:
                    b["first"] = seq
                b["last"] = seq
                if ng:
                    b["ng"] += 1
                    b["ng_at"].append({"at": b["count"], "seq": seq, "pos": pos})

    # ---- AOI
    def on_sheet(self, seq, ng, now=None, pos="", unchecked=False):
        """AOI 一張紙判定完成（未檢查也算有問題）"""
        c = self._cfg()
        bad = bool(ng or unchecked)
        alarm_new = None
        with self.lock:
            text = pos or ("未檢查" if unchecked else "")
            if self.linked():
                self.pipe.append((seq, bad, text))
                while len(self.pipe) > 5000:
                    self.pipe.popleft()
            if bad:
                self.bad.appendleft({"seq": seq, "pos": text, "result": "未檢查" if unchecked else "NG", "time": time.strftime("%H:%M:%S")})
            if bad:
                self.consec += 1
            else:
                self.consec = 0
            n = max(1, int(c["rate_n"]))
            self.window.append(1 if bad else 0)
            while len(self.window) > n:
                self.window.popleft()
            if self.alarm is None:
                if int(c["consec_ng"]) > 0 and self.consec >= int(c["consec_ng"]):
                    alarm_new = ("consec", "連續 NG %d 張" % self.consec)
                elif len(self.window) >= n and self.rate() > float(c["rate_pct"]):
                    alarm_new = ("rate", "最近 %d 張 NG 率 %.1f%%（上限 %g%%）" % (n, self.rate(), float(c["rate_pct"])))
            if alarm_new:
                self.alarm = alarm_new[1]
                self.stats["alarms"] += 1
        if alarm_new:
            self._raise(alarm_new[0], alarm_new[1])

    def seq_alarm(self, text):
        """AOI「未檢查」要亮警報"""
        with self.lock:
            if self.alarm is not None:
                return
            self.alarm = text
            self.stats["alarms"] += 1
        self._raise("seq", text)

    def rate(self):
        return 100.0 * sum(self.window) / len(self.window) if self.window else 0.0

    # ---- 動作
    def _raise(self, kind, text):
        c = self._cfg()
        self.on_event("AOI 警報：%s" % text, "AOI")
        self._write("alarm", True)
        if c.get("stop_on_alarm"):
            self._write("stop", True)
            self.on_event("警報要求停機（停機要求 ON）", "AOI")
        if self.notify:
            self.notify({"consec": "consec_ng", "rate": "ng_rate", "seq": "seq_err"}[kind], text)

    def alarm_reset(self, who=""):
        with self.lock:
            was = self.alarm
            self.alarm = None
            self.consec = 0
            self.window.clear()
        self._write("alarm", False)
        self._write("stop", False)
        self.on_event("警報復歸%s%s" % ("（%s）" % was if was else "", "：" + who if who else ""), "AOI")

    def _close_locked(self, end):
        b = self.bundle
        c = self._cfg()
        act = c.get("action", "reject")
        rej = bool(b["ng"]) and act == "reject"
        row = {"no": b["no"], "first": b["first"], "last": b["last"], "count": b["count"], "size": b.get("size"),
               "ng": b["ng"], "ng_at": list(b["ng_at"]), "end": end,
               "result": "將剔除" if rej else ("警報" if b["ng"] and act != "reject" else "通過"),
               "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.history.appendleft(row)
        self.stats["bundles"] += 1
        if end == "強制排出":
            self.stats["ejected"] += 1
        if rej:
            self.stats["rejected"] += 1
        self.bundle = {"no": b["no"] + 1, "count": 0, "ng": 0, "ng_at": [], "first": None, "last": None,
                       "size": b.get("size")}
        return row

    def _after_close(self, row):
        self._finish_bundle(row)
        if self.on_close:
            self.on_close(row)

    def _finish_bundle(self, row):
        if not row["ng"]:
            return
        where = "、".join(str(x["at"]) for x in row["ng_at"])
        if row["result"] != "將剔除":
            self.on_event("第 %d 捆第 %s 張有問題（%s）" % (row["no"], where, row["result"]), "AOI")
            if self._cfg().get("action") == "stop":
                self._write("stop", True)
            return
        ok = self._write("reject", True, pulse=float(self._dev().get("pulse_s", 1.0) or 1.0))
        with self.lock:
            row["result"] = "已剔除" if ok else "將剔除"
        self.on_event("第 %d 捆第 %s 張有問題 → %s" % (row["no"], where,
                                                "整捆剔除（剔除信號 ON）" if ok else "要整捆剔除（沒有設定剔除信號，請人工剔除）"), "AOI")
        if self.notify:
            self.notify("reject", "第 %d 捆（%d 張）第 %s 張有問題，整捆剔除" % (row["no"], row["count"], where))

    def _write(self, kind, on, pulse=None):
        if not self.writer:
            return False
        try:
            return bool(self.writer(kind, on, pulse))
        except Exception as e:  # noqa
            self.on_event("剔除／警報信號寫入失敗：%s" % e, "AOI")
            return False

    # ---- 畫面
    def snapshot(self, recent=30, road=None):
        c = self._cfg()
        with self.lock:
            b = dict(self.bundle)
            b["ng_at"] = list(b["ng_at"])
            link = self.linked()
            return {"linked": link, "bad": list(self.bad)[:50],
                    "bundle": b, "size": self.g_size, "in": self.g_in if link else None, "total": self.g_total if link else None,
                    "consec": self.consec, "consec_limit": int(c["consec_ng"]),
                    "rate": round(self.rate(), 2), "rate_limit": float(c["rate_pct"]), "rate_n": int(c["rate_n"]),
                    "window": len(self.window), "alarm": self.alarm, "stats": dict(self.stats),
                    "recent": list(self.history)[:recent], "since": self.batch_since, "marks": list(self.marks),
                    "pipe": len(self.pipe), "road": road}

    def csv_bytes(self):
        with self.lock:
            rows = list(self.history)
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["捆號", "張數", "NG 張數", "有問題的張（捆內第幾張）", "紙張序號", "結束方式", "結果", "時間"])
        for r in reversed(rows):
            w.writerow([r["no"], r["count"], r["ng"], "、".join(str(x["at"]) for x in r["ng_at"]),
                        "、".join(str(x["seq"]) for x in r["ng_at"]), r["end"], r["result"], r["time"]])
        return out.getvalue().encode("utf-8-sig")
