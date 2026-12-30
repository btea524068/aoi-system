# -*- coding: utf-8 -*-
"""
基恩斯 IV4 TCP/IP 無協議通訊（預設 Port 8500，ASCII，CR 結尾）
依手冊第 9 章「對 IV4 使用之指令一覽」：
  T1 觸發、PR/PW 程式編號、PNR/PNW 程式名稱、DR/DW 界定值、FNR/FNW FTP 檔名、
  RM 運轉狀態、SR 感測器狀態、RER 錯誤、WR 警告、WC 清除警告、STR/STC 統計、
  VI 版本、TR/TC 主機時間、RFC FTP 傳送完成數
  OE 自動傳送判定結果（v4.1：每張的判定改用自動傳送，FTP 只傳 NG 照片）
自動傳送的資料格式依 IV4「輸出格式（OF）」設定，雲端交付時手冊第 427 頁以後讀不到，
所以這裡用寬鬆的讀法：一行裡第一個 OK／NG 字樣當判定，數字當工具數值；要到實機確認。
"""
import re
import select
import socket
import threading
import queue
import time
import collections
import datetime

ERR_TEXT = {"02": "無符合之指令", "03": "目前設定或狀態下無法執行（例如設定中、BUSY、切換方法未設為通訊）",
            "22": "參數數值或範圍有誤"}


class Iv4Error(Exception):
    pass


