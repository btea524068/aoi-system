# -*- coding: utf-8 -*-
"""
IV4 模擬器（沒有實機時測試 AOI 用）
- TCP/IP 無協議指令伺服器（預設 Port 8500）：VI SR RM PR PW PNR PNW DR DW CR CW CSR FNR FNW RER WR WC STR STC TR TC RFC T1
- 每個程式各自有工具界定值、基準文字、FTP 檔名（P000～P005 有工具，其他程式是空的）
- upload_photos()：像 IV4 一樣用 FTP 上傳照片（檔名含 OK/NG）
    python sim_iv4.py --port 8500
"""
import argparse
import datetime
import ftplib
import io
import random
import socketserver
import struct
import threading
import time
import zlib


class Iv4State:
    def __init__(self):
        self.lock = threading.Lock()
        self.program = 3
        self.names = {i: "PROG%03d" % i for i in range(128)}
        self.names[3] = "三層A楞 印刷"
        self.store = {}
        for no in range(0, 6):
            tools = {i: [80 - i - no, 100] for i in range(1, 6)}
            tools[3] = [1200 + (no - 3) * 10, 9999999]  # P003 維持 1200，其他程式各不同
            self.store[no] = {"tools": tools, "ftp": {1: "IV4", 2: "IV4", 3: "IV4", 4: "IV4"}, "ocr": {5: "LOT%03d" % no}}
        self._load(self.program)
        self.trigger = 0
        self.ok = 0
        self.ng = 0
        self.rfc = 0
        self.warn = "000"
        self.run = 1
        self.clock_offset = 0.0
        self.auto = []      # 下過 OE,1 的連線：判定完自動送 RT
        self.res_no = 7000


    def _load(self, no):
        st = self.store.setdefault(no, {"tools": {}, "ftp": {1: "IV4", 2: "IV4", 3: "IV4", 4: "IV4"}, "ocr": {}})
        self.tools, self.ftp_names, self.ocr = st["tools"], st["ftp"], st["ocr"]

    def checksum(self):
        return sum(len(repr(v)) * (k + 1) for k, v in sorted(self.store.items())) % 65536


STATE = Iv4State()


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        buf = b""
        while True:
            try:
                b = self.request.recv(1024)
            except OSError:
                return
            if not b:
                return
            buf += b
            while b"\r" in buf:
                line, _, buf = buf.partition(b"\r")
                text = line.decode("utf-8", "replace").strip()
                resp = process(text)
                with STATE.lock:
                    self.request.sendall(resp.encode("utf-8") + b"\r")
                    if text.upper() == "OE,1":
                        STATE.auto.append(self.request)


