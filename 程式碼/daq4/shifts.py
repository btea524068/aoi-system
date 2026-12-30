# -*- coding: utf-8 -*-
"""AOI生產優化系統 v4.3 班別、當日總計、OEE

班別：預設 3 班（早 08–16、中 16–00、夜 00–08），名稱和時間可設；頂部「班別」手動換班。
  - 每班數量從「實際按換班的那一刻」切開。
  - 時間到了還沒換班 → due＝True（頂部閃黃色），事件紀錄寫一筆（每班只寫一次）。
  - 選了跟時間不符的班 → 回傳提示，可「仍用這一班」，不鎖操作。
當日總計：每天換日時間（預設 00:00）自動歸零，跟班別分開算。
OEE ＝ 稼動率 × 性能 × 良率
  稼動率 ＝ 運轉時間 ÷（班別時間 − 計畫停機）
  性能   ＝ 實際張數 ÷（運轉時間 × 標準車速）
  良率   ＝ OK 張數 ÷ 總張數（NG、未檢查都算不良）
狀態存在 shifts_state.json（程式重開接著算）；每班結束存一筆到 班別統計\\YYYY-MM.csv。
"""
import csv
import datetime
import json
import os
import threading

FIELDS = ("sheets", "ok", "ng", "unchecked", "miss", "stop_s", "plan_stop_s", "photos")


def default_shift():
    return {"count": 3, "list": [{"name": "早班", "start": "08:00", "end": "16:00", "on": True},
                                 {"name": "中班", "start": "16:00", "end": "00:00", "on": True},
                                 {"name": "夜班", "start": "00:00", "end": "08:00", "on": True}],
            "remind": True, "mismatch": True, "day_reset": "00:00"}


def default_oee():
    return {"std_speed": 360, "planned": ["換單／換版", "休息／用餐"]}


def hm(s):
    h, m = str(s).strip().split(":")
    h, m = int(h), int(m)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError
    return h * 60 + m


def check_cfg(sh, oee):
    errs = []
    lst = [x for x in (sh.get("list") or [])][:max(1, min(3, int(sh.get("count", 3) or 3)))]
    if not lst:
        errs.append("班別至少要一班")
    names = set()
    for i, x in enumerate(lst):
        n = str(x.get("name", "")).strip()
        if not n or len(n) > 10:
            errs.append("第 %d 班名稱要 1～10 個字" % (i + 1))
        if n in names:
            errs.append("班別名稱「%s」重複" % n)
        names.add(n)
        try:
            hm(x.get("start"))
            hm(x.get("end"))
        except (ValueError, AttributeError):
            errs.append("第 %d 班時間格式要 HH:MM" % (i + 1))
    try:
        hm(sh.get("day_reset", "00:00"))
    except (ValueError, AttributeError):
        errs.append("當日總計換日時間格式要 HH:MM")
    try:
        v = float((oee or {}).get("std_speed", 360))
        if not 1 <= v <= 2000:
            raise ValueError
    except (TypeError, ValueError):
        errs.append("標準車速要 1～2000 張/分")
    return errs


def _in(t, start, end):
    """t、start、end 都是一天裡的分鐘；跨午夜也可以"""
    if start == end:
        return True
    if start < end:
        return start <= t < end
    return t >= start or t < end


def _blank():
    return {k: 0 for k in FIELDS}


def oee_of(c, span_s, std_speed):
    """c＝計數 dict；span_s＝這段時間總秒數"""
    plan = c.get("plan_stop_s", 0)
    stop = c.get("stop_s", 0)
    avail_base = max(1.0, span_s - plan)
    run = max(0.0, span_s - stop)          # stop_s 含計畫停機
    a = min(1.0, run / avail_base) if avail_base > 0 else 0.0
    p = min(1.0, c.get("sheets", 0) / (run / 60.0 * std_speed)) if run > 0 and std_speed else 0.0
    q = c.get("ok", 0) / c["sheets"] if c.get("sheets") else 0.0
    return {"avail": round(a * 100, 1), "perf": round(p * 100, 1), "quality": round(q * 100, 1),
            "oee": round(a * p * q * 100, 1), "run_min": round(run / 60.0, 1)}


