# -*- coding: utf-8 -*-
"""AOI生產優化系統 通知（v4.1 步驟 5）：LINE Messaging API、Telegram

每個條件有自己的「冷卻時間」（同一種通知多久內只發一次），另外有每小時上限、安靜時段。
送出在背景執行緒，不會卡住讀 PLC。測試時可以換掉 sender。
"""
import datetime
import json
import os
import queue
import threading
import time
import urllib.request

# key, 名稱, 預設數值, 預設冷卻（分鐘）, 是否斷線類（安靜時段也可以發）
CONDS = [
    ("plc_down", "PLC 斷線", 60, 30, True),
    ("aoi_down", "AOI 斷線", 60, 30, True),
    ("alarm_lamp", "異常燈亮", None, 10, False),
    ("stop_long", "停機過久（分鐘）", 15, 30, False),
    ("consec_ng", "連續 NG", None, 10, False),
    ("ng_rate", "NG 率過高", None, 30, False),
    ("seq_err", "未檢查", None, 10, False),
    ("reject", "整捆剔除", None, 10, False),
    ("disk_low", "硬碟空間不足（剩餘 GB）", 50, 1440, False),
    ("aoi_delete", "AOI 自動刪除舊資料", None, 1440, False),
    ("batch_end", "一批結束摘要", None, 0, False),
    ("shift", "班別摘要", "08:00,20:00", 0, False),
]
COND_NAMES = {k: n for k, n, _, _, _ in CONDS}
MASK = "********"


def default_notify():
    return {"enabled": False, "line_token": "", "line_to": "", "tg_token": "", "tg_chat": "",
            "hour_cap": 20, "quiet": {"enabled": False, "from": "22:00", "to": "07:00", "conn_anyway": True},
            "conds": {k: {"on": k in ("plc_down", "aoi_down", "stop_long", "consec_ng", "reject"),
                          "val": v, "cool": c, "line": True, "tg": True} for k, _, v, c, _ in CONDS}}


def merge_notify(cfg):
    base = default_notify()
    cfg = cfg or {}
    for k, v in cfg.items():
        if k == "quiet" and isinstance(v, dict):
            base["quiet"].update(v)
        elif k == "conds" and isinstance(v, dict):
            for ck, cv in v.items():
                if ck in base["conds"] and isinstance(cv, dict):
                    d = dict(base["conds"][ck])
                    base["conds"][ck].update(cv)
                    for x in ("val", "cool"):      # 舊設定存了不是數字的內容：用預設值，背景工作才不會停
                        if isinstance(d[x], (int, float)) and not _num_ok(cv.get(x, d[x])):
                            base["conds"][ck][x] = d[x]
        elif k in base:
            base[k] = v
    return base


def hm(s):
    h, m = str(s).strip().split(":")
    h, m = int(h), int(m)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError("時間要 00:00～23:59")
    return h * 60 + m


def _num_ok(v):
    try:
        return 0 <= float(v) <= 1e12 and not isinstance(v, bool)
    except (TypeError, ValueError):
        return False


def repair(cfg):
    """開啟舊設定檔用：填錯的數字、時間換成預設值（不能因為這幾格就整份設定不能用）"""
    n, d = merge_notify(cfg), default_notify()
    for t in ("from", "to"):
        try:
            hm(n["quiet"].get(t))
        except (ValueError, AttributeError):
            n["quiet"][t] = d["quiet"][t]
    try:
        [hm(t) for t in str(n["conds"]["shift"]["val"] or "").split(",") if t.strip()]
    except ValueError:
        n["conds"]["shift"]["val"] = d["conds"]["shift"]["val"]
    if not _num_ok(n["hour_cap"]) or float(n["hour_cap"]) > 1000:
        n["hour_cap"] = d["hour_cap"]
    return n


def check_conds(cfg):
    """通知條件的數字、時間填錯就不給存；回傳錯誤清單"""
    out = []
    conds = (cfg or {}).get("conds")
    for k, label, dv, _, _ in CONDS:
        c = conds.get(k) if isinstance(conds, dict) else None
        if not isinstance(c, dict):
            continue
        if k == "shift":
            try:
                [hm(t) for t in str(c.get("val") or "").split(",") if t.strip()]
            except ValueError:
                out.append("通知「%s」時間格式需為 HH:MM，多個用逗號分開" % label)
        elif dv is not None and "val" in c and not _num_ok(c["val"]):
            out.append("通知「%s」要填數字" % label)
        if "cool" in c and not _num_ok(c["cool"]):
            out.append("通知「%s」的間隔要填數字（分鐘）" % label)
    return out


def in_quiet(q, now):
    if not q.get("enabled"):
        return False
    try:
        a, b = hm(q.get("from", "22:00")), hm(q.get("to", "07:00"))
    except ValueError:
        return False
    t = now.hour * 60 + now.minute
    return a <= t < b if a <= b else (t >= a or t < b)