def process(text):
    s = STATE
    p = text.split(",")
    c = p[0].upper()
    er = lambda code: "ER,%s,%s" % (c, code)
    with s.lock:
        if c == "VI":
            return "VI,IV4-G500CA,R1.10.00"
        if c == "SR":
            return "SR,0,1,1,0,0,%d,0" % (s.warn != "000")
        if c == "RM":
            return "RM,%d" % s.run
        if c == "PR":
            return "PR,%03d" % s.program
        if c == "PW":
            try:
                n = int(p[1])
            except (IndexError, ValueError):
                return er("22")
            if not 0 <= n <= 127:
                return er("22")
            s.program = n
            s._load(n)
            return "PW"
        if c == "PNR":
            if len(p) > 1 and p[1] == "1":
                return "PNR,1,%s" % s.names[s.program]
            return "PNR,%s" % s.names[s.program]
        if c == "PNW":
            if len(p) < 2 or not p[1] or len(p[1]) > 16:
                return er("22")
            s.names[s.program] = p[1]
            return "PNW"
        if c in ("DR", "DW"):
            try:
                n, a = int(p[1]), int(p[2])
            except (IndexError, ValueError):
                return er("22")
            if n not in s.tools or a not in (0, 1):
                return er("22")
            if c == "DR":
                return "DR,%02d,%d,%07d" % (n, a, s.tools[n][a])
            try:
                v = int(p[3])
            except (IndexError, ValueError):
                return er("22")
            if not 0 <= v <= 9999999:
                return er("22")
            s.tools[n][a] = v
            return "DW,%02d" % n
        if c == "CSR":
            return "CSR,%05d" % s.checksum()
        if c in ("CR", "CW"):
            try:
                n = int(p[1])
            except (IndexError, ValueError):
                return er("22")
            if n not in s.ocr:
                return er("03")
            if c == "CR":
                if len(p) > 2 and p[2] == "1":
                    return "CR,%02d,1,%s" % (n, s.ocr[n])
                return "CR,%02d,%s" % (n, s.ocr[n].ljust(96))
            t = ",".join(p[2:])
            if len(t) > 32:
                return er("22")
            s.ocr[n] = t
            return "CW,%02d" % n
        if c == "FNR":
            try:
                n = int(p[1])
            except (IndexError, ValueError):
                return er("22")
            if n not in s.ftp_names:
                return er("22")
            return "FNR,%d,%s,%s" % (n, p[2] if len(p) > 2 else "0", s.ftp_names[n].ljust(64))
        if c == "FNW":
            try:
                n = int(p[1])
            except (IndexError, ValueError):
                return er("22")
            if n not in s.ftp_names or len(p) < 4:
                return er("22")
            s.ftp_names[n] = ",".join(p[3:])
            return "FNW,%d,%s" % (n, p[2])
        if c in ("OF", "OE"):
            return c
        if c == "RER":
            return "RER,000"
        if c == "WR":
            return "WR,%s" % s.warn
        if c == "WC":
            s.warn = "000"
            return "WC"
        if c == "STR":
            if s.trigger == 0:
                return er("03")
            return "STR,00012,00008,00010,%010d,%010d,%010d,%010d,01,0000099,0000070" % (s.trigger, s.ok, s.ng, 0)
        if c == "STC":
            s.trigger = s.ok = s.ng = 0
            return "STC" if len(p) == 1 else "STC,%s" % p[1]
        if c == "TR":
            t = datetime.datetime.now() + datetime.timedelta(seconds=s.clock_offset)
            return "TR,%02d,%02d,%02d,%02d,%02d,%02d" % (t.year % 100, t.month, t.day, t.hour, t.minute, t.second)
        if c == "TC":
            try:
                y, mo, d, h, mi, se = (int(x) for x in p[1:7])
                t = datetime.datetime(2000 + y, mo, d, h, mi, se)
            except (ValueError, TypeError):
                return er("22")
            s.clock_offset = (t - datetime.datetime.now()).total_seconds()
            return "TC"
        if c == "RFC":
            return "RFC,%010d" % s.rfc
        if c == "T1":
            s.trigger += 1
            s.ok += 1
            return "T1"
    return "ER,%s,02" % c


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def start(port=8500, host="0.0.0.0"):
    srv = Server((host, port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# ---------------------------------------------------------------- 照片
def make_png(w, h, ng, label):
    """簡單的 PNG 圖（紙箱底色，NG 時畫紅框），不需要其他套件"""
    rows = []
    for y in range(h):
        row = bytearray([0])
        for x in range(w):
            r, g, b = 184 + (y * 7 % 16), 140 + (y * 5 % 12), 92
            if ng and (w // 2 < x < w // 2 + w // 5) and (h // 3 < y < h // 3 + h // 4):
                if x in (w // 2 + 1, w // 2 + w // 5 - 1) or y in (h // 3 + 1, h // 3 + h // 4 - 1):
                    r, g, b = 220, 30, 30
            if (x // 6 + y // 6) % 9 == 0 and label % 2:
                r, g, b = r - 20, g - 20, b - 15
            row += bytes((r, g, b))
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 6)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


class PhotoSender:
    """模擬 IV4 的 FTP 傳送：每張照片一次連線（跟 IV4 一樣：登入、建資料夾、上傳）"""

    def __init__(self, host, port, user, password, passive=True, folder="IV4"):
        self.host, self.port, self.user, self.password, self.passive, self.folder = host, port, user, password, passive, folder
        self.serial = 0
        self.errors = 0

    def auto(self):
        return bool(STATE.auto)

    def result(self, ng, tool="01"):
        """像 IV4 開了自動傳送：每判定一次送一行詳細格式（使用者手冊 9-162 頁）"""
        with STATE.lock:
            STATE.res_no = (STATE.res_no + 1) % 32768
            tools = "".join(",%s,%s,%07d" % (n, "NG" if ng and n == tool else "OK", 12 if ng and n == tool else 85)
                            for n in ("01", "02", "03", "04", "05"))
            line = "RT,%05d,%s,10000000,00013,%03d%s\r" % (STATE.res_no, "NG" if ng else "OK", STATE.program, tools)
            for c in list(STATE.auto):
                try:
                    c.sendall(line.encode("utf-8"))
                except OSError:
                    STATE.auto.remove(c)

    def send(self, ng, ext="png", size=(320, 240)):
        self.serial += 1
        with STATE.lock:
            prog = STATE.program
            STATE.trigger += 1
            if ng:
                STATE.ng += 1
            else:
                STATE.ok += 1
        now = datetime.datetime.now()
        name = "IV4_%05d_%03d_%s_%s.%s" % (self.serial, prog, "NG" if ng else "OK", now.strftime("%Y%m%d_%H%M%S"), ext)
        data = make_png(size[0], size[1], ng, self.serial)
        try:
            f = ftplib.FTP()
            f.connect(self.host, self.port, timeout=10)
            f.login(self.user, self.password)
            f.set_pasv(self.passive)
            try:
                f.mkd(self.folder)
            except ftplib.error_perm:
                pass
            f.cwd(self.folder)
            f.storbinary("STOR " + name, io.BytesIO(data))
            f.quit()
            with STATE.lock:
                STATE.rfc += 1
            return name
        except (OSError, ftplib.Error):
            self.errors += 1
            return None


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8500)
    a = ap.parse_args()
    start(a.port)
    print("IV4 模擬器已啟動，Port %d" % a.port)
    while True:
        time.sleep(1)
