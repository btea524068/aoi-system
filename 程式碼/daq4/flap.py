# -*- coding: utf-8 -*-
"""糊面長度自己學（v4.4.3）

PLC 每張紙用光電量糊面長度（EabGlueLen，D300）。這裡取連續 5 次、彼此差在容許誤差一半以內的中位數當基準，
寫到 EabGlueSet（D416）；之後 PLC 每張跟基準比，太長／太短就 NG（開槽問題）。
什麼時候重學：第一次、換版號、按「重新學」。停車再開不重學，不然開槽壞掉會被當成正常。
還沒學好＝0，PLC 先不判長短，照樣拍照。
沒換版號、卻連續 5 次都是另一個長度 → 提醒一次（換單忘了按，或開槽真的壞了，由人判斷）。
"""
import json
import threading

import reclog

N = 5


class FlapLearner:
    def __init__(self, path, on_event):
        self.path, self.ev = path, on_event
        self.lock = threading.Lock()
        self.ref, self.key, self.now = None, None, None
        self.buf, self.cnt, self.warned = [], None, False
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
            self.key = str(d["key"])
            self.ref = float(d["ref"]) if d["ref"] is not None else None
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _save(self):
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump({"key": self.key, "ref": self.ref}, f, ensure_ascii=False)
            reclog.replace(self.path + ".tmp", self.path)
        except OSError:
            pass

    def relearn(self, why):
        with self.lock:
            self.ref, self.buf, self.warned = None, [], False
            self._save()
        self.ev("糊面長度重新學：%s" % why, "AOI")

    def feed(self, now, cnt, key, tol):
        """每次讀 PLC 呼叫。now＝量到的長度、cnt＝已寫紀錄筆數（變了才是新的一張）。要提醒時回傳文字"""
        if self.key is None:
            self.key = key
        elif key != self.key:
            self.key = key
            self.relearn("換版號")
        if now is None or cnt is None:
            return None
        with self.lock:
            new = self.cnt is not None and cnt != self.cnt      # 第一次讀到的是舊紙，不算
            self.cnt = cnt
            if not new or now <= 0:
                return None
            self.now = now
            self.buf = (self.buf + [now])[-N:]
            if len(self.buf) < N or max(self.buf) - min(self.buf) > tol / 2.0:
                return None
            mid = sorted(self.buf)[N // 2]
            if self.ref is None:
                self.ref, self.warned = round(mid, 1), False
                self._save()
                msg = "糊面長度學好了：%.1f mm" % self.ref
            elif abs(mid - self.ref) > tol and not self.warned:
                self.warned = True
                return "糊面長度變了：學到的是 %.1f mm，現在是 %.1f mm。有換單請按「重新學」，沒換單請檢查開槽" % (self.ref, mid)
            else:
                if abs(mid - self.ref) <= tol:
                    self.warned = False
                return None
        self.ev(msg, "AOI")
        return None

    def want(self):
        return self.ref or 0.0

    def snapshot(self):
        with self.lock:
            return {"ref": self.ref, "now": self.now, "n": min(len(self.buf), N), "need": N, "warned": self.warned}