def send_line(token, to, text, timeout=8):
    data = json.dumps({"to": to, "messages": [{"type": "text", "text": text[:4900]}]}).encode("utf-8")
    req = urllib.request.Request("https://api.line.me/v2/bot/message/push", data=data, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status


def send_tg(token, chat, text, timeout=8):
    data = json.dumps({"chat_id": chat, "text": text[:4000]}).encode("utf-8")
    req = urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % token, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status


def _default_sender(channel, cfg, text):
    if channel == "line":
        return send_line(cfg["line_token"], cfg["line_to"], text)
    return send_tg(cfg["tg_token"], cfg["tg_chat"], text)


class Notifier:
    def __init__(self, get_cfg, base_dir, on_event, get_name=lambda: "", feature_on=lambda: True, sender=None):
        self.get_cfg = get_cfg
        self.base = base_dir
        self.on_event = on_event
        self.get_name = get_name
        self.feature_on = feature_on
        self.sender = sender or _default_sender
        self.lock = threading.Lock()
        self.last = {}          # 條件 → 上次送出 time.time()
        self.sent_hour = []     # 最近一小時送出時間
        self.count_path = os.path.join(base_dir, "notify_count.json")
        self.counts = self._load_counts()
        self.q = queue.Queue()
        self.log = []           # 最近送出紀錄（畫面看）
        self.thread = threading.Thread(target=self._run, name="notify", daemon=True)
        self.thread.start()

    def cfg(self):
        return merge_notify(self.get_cfg())

    def _load_counts(self):
        try:
            with open(self.count_path, "r", encoding="utf-8") as f:
                d = json.load(f)
                return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def month_count(self, channel):
        return int(self.counts.get(datetime.datetime.now().strftime("%Y%m"), {}).get(channel, 0))

    def _bump(self, channel):
        m = datetime.datetime.now().strftime("%Y%m")
        self.counts.setdefault(m, {})[channel] = self.counts.get(m, {}).get(channel, 0) + 1
        try:
            with open(self.count_path, "w", encoding="utf-8") as f:
                json.dump(self.counts, f)
        except OSError:
            pass

    def cond(self, key):
        return self.cfg()["conds"].get(key, {})

    def fire(self, key, text, now=None):
        """條件成立時呼叫；回傳 True = 排入送出"""
        cfg = self.cfg()
        if not (self.feature_on() and cfg.get("enabled")):
            return False
        c = cfg["conds"].get(key)
        if not c or not c.get("on"):
            return False
        now_ts = time.time() if now is None else now
        nowdt = datetime.datetime.fromtimestamp(now_ts)
        conn_kind = dict((k, x) for k, _, _, _, x in CONDS).get(key, False)
        if in_quiet(cfg["quiet"], nowdt) and not (conn_kind and cfg["quiet"].get("conn_anyway", True)):
            return False
        with self.lock:
            cool = float(c.get("cool", 0) or 0) * 60
            if cool and key in self.last and now_ts - self.last[key] < cool:
                return False
            self.sent_hour = [t for t in self.sent_hour if now_ts - t < 3600]
            cap = int(cfg.get("hour_cap", 20) or 0)
            if cap and len(self.sent_hour) >= cap:
                return False
            self.last[key] = now_ts
            self.sent_hour.append(now_ts)
        msg = "【%s】%s：%s" % (self.get_name() or "AOI生產優化系統", COND_NAMES.get(key, key), text)
        chans = [ch for ch in ("line", "tg") if c.get(ch) and self._ready(cfg, ch)]
        for ch in chans:
            self.q.put((ch, msg, key))
        return bool(chans)

    def _ready(self, cfg, ch):
        return bool(cfg.get("line_token") and cfg.get("line_to")) if ch == "line" else bool(cfg.get("tg_token") and cfg.get("tg_chat"))

    def test(self, channel):
        """設定頁的「測試傳送」：同步送出，回傳 (ok, 訊息)"""
        cfg = self.cfg()
        if not self._ready(cfg, channel):
            return False, "請先填好%s的資料" % ("LINE" if channel == "line" else "Telegram")
        try:
            self.sender(channel, cfg, "【%s】測試訊息：通知設定成功" % (self.get_name() or "AOI生產優化系統"))
        except Exception as e:  # noqa
            return False, "傳送失敗：%s" % e
        self._bump(channel)
        return True, "已送出"

    def _run(self):
        while True:
            ch, msg, key = self.q.get()
            if ch is None:
                return
            try:
                self.sender(ch, self.cfg(), msg)
                self._bump(ch)
                ok = True
            except Exception as e:  # noqa
                ok = False
                self.on_event("通知送出失敗（%s）：%s" % ("LINE" if ch == "line" else "Telegram", e), "操作")
            with self.lock:
                self.log.insert(0, {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "channel": ch, "key": key,
                                    "msg": msg, "ok": ok})
                del self.log[30:]

    def snapshot(self):
        with self.lock:
            log = list(self.log[:10])
        return {"line_month": self.month_count("line"), "tg_month": self.month_count("tg"), "log": log}

    def stop(self):
        self.q.put((None, None, None))


class Watch:
    """斷線計時、班別摘要時間：每次迴圈呼叫 tick()"""

    def __init__(self, notifier):
        self.n = notifier
        self.down_since = {}
        self.down_sent = set()
        self.shift_done = set()

    def link(self, key, want, connected, label, now=None):
        """want = 有要連線；connected = 現在連著。斷線超過設定秒數就通知一次"""
        now = time.time() if now is None else now
        if not want or connected:
            self.down_since.pop(key, None)
            self.down_sent.discard(key)
            return
        t0 = self.down_since.setdefault(key, now)
        secs = float(self.n.cond(key).get("val") or 60)
        if key not in self.down_sent and now - t0 >= secs:
            if self.n.fire(key, "%s已斷線 %d 秒" % (label, int(now - t0)), now):
                self.down_sent.add(key)

    def shift(self, summary_fn, now=None):
        now = now or datetime.datetime.now()
        c = self.n.cond("shift")
        if not c.get("on"):
            return
        for t in str(c.get("val") or "").split(","):
            t = t.strip()
            try:
                at = hm(t)
            except ValueError:
                continue
            tag = now.strftime("%Y%m%d") + t
            if now.hour * 60 + now.minute == at and tag not in self.shift_done:
                self.shift_done.add(tag)
                self.n.fire("shift", summary_fn())
