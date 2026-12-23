# -*- coding: utf-8 -*-
"""AOI生產優化系統 v4.3 機台異常

異常來源（每個來源一個起始軟元件，整塊批次讀）：
  bits  位元區塊：從起始軟元件連續 N 點，哪一點 ON 就是哪個異常（例：M2000～M2255）
  code  異常碼（字）：PLC 把目前異常碼放在一個字，0＝沒有異常
異常清單：機台（PLC 代號）、key（位元＝軟元件文字，如 M2014；異常碼＝數字）、代碼、內容、處理方式、等級（停機／警告）、停機原因。
  沒在清單裡的點 ON 了一樣記錄，內容「未定義（M2xxx）」。
  清單可匯入 CSV／Excel（.xlsx，用標準函式庫讀）。
異常復歸：最多 3 列，按一下同時點動（寫 ON，點動時間到寫 OFF）。
歷史：今天的在記憶體，另外每月一個 CSV（機台異常\\YYYY-MM.csv）。
"""
import csv
import datetime
import io
import os
import re
import threading
import zipfile
import xml.etree.ElementTree as ET

import plcnet

LEVELS = ("停機", "警告")
LIST_HEAD = ["機台", "軟元件或碼", "代碼", "異常內容", "處理方式", "等級", "停機原因"]


def default_alarm():
    return {
        "sources": [
            {"on": True, "dev": "aoi:M400", "mode": "bits", "n": 100, "note": "AOI 自己的異常（mAlarmArry，M400～M499）"},
            {"on": True, "dev": "aoi:M2000", "mode": "bits", "n": 256, "note": "印刷機（力士樂）的異常，由人機轉傳到 AOI 的 M2000～M2255"},
            {"on": True, "dev": "glue:D500", "mode": "code", "n": 1, "note": "這個字放目前的異常碼，0＝沒有異常"},
        ],
        "resets": [
            {"on": True, "name": "AOI 異常復歸", "dev": "aoi:M3", "ms": 500},
            {"on": False, "name": "印刷機異常復歸", "dev": "aoi:M110", "ms": 500},
            {"on": False, "name": "糊箱機異常復歸", "dev": "glue:M100", "ms": 500},
        ],
        "list": [],
    }


def check_cfg(a, book, reasons):
    """回傳 (錯誤清單, 編譯好的來源點, 復歸點)"""
    errs, srcs, rsts = [], [], []
    for i, s in enumerate(a.get("sources") or []):
        if not s.get("on", True):
            continue
        lab = "異常來源第 %d 列" % (i + 1)
        mode = s.get("mode", "bits")
        try:
            n = int(s.get("n", 1))
            if mode == "bits" and not 1 <= n <= 1024:
                raise ValueError("點數要 1～1024")
            if mode not in ("bits", "code"):
                raise ValueError("讀取方式錯誤")
            p = book.point(s.get("dev", ""), "bit" if mode == "bits" else "uint16", lab)
            if mode == "bits":
                p["nregs"] = n
            p["mode"], p["n"] = mode, (n if mode == "bits" else 1)
            srcs.append(p)
        except (ValueError, TypeError) as e:
            errs.append("%s：%s" % (lab, e))
    for i, r in enumerate(a.get("resets") or []):
        if not r.get("on"):
            continue
        lab = "異常復歸第 %d 列" % (i + 1)
        try:
            ms = int(r.get("ms", 500))
            if not 100 <= ms <= 5000:
                raise ValueError("點動時間要 100～5000 ms")
            p = book.point(r.get("dev", ""), "bit", lab, write=True)
            p["ms"], p["label"] = ms, str(r.get("name", "") or lab)
            rsts.append(p)
        except (ValueError, TypeError) as e:
            errs.append("%s：%s" % (lab, e))
    if len([r for r in (a.get("resets") or []) if r.get("on")]) > 3:
        errs.append("異常復歸最多 3 個點")
    for i, x in enumerate(a.get("list") or []):
        if x.get("level") not in LEVELS:
            errs.append("異常清單第 %d 筆：等級要是停機或警告" % (i + 1))
        if x.get("reason") and x["reason"] not in reasons:
            errs.append("異常清單第 %d 筆：停機原因「%s」不在停機原因清單" % (i + 1, x["reason"]))
    return errs, srcs, rsts