class Shifts:
    def __init__(self, get_cfg, base, event, get_oee=None):
        self.get_cfg = get_cfg
        self.get_oee = get_oee or (lambda: default_oee())
        self.base = base
        self.event = event
        self.lock = threading.RLock()
        self.path = os.path.join(base, "shifts_state.json")
        self.folder = os.path.join(base, "班別統計")
        self.st = {"cur": None, "since": None, "c": _blank(), "day": None, "day_c": _blank(), "due_logged": "",
                   "hist": []}
        self._load()

    # ---- 設定
    def cfg(self):
        c = default_shift()
        c.update(self.get_cfg() or {})
        return c

    def shift_list(self):
        c = self.cfg()
        n = max(1, min(3, int(c.get("count", 3) or 3)))
        return [x for x in c["list"][:n] if x.get("on", True)]

    def expected(self, now=None):
        """依時間應該是哪一班"""
        now = now or datetime.datetime.now()
        t = now.hour * 60 + now.minute
        for x in self.shift_list():
            try:
                if _in(t, hm(x["start"]), hm(x["end"])):
                    return x["name"]
            except (ValueError, KeyError):
                pass
        return None

    def _day_key(self, now):
        try:
            r = hm(self.cfg().get("day_reset", "00:00"))
        except ValueError:
            r = 0
        d = now - datetime.timedelta(minutes=r)
        return d.strftime("%Y-%m-%d")

    # ---- 檔案
    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            for k in self.st:
                if k in d:
                    self.st[k] = d[k]
            for k in ("c", "day_c"):
                b = _blank()
                b.update(self.st[k] or {})
                self.st[k] = b
        except (OSError, ValueError):
            pass

    def _save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.st, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            pass

    # ---- 換班
    def switch(self, name, force=False, who="", now=None):
        """手動換班；選的班跟時間不符且沒 force → 回傳 {"mismatch": 應該是哪班}，不換"""
        now = now or datetime.datetime.now()
        names = [x["name"] for x in self.shift_list()]
        if name not in names:
            raise ValueError("沒有這個班別：%s" % name)
        exp = self.expected(now)
        if self.cfg().get("mismatch", True) and exp and exp != name and not force:
            return {"ok": False, "mismatch": exp}
        with self.lock:
            old = self.st["cur"]
            if old and old != name:
                self._close_shift(now)
            if old != name:
                self.st["cur"] = name
                self.st["since"] = now.strftime("%Y-%m-%d %H:%M:%S")
                self.st["c"] = _blank()
                self.st["due_logged"] = ""
            self._save()
        msg = "換班：%s → %s%s" % (old or "（無）", name, "（跟時間不符，仍用這一班）" if exp and exp != name else "")
        self.event(msg + ("，" + who if who else ""), "操作")
        return {"ok": True}

    def _close_shift(self, now):
        c = dict(self.st["c"])
        since = self.st["since"]
        try:
            span = (now - datetime.datetime.strptime(since, "%Y-%m-%d %H:%M:%S")).total_seconds()
        except (TypeError, ValueError):
            span = 0
        o = oee_of(c, span, float(self.get_oee().get("std_speed", 360)))
        row = dict(c, name=self.st["cur"], since=since, until=now.strftime("%Y-%m-%d %H:%M:%S"), **o)
        self.st["hist"].insert(0, row)
        self.st["hist"] = self.st["hist"][:7 * 3 + 3]
        try:
            os.makedirs(self.folder, exist_ok=True)
            p = os.path.join(self.folder, now.strftime("%Y-%m") + ".csv")
            new = not os.path.exists(p)
            with open(p, "a", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["班別", "開始", "結束", "張數", "OK", "NG", "未檢查", "停機(分)", "計畫停機(分)",
                                "稼動率%", "性能%", "良率%", "OEE%"])
                w.writerow([row["name"], since, row["until"], c["sheets"], c["ok"], c["ng"], c["unchecked"],
                            round(c["stop_s"] / 60.0, 1), round(c["plan_stop_s"] / 60.0, 1),
                            o["avail"], o["perf"], o["quality"], o["oee"]])
        except OSError as e:
            self.event("班別統計存檔失敗：%s" % e, "異常")

    # ---- 計數
    def _roll_day(self, now):
        k = self._day_key(now)
        if self.st["day"] != k:
            if self.st["day"] is not None:
                self.event("當日總計歸零（換日 %s）" % self.cfg().get("day_reset", "00:00"), "AOI")
            self.st["day"] = k
            self.st["day_c"] = _blank()

    def add(self, now=None, **kw):
        """kw：sheets／ok／ng／unchecked／stop_s／plan_stop_s／photos 的增量"""
        now = now or datetime.datetime.now()
        with self.lock:
            self._roll_day(now)
            for k, v in kw.items():
                if k in FIELDS and v:
                    self.st["c"][k] = self.st["c"].get(k, 0) + v
                    self.st["day_c"][k] = self.st["day_c"].get(k, 0) + v
            self._dirty = True

    def move(self, a, b, since, day):
        """人工改判：同一班、同一天的才改，a 少一張、b 多一張"""
        with self.lock:
            for c, same in ((self.st["c"], self.st["since"] == since), (self.st["day_c"], self.st["day"] == day)):
                if same and c.get(a, 0) > 0:
                    c[a] -= 1
                    c[b] = c.get(b, 0) + 1
            self._dirty = True

    def tick(self, now=None):
        """每秒呼叫：換日、該換班提醒、定時存檔"""
        now = now or datetime.datetime.now()
        with self.lock:
            self._roll_day(now)
            due = self.due(now)
            if due and self.cfg().get("remind", True) and self.st["due_logged"] != due:
                self.st["due_logged"] = due
                self.event("該換班了：現在是 %s 的時間，目前還是 %s（按頂部「班別」換班）" % (due, self.st["cur"] or "（沒選班）"), "警告")
            if getattr(self, "_dirty", False):
                self._dirty = False
                self._save()

    def due(self, now=None):
        exp = self.expected(now)
        return exp if exp and exp != self.st["cur"] else None

    def reset_day(self):
        with self.lock:
            self.st["day_c"] = _blank()
            self._save()

    # ---- 給畫面
    def snapshot(self, now=None):
        now = now or datetime.datetime.now()
        with self.lock:
            since = self.st["since"]
            try:
                span = (now - datetime.datetime.strptime(since, "%Y-%m-%d %H:%M:%S")).total_seconds()
            except (TypeError, ValueError):
                span = 0
            std = float(self.get_oee().get("std_speed", 360))
            return {"cur": self.st["cur"], "since": since, "names": [x["name"] for x in self.shift_list()],
                    "list": self.shift_list(), "expected": self.expected(now),
                    "due": bool(self.cfg().get("remind", True) and self.due(now)),
                    "c": dict(self.st["c"]), "day": self.st["day"], "day_c": dict(self.st["day_c"]),
                    "oee": oee_of(self.st["c"], span, std), "hist": list(self.st["hist"])}
