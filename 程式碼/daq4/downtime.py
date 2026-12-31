# -*- coding: utf-8 -*-
"""AOI生產優化系統 停機紀錄（v4.1 步驟 5）

採集中，車速為 0 超過「停機判斷秒數」→ 記一筆停機（開始時間 = 車速變 0 的時間）。
畫面跳出「停機中，請選擇原因」；按「稍後再填」或沒填，原因記「未填原因」。
車速恢復 → 這筆結束，寫進每月一個 CSV：停機紀錄\\停機紀錄_YYYYMM.csv。
"""
import csv
import datetime
import io
import os
import threading

import reclog

# v4.3：全系統唯一的停機原因清單（機台異常清單、OEE 計畫停機都用它）
DEFAULT_REASONS = ["換單／換版", "缺紙", "卡紙", "清潔印刷版", "機械故障", "休息／用餐", "缺墨", "電氣異常", "其他"]
HEADER = ["編號", "開始", "結束", "停機秒數", "原因", "客戶", "廠", "版號"]


def default_downtime():
    return {"threshold_s": 60, "reasons": list(DEFAULT_REASONS), "folder": "停機紀錄"}


def _fmt(t):
    return t.strftime("%Y-%m-%d %H:%M:%S") if t else ""


class DowntimeTracker:
    def __init__(self, get_cfg, base_dir, on_event, notify=None):
        self.get_cfg = get_cfg
        self.base = base_dir
        self.on_event = on_event
        self.notify = notify
        self.lock = threading.Lock()
        self.zero_since = None   # 車速變 0 的時間
        self.cur = None          # 進行中的停機
        self.records = []        # 本月（含進行中）
        self.month = None
        self.seq = 0
        self.long_sent = False
        self._load_month(datetime.datetime.now().strftime("%Y%m"))   # 重開程式，本月的紀錄還是看得到

    def _cfg(self):
        c = default_downtime()
        c.update(self.get_cfg() or {})
        return c

    def folder(self):
        f = str(self._cfg().get("folder") or "停機紀錄")
        return f if os.path.isabs(f) else os.path.join(self.base, f)

    def _month_path(self, month):
        return os.path.join(self.folder(), "停機紀錄_%s.csv" % month)

    def _load_month(self, month):
        if self.month == month:
            return
        self.month = month
        self.records = []
        p = self._month_path(month)
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.reader(f))[1:]
                bad = 0
                for r in rows:
                    if not r:
                        continue                   # 空白列
                    try:
                        self.records.append({"id": int(r[0]), "start": r[1], "end": r[2], "secs": int(float(r[3] or 0)),
                                             "reason": r[4], "customer": r[5] if len(r) > 5 else "",
                                             "factory": r[6] if len(r) > 6 else "", "version": r[7] if len(r) > 7 else ""})
                    except (ValueError, IndexError):
                        bad += 1                   # 只略過壞掉的那一列，其他照讀
                self.seq = max([self.seq] + [x["id"] for x in self.records])
                if bad:
                    self.on_event("停機紀錄有 %d 列看不懂，已略過；%s" % (bad, reclog.keep_broken(p)), "記錄")
                    self._save()                   # 已留原檔，下次開啟不用再講一次
            except (OSError, ValueError, csv.Error) as e:
                self.on_event("讀取停機紀錄失敗：%s；%s" % (e, reclog.keep_broken(p)), "記錄")

    def _save(self):
        os.makedirs(self.folder(), exist_ok=True)
        p = self._month_path(self.month)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(HEADER)
            for r in self.records:
                if r.get("end"):
                    w.writerow([r["id"], r["start"], r["end"], r["secs"], r["reason"] or "未填原因",
                                r.get("customer", ""), r.get("factory", ""), r.get("version", "")])
        reclog.replace(tmp, p)

    def feed(self, speed, running, now, order=None, auto_reason=None):
        """每次讀 PLC 呼叫。running = 採集中；speed = 線速度（None = 讀不到）
        auto_reason＝當下「停機」等級機台異常的停機原因：有就自動帶入，操作員不用選"""
        thr = float(self._cfg().get("threshold_s", 60) or 60)
        ended = None
        started = None
        long_msg = None
        auto_set = None
        with self.lock:
            stopped = running and speed is not None and float(speed) <= 0
            if stopped:
                if self.zero_since is None:
                    self.zero_since = now
                if self.cur is None and (now - self.zero_since).total_seconds() >= thr:
                    self._load_month(self.zero_since.strftime("%Y%m"))
                    self.seq += 1
                    o = order or {}
                    self.cur = {"id": self.seq, "start": _fmt(self.zero_since), "end": "", "secs": 0, "reason": "",
                                "customer": o.get("customer", ""), "factory": o.get("factory", ""), "version": o.get("version", "")}
                    self.records.append(self.cur)
                    self.long_sent = False
                    started = self.cur
                if self.cur is not None:
                    self.cur["secs"] = int((now - self.zero_since).total_seconds())
                    if auto_reason and not self.cur["reason"]:
                        self.cur["reason"] = auto_reason
                        self.cur["auto"] = True
                        auto_set = auto_reason
                    if self.notify and not self.long_sent:
                        long_msg = self.cur["secs"]
            else:
                if self.cur is not None:
                    self.cur["end"] = _fmt(now)
                    self.cur["secs"] = int((now - self.zero_since).total_seconds())
                    ended = dict(self.cur)
                    self.cur = None
                    try:
                        self._save()
                    except OSError as e:
                        self.on_event("停機紀錄存檔失敗：%s" % e, "記錄")
                self.zero_since = None
        if started:
            self.on_event("停機：車速為 0 已 %d 秒（%s 開始）" % (thr, started["start"]), "記錄")
        if auto_set:
            self.on_event("停機原因自動帶入機台異常的原因：%s" % auto_set, "記錄")
        if ended:
            self.on_event("停機結束：%s～%s，共 %s，原因：%s" % (ended["start"], ended["end"], fmt_secs(ended["secs"]),
                                                       ended["reason"] or "未填原因"), "記錄")
        if long_msg is not None and self.notify:
            if self.notify("stop_long", long_msg):
                self.long_sent = True

    def close(self, now=None):
        """程式關閉：停機中的先結束、存檔，不然那一筆會不見"""
        if self.cur is not None:
            self.feed(None, False, now or datetime.datetime.now())

    def set_reason(self, rid, reason):
        reason = str(reason or "").strip()[:40]
        with self.lock:
            for r in self.records:
                if r["id"] == int(rid):
                    r["reason"] = reason or "未填原因"
                    if r.get("end"):
                        self._save()
                    break
            else:
                raise ValueError("找不到這筆停機紀錄")
        self.on_event("停機原因：%s（%s 開始）" % (reason or "未填原因", r["start"]), "記錄")

    def snapshot(self):
        with self.lock:
            cur = dict(self.cur) if self.cur else None
            recent = [dict(r) for r in self.records[-20:]][::-1]
        return {"current": cur, "need_reason": bool(cur and not cur["reason"]), "recent": recent,
                "stopped": cur is not None,
                "reasons": list(self._cfg().get("reasons") or DEFAULT_REASONS)}

    def between(self, t0, t1):
        """報告用：時間範圍內的停機（文字時間比較，格式相同）"""
        with self.lock:
            return [dict(r) for r in self.records if r["start"] <= t1 and (r["end"] or "9") >= t0]

    def csv_bytes(self, month=None):
        month = month or datetime.datetime.now().strftime("%Y%m")
        p = self._month_path(month)
        if os.path.exists(p):
            with open(p, "rb") as f:
                return f.read()
        out = io.StringIO()
        csv.writer(out).writerow(HEADER)
        return out.getvalue().encode("utf-8-sig")


def fmt_secs(s):
    s = int(s)
    if s < 60:
        return "%d 秒" % s
    if s < 3600:
        return "%d 分 %d 秒" % (s // 60, s % 60)
    return "%d 小時 %d 分" % (s // 3600, s % 3600 // 60)