def _key_bit(p, k):
    """位元區塊第 k 點的軟元件文字（照那台 PLC 的進位）"""
    sp = p["space"]
    num = p["addr"] + k
    if sp in plcnet.MC_DEVS:
        base = plcnet.MC_DEVS[sp][1]
        if base is None:
            base = 16 if p.get("model") == "iqr" else 8
        return sp + (("%o" % num) if base == 8 else ("%X" % num) if base == 16 else "%d" % num)
    pre = {"coil": "0", "input": "1"}[sp]
    return "%s%04d" % (pre, num + 1)


class MachineAlarms:
    def __init__(self, get_cfg, base, event, get_ctx=None):
        self.get_cfg = get_cfg
        self.base = base
        self.event = event
        self.get_ctx = get_ctx or (lambda: {})
        self.lock = threading.RLock()
        self.active = {}     # (plc, key) → 紀錄
        self.history = []    # 今天的，新的在前
        self.day = None
        self.reset_result = {}
        self.folder = os.path.join(base, "機台異常")

    def _index(self):
        return {(x.get("plc", ""), str(x.get("key", "")).upper()): x for x in (self.get_cfg().get("list") or [])}

    def feed(self, srcs, data, now=None, plc_names=None):
        """每次讀完 PLC 呼叫；srcs＝check_cfg 編譯好的來源點；那台沒讀到就不動它的異常"""
        now = now or datetime.datetime.now()
        idx = self._index()
        names = plc_names or {}
        seen = {}
        readable = set()
        for p in srcs:
            tb = (data.get(p["plc"]) or {}).get(p["space"])
            if tb is None:
                continue
            readable.add(p["plc"])
            if p["mode"] == "bits":
                for k in range(p["n"]):
                    if tb.get(p["addr"] + k):
                        key = _key_bit(p, k)
                        seen[(p["plc"], key)] = (p, key, None)
            else:
                v = tb.get(p["addr"], 0)
                if v:
                    seen[(p["plc"], str(v))] = (p, str(v), p["device"] + "＝" + str(v))
        with self.lock:
            self._roll(now)
            for k, (p, key, shown) in seen.items():
                if k in self.active:
                    continue
                d = idx.get((p["plc"], key.upper())) or {}
                rec = {"plc": p["plc"], "plc_name": names.get(p["plc"], p["plc"]), "key": key,
                       "dev": shown or key, "code": d.get("code", ""),
                       "text": d.get("text") or "未定義（%s）" % (shown or key), "action": d.get("action", ""),
                       "level": d.get("level", "停機" if not d else d.get("level")), "reason": d.get("reason", ""),
                       "start": now.strftime("%Y-%m-%d %H:%M:%S"), "end": None}
                rec.update(self.get_ctx())
                self.active[k] = rec
                self.history.insert(0, rec)
                self.event("機台異常：%s %s %s" % (rec["plc_name"], rec["code"] or rec["dev"], rec["text"]), "異常")
            for k in list(self.active):
                if k not in seen and k[0] in readable:
                    rec = self.active.pop(k)
                    rec["end"] = now.strftime("%Y-%m-%d %H:%M:%S")
                    self._write_csv(rec)

    def _roll(self, now):
        d = now.strftime("%Y-%m-%d")
        if self.day != d:
            self.day = d
            self.history = [r for r in self.history if r["end"] is None]

    def _write_csv(self, r):
        try:
            os.makedirs(self.folder, exist_ok=True)
            p = os.path.join(self.folder, r["start"][:7] + ".csv")
            new = not os.path.exists(p)
            with open(p, "a", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["發生", "解除", "持續(秒)", "機台", "軟元件", "代碼", "異常內容", "等級", "停機原因", "班別", "客戶", "廠", "版號"])
                dur = _secs(r["start"], r["end"])
                w.writerow([r["start"], r["end"], dur, r["plc_name"], r["dev"], r["code"], r["text"], r["level"],
                            r["reason"], r.get("shift", ""), r.get("customer", ""), r.get("factory", ""), r.get("version", "")])
        except OSError:
            pass

    def stop_reason(self):
        """目前「停機」等級、有停機原因的異常（最早發生的）→ 停機紀錄自動帶入"""
        with self.lock:
            xs = sorted([r for r in self.active.values() if r["level"] == "停機" and r["reason"]], key=lambda r: r["start"])
            return (xs[0]["reason"], xs[0]) if xs else (None, None)

    def count(self):
        with self.lock:
            return len(self.active)

    def snapshot(self, now=None):
        now = now or datetime.datetime.now()
        with self.lock:
            def view(r):
                v = dict(r)
                v["dur"] = _secs(r["start"], r["end"] or now.strftime("%Y-%m-%d %H:%M:%S"))
                return v
            return {"active": [view(r) for r in sorted(self.active.values(), key=lambda r: r["start"])],
                    "history": [view(r) for r in self.history[:500]], "today": len(self.history),
                    "reset": dict(self.reset_result)}

    def history_csv(self):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["發生", "解除", "持續(秒)", "機台", "代碼", "異常內容", "停機原因", "班別", "客戶", "廠", "版號"])
        snap = self.snapshot()
        for r in snap["history"]:
            w.writerow([r["start"], r["end"] or "", r["dur"], r["plc_name"], r["code"] or r["dev"], r["text"], r["reason"],
                        r.get("shift", ""), r.get("customer", ""), r.get("factory", ""), r.get("version", "")])
        return "\ufeff" + out.getvalue()