class Iv4Client:
    def __init__(self, host, port=8500, timeout=3.0):
        self.host, self.port, self.timeout = host, int(port), float(timeout)
        self.sock = None
        self.buf = b""
        self.on_extra = None  # 不是指令回應的一行（自動傳送的判定結果）

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.sock.settimeout(self.timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.buf = b""

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def _line(self):
        while b"\r" not in self.buf:
            b = self.sock.recv(4096)
            if not b:
                raise ConnectionError("IV4 已中斷連線")
            self.buf += b
        line, _, self.buf = self.buf.partition(b"\r")
        return line.decode("utf-8", "replace").lstrip("\n")

    def cmd(self, text):
        """送出指令並回傳回應的參數清單（不含指令本身）；錯誤回應丟 Iv4Error"""
        if self.sock is None:
            raise ConnectionError("尚未連線到 IV4")
        self.read_pending()
        self.sock.sendall(text.encode("utf-8") + b"\r")
        head = text.split(",")[0].upper()
        deadline = time.monotonic() + self.timeout
        while True:
            line = self._line()
            parts = line.split(",")
            if parts[0] == "ER":
                code = parts[2] if len(parts) > 2 else "?"
                raise Iv4Error("%s 錯誤 %s：%s" % (parts[1] if len(parts) > 1 else head, code, ERR_TEXT.get(code, "")))
            if parts[0].upper() == head:
                return parts[1:]
            # 自動傳送的判定結果（OE 有效時）不是這個指令的回應，交給 on_extra
            if self.on_extra and line.strip():
                self.on_extra(line)
            if time.monotonic() > deadline:
                raise socket.timeout("等不到 %s 的回應" % head)


    def read_pending(self):
        """不等待：把已經收到的完整行交給 on_extra"""
        if self.sock is None:
            return
        while True:
            r, _, _ = select.select([self.sock], [], [], 0)
            if not r:
                break
            b = self.sock.recv(4096)
            if not b:
                raise ConnectionError("IV4 已中斷連線")
            self.buf += b
        while b"\r" in self.buf:
            line, _, self.buf = self.buf.partition(b"\r")
            line = line.decode("utf-8", "replace").strip("\n").strip()
            if line and self.on_extra:
                self.on_extra(line)


TOOL_RE = re.compile(r"(\d{2}),(OK|NG|--|0[0-7]),\s*(\d{7})")


def parse_result(line):
    """IV4 判定結果一行（使用者手冊 9-161／9-162 頁，PDF 439／440）→ dict；看不懂回傳 None
    標準：RT,aaaaa,bb,cc,dd,eeeeeee,cc,dd,eeeeeee…
    詳細（OF,01）：RT,aaaaa,bb,stuvwxyz,ddddd,eee,工具結果（每個 32 字元：ff,gg,hhhhhhh＋空白）…
    aaaaa＝結果編號 0～32767（每次判定 +1，漏收看得出來）；bb＝綜合判定 OK／NG／--；
    cc＝工具編號（00＝位置補正）；dd＝OK／NG／--（--＝無法判定）；ddddd＝處理時間 ms"""
    s = str(line).strip()
    parts = [x.strip() for x in s.split(",")]
    if parts and parts[0].upper() in ("RT", "T2"):
        parts = parts[1:]
    if len(parts) < 2 or not re.fullmatch(r"\d{1,5}", parts[0]) or parts[1].upper() not in ("OK", "NG", "--"):
        return None
    no, judge = int(parts[0]), parts[1].upper()
    ptime = prog = None
    rest_at = 2
    if len(parts) >= 5 and re.fullmatch(r"[01]{8}", parts[2]) and re.fullmatch(r"\d{1,5}", parts[3]):
        ptime, rest_at = int(parts[3]), 5           # 詳細格式
        prog = _int(parts[4])
    rest = ",".join(parts[rest_at:])
    tools, values = {}, []
    for cc, dd, ee in TOOL_RE.findall(rest):
        tools[cc] = dd
        values.append(str(int(ee)))
    return {"no": no, "judge": judge, "tools": tools, "values": values, "ptime": ptime, "prog": prog, "master": None}


def _int(s, default=None):
    try:
        return int(str(s).strip())
    except (TypeError, ValueError):
        return default


class Iv4Link:
    """背景執行緒：維持與 IV4 的連線、定時讀取狀態、依序執行畫面送來的指令"""

    def __init__(self, get_cfg, on_event):
        self.get_cfg = get_cfg  # 回傳 {"ip","port"}
        self.on_event = on_event
        self.lock = threading.Lock()
        self.want = False
        self.client = None
        self.state = "離線"
        self.last_error = ""
        self.info = self._blank()
        self.jobs = queue.Queue()
        self.running = True
        self.reconnect = False
        self.force_slow = False
        self.on_result = None       # fn(dict) 收到自動傳送的判定結果
        self.on_stats = None        # fn(dict) 讀到 STR 統計（觸發錯誤次數＝IV4 漏掉的觸發）
        self.result_count = 0
        self.bad_lines = 0
        self.raw_lines = collections.deque(maxlen=20)  # 最近收到的自動傳送原始字串（現場確認格式用）
        self.bad_warned = False
        self.auto_on = False
        self.thread = threading.Thread(target=self._run, name="iv4", daemon=True)
        self.thread.start()

    @staticmethod
    def _blank():
        return {"version": "", "model": "", "run": None, "busy": None, "ready": None, "capturing": None,
                "warn": None, "error": None, "error_no": "", "warn_no": "", "program": None, "program_name": "",
                "stats": None, "rfc": None, "time": None, "last_ok": None}

    # ---- 給外部
    def set_connected(self, on):
        with self.lock:
            self.want = bool(on)
            self.state = "連線中" if on else "離線"
            if on:
                self.last_error = ""
        self.on_event("AOI（IV4）切換為連線" if on else "AOI（IV4）切換為離線")

    def snapshot(self):
        with self.lock:
            return {"want": self.want, "state": self.state, "connected": self.state == "已連線",
                    "last_error": self.last_error, "info": dict(self.info), "auto_on": self.auto_on,
                    "results": self.result_count, "raw": list(self.raw_lines)}

    def call(self, fn, timeout=15.0):
        """在通訊執行緒內執行 fn(client)，回傳結果；未連線或錯誤丟例外"""
        if not (self.want and self.state == "已連線"):
            raise Iv4Error("尚未連線到 IV4")
        box = {"ev": threading.Event()}
        self.jobs.put((fn, box))
        if not box["ev"].wait(timeout):
            raise Iv4Error("IV4 沒有回應（逾時）")
        if "err" in box:
            raise box["err"]
        if "res" not in box:
            raise Iv4Error("IV4 通訊中斷，請稍後再試")
        return box["res"]

    def shutdown(self):
        self.running = False
        c = self.client  # 只關連線，不把 client 設成 None，免得通訊執行緒剛好用到時當掉
        if c is not None:
            try:
                c.close()
            except OSError:
                pass

    # ---- 內部
    def _close(self):
        if self.client is not None:
            self.client.close()
        self.client = None

    def _run(self):
        retry_at = 0
        next_poll = 0
        next_slow = 0
        while self.running:
            if not self.want:
                if self.client is not None:
                    self._close()
                    with self.lock:
                        self.state = "離線"
                self._drain("尚未連線到 IV4")
                time.sleep(0.1)
                continue
            if self.reconnect:
                self.reconnect = False
                self._close()
            if self.client is None:
                if time.monotonic() < retry_at:
                    time.sleep(0.1)
                    self._drain("IV4 連線中，請稍候")
                    continue
                cfg = self.get_cfg()
                with self.lock:
                    self.state = "連線中"
                try:
                    c = Iv4Client(cfg["ip"], int(cfg["port"]), 3.0)
                    c.on_extra = self._extra
                    c.connect()
                    self.client = c
                    self._first_read(c)
                    with self.lock:
                        self.state = "已連線"
                        self.last_error = ""
                    self.on_event("已連線到 IV4 %s:%s（%s %s）" % (cfg["ip"], cfg["port"], self.info["model"], self.info["version"]))
                    next_poll = next_slow = 0
                except (OSError, Iv4Error) as e:
                    self._close()
                    msg = "無法連線到 IV4 %s:%s（%s），3 秒後重試" % (cfg["ip"], cfg["port"], e)
                    with self.lock:
                        self.state = "連線失敗"
                        if msg != self.last_error:
                            self.on_event(msg)
                        self.last_error = msg
                    retry_at = time.monotonic() + 3.0
                    continue
            try:
                # 畫面送來的指令
                try:
                    fn, box = self.jobs.get(timeout=0.02)     # 判定要馬上收，照片對位看的是判定到的時間
                    try:
                        box["res"] = fn(self.client)
                    except Iv4Error as e:
                        box["err"] = e
                    finally:
                        box["ev"].set()
                except queue.Empty:
                    pass
                self.client.read_pending()
                now = time.monotonic()
                if now >= next_poll:
                    next_poll = now + 1.0
                    self._poll(self.client)
                if now >= next_slow or self.force_slow:
                    self.force_slow = False
                    next_slow = now + (1.0 if self.auto_on else 5.0)
                    self._poll_slow(self.client)
            except (OSError, ConnectionError) as e:
                self._close()
                with self.lock:
                    self.state = "連線失敗"
                    self.last_error = "IV4 通訊失敗：%s" % e
                self.on_event("IV4 通訊失敗：%s，2 秒後重新連線" % e)
                retry_at = time.monotonic() + 2.0

    def _drain(self, msg):
        try:
            while True:
                _, box = self.jobs.get_nowait()
                box["err"] = Iv4Error(msg)
                box["ev"].set()
        except queue.Empty:
            pass

    def _extra(self, line):
        self.raw_lines.appendleft("%s　%s" % (time.strftime("%H:%M:%S"), str(line)[:200]))
        r = parse_result(line)
        if r is None:
            self.bad_lines += 1
            if not self.bad_warned:
                self.bad_warned = True
                self.on_event("IV4 傳來看不懂的資料「%s」（自動傳送的格式要有 OK／NG，請確認 IV4 的輸出格式）" % line[:60], "AOI")
            return
        self.result_count += 1
        cb = self.on_result
        if cb:
            cb(r)

    def _first_read(self, c):
        cfg = self.get_cfg()
        self.auto_on = False
        if cfg.get("auto_result"):
            try:
                c.cmd("OF,01")   # 詳細格式：多帶處理時間（9-155 頁）
                c.cmd("OE,1")
                self.auto_on = True
                self.on_event("IV4 自動傳送判定結果已開啟（OE,1）", "AOI")
            except Iv4Error as e:
                self.on_event("IV4 自動傳送判定結果開啟失敗：%s" % e, "AOI")
        info = self._blank()
        try:
            v = c.cmd("VI")
            info["model"], info["version"] = (v + ["", ""])[:2]
        except Iv4Error:
            pass
        with self.lock:
            self.info.update(info)
        self._poll(c)
        self._poll_slow(c)

    def _poll(self, c):
        d = {}
        try:
            sr = c.cmd("SR")
            if len(sr) >= 7:
                d.update(busy=sr[0] == "1", ready=sr[1] == "1", capturing=sr[2] == "1", warn=sr[5] == "1", error=sr[6] == "1")
        except Iv4Error:
            pass
        try:
            d["run"] = c.cmd("RM")[0] == "1"
        except (Iv4Error, IndexError):
            pass
        try:
            d["program"] = _int(c.cmd("PR")[0])
        except (Iv4Error, IndexError):
            pass
        if d.get("error"):
            try:
                d["error_no"] = c.cmd("RER")[0]
            except (Iv4Error, IndexError):
                pass
        else:
            d["error_no"] = "000"
        if d.get("warn"):
            try:
                d["warn_no"] = c.cmd("WR")[0]
            except (Iv4Error, IndexError):
                pass
        else:
            d["warn_no"] = "000"
        d["last_ok"] = time.time()
        with self.lock:
            changed = d.get("program") is not None and d.get("program") != self.info.get("program")
            self.info.update(d)
        if changed:
            try:
                name = read_program_name(c)
                with self.lock:
                    self.info["program_name"] = name
            except Iv4Error:
                pass

    def _poll_slow(self, c):
        d = {}
        try:
            d["stats"] = parse_stats(c.cmd("STR"))
        except Iv4Error:
            d["stats"] = {"trigger": 0, "ok": 0, "ng": 0, "trig_err": 0}  # 觸發數 0 時 IV4 回傳錯誤
        try:
            d["rfc"] = _int(c.cmd("RFC")[0])
        except (Iv4Error, IndexError):
            pass
        try:
            t = c.cmd("TR")
            now = datetime.datetime.now()
            it = datetime.datetime(*(int(x) + (2000 if i == 0 else 0) for i, x in enumerate(t[:6])))
            d["time"] = it.strftime("%Y-%m-%d %H:%M:%S")
            d["time_diff"] = int(round((it - now).total_seconds()))
        except (Iv4Error, IndexError, ValueError, TypeError):
            pass
        with self.lock:
            self.info.update(d)
        cb = self.on_stats
        if cb and d.get("stats"):
            cb(d["stats"])


# ---------------------------------------------------------------- 指令包裝
def parse_stats(p):
    return {"max_ms": _int(p[0]), "min_ms": _int(p[1]), "ave_ms": _int(p[2]), "trigger": _int(p[3]),
            "ok": _int(p[4]), "ng": _int(p[5]), "trig_err": _int(p[6])} if len(p) >= 7 else None


def read_program_name(c):
    r = c.cmd("PNR,1")
    # 回應 PNR,1,名稱 或 PNR,名稱（名稱裡不會有逗號以外的特殊字）
    if len(r) >= 2 and r[0] == "1":
        name = ",".join(r[1:])
    else:
        name = ",".join(r)
    return name.replace("\x00", "").strip()


def read_threshold(c, tool, upper):
    r = c.cmd("DR,%02d,%d" % (int(tool), 1 if upper else 0))
    return _int(r[-1])


def write_threshold(c, tool, upper, value):
    v = int(value)
    if not 0 <= v <= 9999999:
        raise Iv4Error("界定值需為 0～9999999")
    c.cmd("DW,%02d,%d,%d" % (int(tool), 1 if upper else 0, v))


def scan_tools(c):
    """逐一讀取工具 00～64 的界定值，有回應的就是已登錄的工具"""
    out = []
    for n in range(0, 65):
        try:
            lo = read_threshold(c, n, False)
        except Iv4Error:
            continue
        try:
            hi = read_threshold(c, n, True)
        except Iv4Error:
            hi = None
        out.append({"tool": n, "lower": lo, "upper": hi})
    return out


FN_CHARS = set("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ ()+-=_.'!#$%&@")


def read_ftp_name(c, cond):
    r = c.cmd("FNR,%d,0" % int(cond))
    return ",".join(r[2:]).rstrip(" ") if len(r) >= 3 else ""


def write_ftp_name(c, cond, name):
    name = str(name)
    if not 1 <= len(name) <= 64 or any(ch not in FN_CHARS for ch in name):
        raise Iv4Error("檔名限 1～64 個英數字或 ( ) + - = _ . ' ! # $ % & @ 與空白")
    c.cmd("FNW,%d,1,%s" % (int(cond), name))


def switch_program(c, no):
    no = int(no)
    if not 0 <= no <= 127:
        raise Iv4Error("程式編號需為 0～127")
    c.cmd("PW,%03d" % no)
    return read_program_name(c)


BAD_NAME = set('\\/:*?"<>|,')


def rename_program(c, name):
    name = str(name).strip()
    if not name or len(name) > 16 or any(ch in BAD_NAME for ch in name):
        raise Iv4Error('程式名稱需為 1～16 個字，不可有 \\ / : * ? " < > | ,')
    c.cmd("PNW,%s" % name)
    return read_program_name(c)


def sync_time(c, now=None):
    t = now or datetime.datetime.now()
    c.cmd("TC,%02d,%02d,%02d,%02d,%02d,%02d" % (t.year % 100, t.month, t.day, t.hour, t.minute, t.second))


# ---------------------------------------------------------------- 設定部分備份／還原（無協議指令能讀寫的部分）
# 手冊 9-149～9-157：PR/PW 程式編號、PNR/PNW 程式名稱、DR/DW 界定值、CR/CW 基準文字（學習 OCR 工具）、
# FNR/FNW FTP/SD 儲存檔名、VI 型號版本、CSR 設定核對和。基準圖像、工具位置與其他設定讀不出來。
def read_version(c):
    r = c.cmd("VI")
    return {"model": r[0] if r else "", "version": r[1] if len(r) > 1 else ""}


def read_checksum(c):
    return _int(c.cmd("CSR")[0])


def read_ocr_text(c, tool):
    r = c.cmd("CR,%02d,1" % int(tool))
    # 回應 CR,nn,1,文字（文字裡可能有逗號）
    return ",".join(r[2:]).rstrip(" ") if len(r) >= 3 else ""


def write_ocr_text(c, tool, text):
    text = str(text)
    if len(text) > 32 or "," in text or "\r" in text:
        raise Iv4Error("基準文字最多 32 個字，不可有逗號")
    c.cmd("CW,%02d,%s" % (int(tool), text))


def read_ftp_name_rom(c, cond):
    r = c.cmd("FNR,%d,1" % int(cond))
    return ",".join(r[2:]).rstrip(" ") if len(r) >= 3 else ""


def backup_current(c):
    """讀目前程式能讀的設定"""
    out = {"program": _int(c.cmd("PR")[0]), "name": read_program_name(c), "tools": scan_tools(c), "ocr": {}, "ftp": {}}
    for t in out["tools"]:
        if t["tool"] == 0:
            continue
        try:
            out["ocr"]["%02d" % t["tool"]] = read_ocr_text(c, t["tool"])
        except Iv4Error:
            pass  # 不是學習 OCR 工具
    for n in range(1, 5):
        try:
            out["ftp"][str(n)] = read_ftp_name_rom(c, n)
        except Iv4Error:
            pass
    return out


def backup(c, programs=None, progress=None):
    """programs=None：只備份目前程式；否則逐一切換備份，最後切回原本的程式。回傳 dict"""
    head = read_version(c)
    try:
        head["checksum"] = read_checksum(c)
    except Iv4Error:
        head["checksum"] = None
    orig = _int(c.cmd("PR")[0])
    progs = []
    skipped = []
    try:
        if programs is None:
            progs.append(backup_current(c))
        else:
            for i, no in enumerate(programs):
                if progress:
                    progress(i, len(programs), no)
                try:
                    switch_program(c, no)
                except Iv4Error:
                    skipped.append(no)
                    continue
                p = backup_current(c)
                if p["tools"]:
                    progs.append(p)
                else:
                    skipped.append(no)
    finally:
        if programs is not None:
            try:
                switch_program(c, orig)
            except Iv4Error:
                pass
    head.update({"original_program": orig, "programs": progs, "skipped": skipped})
    return head


def _diff_program(c, p):
    """目前 IV4（已切到 p 的程式）和備份 p 的差異清單"""
    diffs = []
    name = read_program_name(c)
    if name != p.get("name", name):
        diffs.append({"kind": "name", "item": "程式名稱", "now": name, "backup": p["name"]})
    for t in p.get("tools", []):
        n = t["tool"]
        for upper, key, label in ((False, "lower", "下限"), (True, "upper", "上限")):
            if t.get(key) is None:
                continue
            try:
                now = read_threshold(c, n, upper)
            except Iv4Error:
                diffs.append({"kind": "missing", "item": "工具 %02d" % n, "now": "讀不到", "backup": t[key]})
                break
            if now != t[key]:
                diffs.append({"kind": "threshold", "tool": n, "upper": upper, "item": "工具 %02d %s" % (n, label), "now": now, "backup": t[key]})
    for k, txt in (p.get("ocr") or {}).items():
        try:
            now = read_ocr_text(c, int(k))
        except Iv4Error:
            now = None
        if now != txt:
            diffs.append({"kind": "ocr", "tool": int(k), "item": "工具 %s 基準文字" % k, "now": now, "backup": txt})
    for k, nm in (p.get("ftp") or {}).items():
        try:
            now = read_ftp_name_rom(c, int(k))
        except Iv4Error:
            now = None
        if now != nm:
            diffs.append({"kind": "ftp", "cond": int(k), "item": "FTP 檔名（條件 %s）" % k, "now": now, "backup": nm})
    return diffs


def restore(c, data, programs=None, write=True):
    """把備份寫回（write=False 只比較）。回傳 [{program, name, diffs, written, failed, left}]，最後切回原本的程式"""
    orig = _int(c.cmd("PR")[0])
    report = []
    want = None if programs is None else set(int(x) for x in programs)
    try:
        for p in data.get("programs", []):
            no = int(p["program"])
            if want is not None and no not in want:
                continue
            item = {"program": no, "name": p.get("name", ""), "written": 0, "failed": [], "diffs": [], "left": []}
            try:
                if _int(c.cmd("PR")[0]) != no:
                    switch_program(c, no)
            except Iv4Error as ex:
                item["failed"].append("切換到 P%03d 失敗：%s" % (no, ex))
                report.append(item)
                continue
            item["diffs"] = _diff_program(c, p)
            if write:
                for d in item["diffs"]:
                    try:
                        if d["kind"] == "name":
                            rename_program(c, d["backup"])
                        elif d["kind"] == "threshold":
                            write_threshold(c, d["tool"], d["upper"], d["backup"])
                        elif d["kind"] == "ocr":
                            write_ocr_text(c, d["tool"], d["backup"])
                        elif d["kind"] == "ftp":
                            write_ftp_name(c, d["cond"], d["backup"])
                        else:
                            item["failed"].append("%s：IV4 上沒有這個工具，要先在 IV4 建好" % d["item"])
                            continue
                        item["written"] += 1
                    except Iv4Error as ex:
                        item["failed"].append("%s：%s" % (d["item"], ex))
                item["left"] = [d["item"] for d in _diff_program(c, p)]  # 寫完再讀一次核對
            report.append(item)
    finally:
        try:
            if _int(c.cmd("PR")[0]) != orig:
                switch_program(c, orig)
        except Iv4Error:
            pass
    return report