def _secs(a, b):
    try:
        f = "%Y-%m-%d %H:%M:%S"
        return int((datetime.datetime.strptime(b, f) - datetime.datetime.strptime(a, f)).total_seconds())
    except (TypeError, ValueError):
        return 0


# ------------------------------------------------------------------ 異常清單匯入／匯出
def list_to_csv(items, plc_names):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(LIST_HEAD)
    for x in items:
        w.writerow([plc_names.get(x.get("plc"), x.get("plc")), x.get("key", ""), x.get("code", ""), x.get("text", ""),
                    x.get("action", ""), x.get("level", "停機"), x.get("reason", "")])
    return "\ufeff" + out.getvalue()


def _xlsx_rows(raw):
    """讀 .xlsx 第一個工作表（只用標準函式庫）"""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    z = zipfile.ZipFile(io.BytesIO(raw))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    sheets = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
    if not sheets:
        raise ValueError("Excel 檔裡沒有工作表")
    root = ET.fromstring(z.read(sheets[0]))
    rows = []
    for r in root.iter("{%s}row" % ns["m"]):
        row = {}
        for c in r.findall("m:c", ns):
            ref = c.get("r", "")
            col = 0
            for ch in re.match(r"[A-Z]+", ref).group(0):
                col = col * 26 + ord(ch) - 64
            t = c.get("t")
            v = c.find("m:v", ns)
            if t == "s" and v is not None:
                val = shared[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter("{%s}t" % ns["m"]))
            else:
                val = v.text if v is not None else ""
                if val and re.match(r"^-?\d+\.0$", val):
                    val = val[:-2]
            row[col - 1] = val or ""
        if row:
            rows.append([row.get(i, "") for i in range(max(row) + 1)])
    return rows


def parse_list(raw, filename, plc_by_name, reasons):
    """CSV 或 .xlsx → (清單, 錯誤)；欄位：機台、軟元件或碼、代碼、異常內容、處理方式、等級、停機原因"""
    if filename.lower().endswith((".xlsx", ".xlsm")):
        rows = _xlsx_rows(raw)
    else:
        for enc in ("utf-8-sig", "cp950", "big5"):
            try:
                txt = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("看不懂檔案的文字編碼（請存成 UTF-8 CSV）")
        rows = list(csv.reader(io.StringIO(txt)))
    items, errs = [], []
    for i, r in enumerate(rows):
        r = [str(x).strip() for x in r] + [""] * 7
        if i == 0 and r[0] in ("機台", "PLC"):
            continue
        if not any(r[:7]):
            continue
        pid = plc_by_name.get(r[0]) or (r[0] if r[0] in plc_by_name.values() else None)
        if pid is None:
            errs.append("第 %d 列：找不到機台「%s」" % (i + 1, r[0]))
            continue
        lv = r[5] or "停機"
        if lv not in LEVELS:
            errs.append("第 %d 列：等級要是停機或警告" % (i + 1))
            continue
        if r[6] and r[6] not in reasons:
            errs.append("第 %d 列：停機原因「%s」不在清單" % (i + 1, r[6]))
            continue
        if not r[1]:
            errs.append("第 %d 列：軟元件或碼空白" % (i + 1))
            continue
        items.append({"plc": pid, "key": r[1].upper(), "code": r[2], "text": r[3], "action": r[4], "level": lv,
                      "reason": r[6]})
    return items, errs
