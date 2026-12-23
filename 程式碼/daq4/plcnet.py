# -*- coding: utf-8 -*-
"""
v4.3 連線層：PLC 清單、各通訊協定、軟元件格式檢查、批次讀取。

通訊協定（proto）：
  slmp  三菱 SLMP（3E 格式）二進位（網路線，TCP；slmpu＝UDP）
  mc1e  三菱 MC 1E 二進位（網路線，舊機種）
  mc4c  三菱 MC 4C（RS-485／232），報文格式 5（二進位）、4（ASCII＋CR LF）、1（ASCII）
  mc1c  三菱 MC 1C（RS-485，舊機種），報文格式 4、1（不能用格式 5）
  mbtcp MODBUS/TCP
  mbrtu MODBUS/RTU（RS-485／232）

軟元件文字在設定檔裡寫成「PLC代號:軟元件」（例：glue:D400）；沒有代號的（舊設定檔）屬於第一台 PLC。
"""
import queue
import socket
import struct
import threading
import time

PROTOS = {
    "slmp": "SLMP（網路線 TCP）",
    "slmpu": "SLMP（網路線 UDP）",
    "mc1e": "MC 1E（網路線，舊機種）",
    "mc4c": "MC 4C（RS-485／RS-232）",
    "mc1c": "MC 1C（RS-485，舊機種）",
    "mbtcp": "MODBUS/TCP（網路線）",
    "mbrtu": "MODBUS/RTU（RS-485／RS-232）",
}
MODELS = {"iqr": "三菱 iQ-R（R04EN 等）", "fx5": "三菱 FX5U／FX5UC", "modbus": "MODBUS（其他廠牌）"}
MODEL_SHORT = {"iqr": "三菱 R04EN", "fx5": "三菱 FX5U", "modbus": "MODBUS"}
MC_PROTOS = ("slmp", "slmpu", "mc1e", "mc4c", "mc1c")
MB_PROTOS = ("mbtcp", "mbrtu")
SERIAL_PROTOS = ("mc4c", "mc1c", "mbrtu")
MODEL_PROTOS = {"iqr": ("slmp", "slmpu", "mbtcp", "mc1e", "mc4c", "mc1c"), "fx5": ("slmp", "slmpu", "mbtcp", "mc1e", "mc4c", "mc1c"),
                "modbus": ("mbtcp", "mbrtu")}
BAUDS = (9600, 19200, 38400, 57600, 115200)
DATA_FORMATS = ("8-N-1", "8-E-1", "8-O-1", "8-N-2", "7-E-1", "7-O-1")
BACKOFF = (5, 10, 30, 60)


def default_plcs():
    """出廠的 PLC 清單（2026-12-19 阿量定案：AOI＝FX5U、糊箱機＝R04EN 用 SLMP；印刷機力士樂預設不使用）"""
    return [
        {"id": "aoi", "name": "AOI", "note": "AOI檢測＋線速度捕捉", "model": "fx5", "proto": "slmp",
         "ip": "192.168.3.250", "port": 5000, "station": 0, "enabled": True, "auto": True},
        {"id": "glue", "name": "糊箱機", "note": "", "model": "iqr", "proto": "slmp",
         "ip": "192.168.3.10", "port": 5001, "station": 0, "enabled": True, "auto": True},
        {"id": "print", "name": "印刷機", "note": "力士樂 MLC75，由人機轉傳到 AOI", "model": "modbus", "proto": "mbtcp",
         "ip": "192.168.3.30", "port": 502, "station": 1, "enabled": False, "auto": True},
    ]


def plc_defaults(p):
    d = {"id": "", "name": "", "note": "", "model": "fx5", "proto": "slmp", "ip": "192.168.3.250", "port": 5000,
         "station": 0, "enabled": True, "auto": True, "com": "COM3", "baud": 19200, "dfmt": "8-E-1",
         "frame": 5, "sum": True, "word_order": "low_first"}
    d.update(p or {})
    return d


def plc_label(p):
    """選單上只顯示名稱；表格用「名稱（機種）」"""
    return "%s（%s）" % (p.get("name", ""), MODEL_SHORT.get(p.get("model"), ""))


# ------------------------------------------------------------------ 軟元件規格
# 名稱: (位元?, 進位（None＝依機種）, 只讀?, 3E 二進位碼, 1E 碼, ASCII 碼)
MC_DEVS = {
    "X": (True, None, True, 0x9C, 0x5820, "X*"), "Y": (True, None, False, 0x9D, 0x5920, "Y*"),
    "M": (True, 10, False, 0x90, 0x4D20, "M*"), "L": (True, 10, False, 0x92, None, "L*"),
    "F": (True, 10, False, 0x93, 0x4620, "F*"), "V": (True, 10, False, 0x94, None, "V*"),
    "B": (True, 16, False, 0xA0, 0x4220, "B*"), "SM": (True, 10, False, 0x91, None, "SM"),
    "SB": (True, 16, False, 0xA1, None, "SB"), "TS": (True, 10, True, 0xC1, 0x5453, "TS"),
    "TC": (True, 10, True, 0xC0, None, "TC"), "CS": (True, 10, True, 0xC4, 0x4353, "CS"),
    "CC": (True, 10, True, 0xC3, None, "CC"),
    "D": (False, 10, False, 0xA8, 0x4420, "D*"), "W": (False, 16, False, 0xB4, 0x5720, "W*"),
    "R": (False, 10, False, 0xAF, 0x5220, "R*"), "ZR": (False, 10, False, 0xB0, None, "ZR"),
    "SD": (False, 10, False, 0xA9, None, "SD"), "SW": (False, 16, False, 0xB5, None, "SW"),
    "TN": (False, 10, False, 0xC2, 0x544E, "TN"), "CN": (False, 10, False, 0xC5, 0x434E, "CN"),
}
# 各機種的點數上限（FX5U 依用戶手冊規格；iQ-R 依參數可調，給寬一點的上限）
FX5_MAX = {"X": 1024, "Y": 1024, "M": 32768, "L": 32768, "F": 32768, "B": 32768, "SM": 10000, "SB": 32768,
           "V": 32768, "TS": 1024, "TC": 1024, "CS": 256, "CC": 256,
           "D": 8000, "W": 32768, "R": 32768, "SD": 12000, "SW": 32768, "TN": 1024, "CN": 256}
IQR_MAX = {"X": 12288, "Y": 12288, "SM": 4096, "SD": 4096, "ZR": 1 << 24}
IQR_DEFAULT_MAX = 1 << 20
# 1C（A 相容）只支援部分軟元件，名稱固定 1 個字母
MC1C_DEVS = ("X", "Y", "M", "L", "F", "B", "D", "W", "R", "TS", "TN", "CS", "CN")
MC1E_DEVS = tuple(k for k, v in MC_DEVS.items() if v[4] is not None)


class DevError(ValueError):
    pass


def split_dev(text):
    """'glue:D400' → ('glue', 'D400')；沒有代號 → (None, 'D400')"""
    t = str(text or "").strip()
    if ":" in t:
        a, b = t.split(":", 1)
        return a.strip(), b.strip()
    return None, t


def join_dev(pid, dev):
    dev = str(dev or "").strip()
    return ("%s:%s" % (pid, dev)) if (pid and dev) else dev


def _mc_parse(plc, text):
    t = text.upper().replace(" ", "")
    model = plc.get("model")
    proto = plc.get("proto")
    for name in sorted(MC_DEVS, key=len, reverse=True):
        if not t.startswith(name) or len(t) == len(name):
            continue
        num_txt = t[len(name):]
        is_bit, base, ro, c3e, c1e, casc = MC_DEVS[name]
        if base is None:  # X／Y：FX5U 8 進位，iQ-R 16 進位
            base = 8 if model == "fx5" else 16
        try:
            num = int(num_txt, base)
        except ValueError:
            if name in ("X", "Y") and base == 8:
                raise DevError("%s：FX5U 的 %s 是 8 進位（0～7），沒有 8、9" % (t, name))
            continue
        if model == "fx5":
            if name == "ZR":
                raise DevError("%s：FX5U 沒有 ZR，請改用 R" % t)
            mx = FX5_MAX.get(name, 32768)
        else:
            mx = IQR_MAX.get(name, IQR_DEFAULT_MAX)
        if num >= mx:
            raise DevError("%s 超出這台 PLC 的範圍" % t)
        if proto == "mc1e" and c1e is None:
            raise DevError("%s：MC 1E 不能讀 %s，請改用 SLMP" % (t, name))
        if proto == "mc1c" and name not in MC1C_DEVS:
            raise DevError("%s：MC 1C 不能讀 %s，請改用 MC 4C" % (t, name))
        if proto == "mc1c" and num > 9999:
            raise DevError("%s：MC 1C 的軟元件編號最多 4 位" % t)
        return {"space": name, "addr": num, "bitspace": is_bit, "readonly": ro,
                "device": name + (("%o" % num) if base == 8 else ("%X" % num) if base == 16 else "%d" % num)}
    raise DevError("%s 不是三菱軟元件（位元 X、Y、M、L、B、F、SM；字 D、W、R、ZR、SD）" % t)


def _mits_mb_parse(plc, text, devmap):
    """三菱走 MODBUS/TCP：照樣填 D100、M10，用「MODBUS 軟元件分配」換成 MODBUS 位址"""
    d = _mc_parse(plc, text)
    r = devmap.rows.get(d["space"]) if devmap is not None else None
    if r is None:
        raise DevError("%s：MODBUS 軟元件分配表沒有 %s（到「設定 › 連線 › 進階：MODBUS 軟元件分配」加，PLC 也要有分配），或改用 SLMP" % (d["device"], d["space"]))
    if d["addr"] >= r["count"]:
        raise DevError("%s 超出 MODBUS 軟元件分配的範圍（%s 分配 %d 點）" % (d["device"], d["space"], r["count"]))
    return {"space": r["table"], "addr": r["start"] + d["addr"], "bitspace": r["table"] in ("coil", "input"),
            "readonly": d["readonly"] or r["table"] == "input", "device": d["device"]}


def _mb_parse(plc, text, devmap=None):
    t = text.upper().replace(" ", "")
    if t.isdigit() and len(t) in (5, 6) and t[0] in "0134":
        n = int(t[1:])
        if n < 1 or (len(t) == 5 and n > 9999) or n > 65536:
            raise DevError("%s：MODBUS 位址要 1～%s" % (t, "9999" if len(t) == 5 else "65536"))
        space = {"0": "coil", "1": "input", "3": "inreg", "4": "holding"}[t[0]]
        return {"space": space, "addr": n - 1, "bitspace": t[0] in "01", "readonly": t[0] in "13", "device": t}
    if devmap is not None and plc.get("use_map") and t[:1].isalpha():  # 舊設定：三菱軟元件名稱＋MODBUS 軟元件分配
        try:
            dev, num, table, addr = devmap.parse(t)
        except ValueError as e:
            raise DevError(str(e))
        return {"space": table, "addr": addr, "bitspace": table in ("coil", "input"),
                "readonly": table == "input" or dev == "X", "device": t}
    if plc.get("model") != "modbus":
        return _mits_mb_parse(plc, t, devmap)
    raise DevError("%s：MODBUS 位元填 0xxxx（線圈）或 1xxxx（只讀），字填 4xxxx（保持暫存器）或 3xxxx（只讀）" % t)


def parse_device(plc, text, devmap=None):
    if not str(text or "").strip():
        raise DevError("軟元件空白")
    if plc.get("proto") in MB_PROTOS:
        return _mb_parse(plc, str(text), devmap)
    return _mc_parse(plc, str(text))


TYPES = {"bit": (True, 1), "int16": (False, 1), "uint16": (False, 1),
         "int32": (False, 2), "uint32": (False, 2), "float32": (False, 2)}


class PlcBook:
    """設定檔裡的 PLC 清單＋軟元件解析（編譯設定時用）"""

    def __init__(self, plcs, devmap=None):
        self.list = [plc_defaults(p) for p in (plcs or [])]
        self.by_id = {p["id"]: p for p in self.list}
        self.devmap = devmap
        self.default_id = self.list[0]["id"] if self.list else None

    def check(self):
        errs = []
        seen_id, seen_name = set(), set()
        for i, p in enumerate(self.list):
            lab = "PLC 清單第 %d 台" % (i + 1)
            if not p["id"] or p["id"] in seen_id:
                errs.append("%s：代號重複或空白" % lab)
            seen_id.add(p["id"])
            n = str(p["name"]).strip()
            if not n or len(n) > 20:
                errs.append("%s：名稱要 1～20 個字" % lab)
            elif n in seen_name:
                errs.append("%s：名稱「%s」重複" % (lab, n))
            seen_name.add(n)
            if p["model"] not in MODELS:
                errs.append("%s：種類錯誤" % lab)
            elif p["proto"] not in MODEL_PROTOS[p["model"]]:
                errs.append("%s：%s 不能用 %s" % (lab, MODELS[p["model"]], PROTOS.get(p["proto"], p["proto"])))
            if p["proto"] in SERIAL_PROTOS:
                if not str(p.get("com", "")).strip():
                    errs.append("%s：串列埠空白" % lab)
                try:
                    if int(p["baud"]) not in BAUDS:
                        raise ValueError
                except (TypeError, ValueError):
                    errs.append("%s：鮑率錯誤" % lab)
                if p.get("dfmt") not in DATA_FORMATS:
                    errs.append("%s：資料格式錯誤" % lab)
                elif p["proto"] == "mc4c" and int(p.get("frame", 5)) == 5 and str(p.get("dfmt", "")).startswith("7"):
                    errs.append("%s：格式 5 是二進位，資料長度要 8 位元（%s 不行）" % (lab, p.get("dfmt")))
                if p["proto"] in ("mc4c", "mc1c"):
                    if int(p.get("frame", 5)) not in ((5, 4, 1) if p["proto"] == "mc4c" else (4, 1)):
                        errs.append("%s：報文格式錯誤（1C 不能用格式 5）" % lab)
            else:
                try:
                    ip = str(p["ip"]).strip()
                    socket.inet_aton(ip)
                    if ip.count(".") != 3:
                        raise ValueError
                except (OSError, ValueError):
                    errs.append("%s：IP 格式錯誤" % lab)
                try:
                    if not 1 <= int(p["port"]) <= 65535:
                        raise ValueError
                except (TypeError, ValueError):
                    errs.append("%s：埠號要 1～65535" % lab)
            try:
                if not 0 <= int(p.get("station", 0)) <= 255:
                    raise ValueError
            except (TypeError, ValueError):
                errs.append("%s：站號要 0～255" % lab)
        if not self.list:
            errs.append("PLC 清單至少要有一台")
        return errs

    def point(self, text, typ, label="", decimals=0, name="", write=False):
        """編譯一個軟元件格子，錯誤丟 DevError"""
        pid, dev = split_dev(text)
        pid = pid or self.default_id
        plc = self.by_id.get(pid)
        if plc is None:
            raise DevError("找不到 PLC「%s」（請在連線頁的 PLC 清單選）" % pid)
        if typ not in TYPES:
            raise DevError("%s 格式錯誤" % label)
        d = parse_device(plc, dev, self.devmap)
        is_bit, nregs = TYPES[typ]
        if is_bit and not d["bitspace"]:
            raise DevError("%s 是字，這裡要填位元（例如 %s）" % (dev.upper(), "M100" if plc["model"] != "modbus" else "00101"))
        if not is_bit and d["bitspace"]:
            raise DevError("%s 是位元，這裡要填字（例如 %s）" % (dev.upper(), "D100" if plc["model"] != "modbus" else "40101"))
        if write and d["readonly"]:
            raise DevError("%s 是只讀的，要寫入的格子不能用" % dev.upper())
        return {"device": d["device"], "plc": pid, "plc_name": plc["name"], "space": d["space"], "addr": d["addr"],
                "nregs": nregs, "type": typ, "decimals": int(decimals), "scale": 1.0, "name": name or d["device"],
                "readonly": d["readonly"], "wo": plc.get("word_order", "low_first"), "model": plc["model"],
                # 舊程式相容：table＝位元或字
                "table": ("coil" if not d["readonly"] else "input") if d["bitspace"] else "holding",
                "dev": d["space"]}

    def plan(self, points):
        """依 PLC 分組，每台合併成少數幾次批次讀取 → {pid: [(space, start, count)]}"""
        groups = {}
        for p in points:
            plc = self.by_id.get(p["plc"])
            if plc is None or not plc.get("enabled"):
                continue
            g = groups.setdefault(p["plc"], {}).setdefault(p["space"], set())
            for k in range(p["nregs"]):
                g.add(p["addr"] + k)
        out = {}
        for pid, spaces in groups.items():
            plc = self.by_id[pid]
            blocks = []
            for space, addrs in sorted(spaces.items()):
                is_bit = (MC_DEVS[space][0] if space in MC_DEVS else space in ("coil", "input"))
                limit, gap = block_limits(plc["proto"], is_bit)
                s = sorted(addrs)
                st = en = s[0]
                for a in s[1:]:
                    if a - en <= gap and a - st + 1 <= limit:
                        en = a
                    else:
                        blocks.append((space, st, en - st + 1))
                        st = en = a
                blocks.append((space, st, en - st + 1))
            out[pid] = blocks
        return out


def block_limits(proto, is_bit):
    """(一次最多幾點, 合併的空隙)"""
    if proto in MB_PROTOS:
        return (2000, 256) if is_bit else (125, 32)
    if proto in ("slmp", "slmpu"):
        return (3584, 256) if is_bit else (960, 64)
    if proto == "mc1e":
        return (256, 64) if is_bit else (256, 32)
    if proto == "mc1c":
        return (64, 16) if is_bit else (64, 16)
    return (256, 64) if is_bit else (480, 32)  # mc4c


# ------------------------------------------------------------------ 傳輸
class CommError(Exception):
    pass


class PlcError(Exception):
    """PLC 回應錯誤碼（連線還在）"""


class TcpLink:
    def __init__(self, host, port, timeout):
        self.host, self.port, self.timeout = host, int(port), timeout
        self.sock = None

    def open(self):
        self.close()
        s = socket.create_connection((self.host, self.port), timeout=self.timeout)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.settimeout(self.timeout)
        self.sock = s

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def send(self, b):
        self.sock.sendall(b)

    def recv(self, n):
        buf = b""
        while len(buf) < n:
            c = self.sock.recv(n - len(buf))
            if not c:
                raise CommError("PLC 關閉了連線")
            buf += c
        return buf

    def flush(self):
        pass


class UdpLink(TcpLink):
    """SLMP 走 UDP：一問一答，每個回應是一個封包"""

    def open(self):
        self.close()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect((self.host, self.port))
        self.buf = b""

    def send(self, b):
        self.flush()  # 丟掉上一次遲到的回應，不能配到這次的問題
        self.sock.send(b)

    def recv(self, n):
        if not self.buf:
            self.buf = self.sock.recv(65535)
        if len(self.buf) < n:
            raise CommError("PLC 回應不完整")
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def flush(self):
        self.buf = b""
        self.sock.setblocking(False)
        try:
            while True:
                self.sock.recv(65535)
        except OSError:
            pass
        finally:
            self.sock.settimeout(self.timeout)


SERIAL_FACTORY = None  # 測試時換成假的串列埠


class SerialLink:
    def __init__(self, com, baud, dfmt, timeout):
        self.com, self.baud, self.dfmt, self.timeout = com, int(baud), dfmt, timeout
        self.ser = None

    def open(self):
        self.close()
        bits, par, stop = self.dfmt.split("-")
        if SERIAL_FACTORY is not None:
            self.ser = SERIAL_FACTORY(self.com, self.baud, int(bits), par, int(stop), self.timeout)
            return
        try:
            import serial  # pyserial（打包進 EXE）
        except ImportError:
            raise CommError("沒有安裝 pyserial，不能用串列埠")
        try:
            self.ser = serial.Serial(self.com, self.baud, bytesize=int(bits), parity=par, stopbits=int(stop),
                                     timeout=self.timeout, write_timeout=self.timeout)
        except Exception as e:  # serial.SerialException
            raise OSError("打不開 %s：%s" % (self.com, e))

    def close(self):
        if self.ser is not None:
            try:
                self.ser.close()
            except Exception:  # noqa
                pass
        self.ser = None

    def flush(self):
        try:
            self.ser.reset_input_buffer()
        except Exception:  # noqa
            pass

    def send(self, b):
        self.ser.write(b)

    def recv(self, n):
        buf = b""
        end = time.monotonic() + self.timeout
        while len(buf) < n:
            c = self.ser.read(n - len(buf))
            if c:
                buf += c
            elif time.monotonic() > end:
                raise CommError("串列埠等回應逾時（%s）" % self.com)
        return buf

    def recv_until(self, pred, maxlen=4096):
        buf = b""
        end = time.monotonic() + self.timeout
        while not pred(buf):
            c = self.ser.read(1)
            if c:
                buf += c
                if len(buf) > maxlen:
                    raise CommError("串列埠回應太長")
            elif time.monotonic() > end:
                raise CommError("串列埠等回應逾時（%s）" % self.com)
        return buf


# ------------------------------------------------------------------ MODBUS
MB_EXC = {1: "不支援的功能碼", 2: "位址不存在", 3: "資料數量錯誤", 4: "PLC 處理錯誤", 6: "PLC 忙碌中"}
MB_FC = {"coil": 1, "input": 2, "holding": 3, "inreg": 4}


def crc16(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


class ModbusClient:
    def __init__(self, link, unit, rtu=False):
        self.link, self.unit, self.rtu = link, int(unit), rtu
        self.tid = 0

    def _req(self, fc, payload, resp_len=None):
        pdu = bytes([fc]) + payload
        if self.rtu:
            self.link.flush()
            adu = bytes([self.unit]) + pdu
            self.link.send(adu + struct.pack("<H", crc16(adu)))
            head = self.link.recv(3)
            if head[0] != self.unit:
                raise CommError("RTU 站號不符")
            if head[1] == (fc | 0x80):
                self.link.recv(2)
                raise PlcError("MODBUS 例外 %d：%s" % (head[2], MB_EXC.get(head[2], "未知")))
            if fc in (1, 2, 3, 4):
                rest = self.link.recv(head[2] + 2)
            else:
                rest = self.link.recv(5)
            frame = head + rest
            if crc16(frame[:-2]) != struct.unpack("<H", frame[-2:])[0]:
                raise CommError("RTU CRC 錯誤")
            return frame[1:-2]
        self.tid = (self.tid + 1) & 0xFFFF
        self.link.send(struct.pack(">HHHB", self.tid, 0, len(pdu) + 1, self.unit) + pdu)
        while True:
            tid, proto, length, unit = struct.unpack(">HHHB", self.link.recv(7))
            if length < 2 or length > 260:
                raise CommError("MODBUS 封包長度錯誤")
            body = self.link.recv(length - 1)
            if tid == self.tid:
                break
        if body[0] == (fc | 0x80):
            code = body[1] if len(body) > 1 else 0
            raise PlcError("MODBUS 例外 %d：%s" % (code, MB_EXC.get(code, "未知")))
        if body[0] != fc:
            raise CommError("回應功能碼不符")
        return body

    def read(self, space, start, count):
        fc = MB_FC[space]
        body = self._req(fc, struct.pack(">HH", start, count))
        nb = body[1]
        data = body[2:2 + nb]
        if fc in (1, 2):
            if len(data) < (count + 7) // 8:
                raise CommError("位元資料長度不足")
            return [(data[i >> 3] >> (i & 7)) & 1 for i in range(count)]
        if len(data) != count * 2:
            raise CommError("暫存器資料長度不足")
        return list(struct.unpack(">%dH" % count, data))

    def write_bits(self, space, addr, vals):
        if space != "coil":
            raise PlcError("只讀的位元不能寫")
        if len(vals) == 1:
            self._req(5, struct.pack(">HH", addr, 0xFF00 if vals[0] else 0))
        else:
            by = bytearray((len(vals) + 7) // 8)
            for i, v in enumerate(vals):
                if v:
                    by[i >> 3] |= 1 << (i & 7)
            self._req(15, struct.pack(">HHB", addr, len(vals), len(by)) + bytes(by))

    def write_words(self, space, addr, regs):
        if space != "holding":
            raise PlcError("只讀的暫存器不能寫")
        if len(regs) == 1:
            self._req(6, struct.pack(">HH", addr, regs[0] & 0xFFFF))
        else:
            self._req(16, struct.pack(">HHB", addr, len(regs), len(regs) * 2) + struct.pack(">%dH" % len(regs), *[r & 0xFFFF for r in regs]))


# ------------------------------------------------------------------ 三菱 MC
MC_ERR = {0xC051: "點數超出範圍", 0xC056: "軟元件超出範圍", 0xC059: "指令或子指令錯誤（PLC 不支援）",
          0xC05B: "軟元件不能讀寫", 0xC061: "資料長度錯誤", 0x4031: "軟元件超出範圍"}


def _mc_err(code):
    return "PLC 回應錯誤碼 %04X%s" % (code, ("：" + MC_ERR[code]) if code in MC_ERR else "")


def _unpack_bits4(data, count):
    out = []
    for b in data:
        out.append((b >> 4) & 1)
        out.append(b & 1)
    return out[:count]


def _pack_bits4(vals):
    by = bytearray((len(vals) + 1) // 2)
    for i, v in enumerate(vals):
        if v:
            by[i >> 1] |= 0x10 if i % 2 == 0 else 0x01
    return bytes(by)


class Slmp3eClient:
    """SLMP／MC 3E 二進位"""

    def __init__(self, link, model, timer=0x0010):
        self.link, self.model, self.timer = link, model, timer

    def _req(self, cmd, sub, body):
        req = struct.pack("<HHH", self.timer, cmd, sub) + body
        frame = struct.pack("<HBBHBH", 0x0050, 0x00, 0xFF, 0x03FF, 0x00, len(req)) + req
        self.link.send(frame)
        try:
            head = self.link.recv(9)
        except (socket.timeout, TimeoutError):
            if not (isinstance(self.link, UdpLink) and cmd == 0x0401):  # UDP 會掉封包：讀取再問一次；寫入不重送
                raise
            self.link.send(frame)
            head = self.link.recv(9)
        sub_h, net, pc, io, st, ln = struct.unpack("<HBBHBH", head)
        if sub_h != 0x00D0:
            raise CommError("SLMP 回應格式錯誤（%04X）" % sub_h)
        rest = self.link.recv(ln)
        end = struct.unpack("<H", rest[:2])[0]
        if end != 0:
            raise PlcError(_mc_err(end))
        return rest[2:]

    @staticmethod
    def _dev(space, addr, count):
        return struct.pack("<I", addr)[:3] + bytes([MC_DEVS[space][3]]) + struct.pack("<H", count)

    def read(self, space, start, count):
        if MC_DEVS[space][0]:
            data = self._req(0x0401, 0x0001, self._dev(space, start, count))
            return _unpack_bits4(data, count)
        data = self._req(0x0401, 0x0000, self._dev(space, start, count))
        if len(data) < count * 2:
            raise CommError("SLMP 資料長度不足")
        return list(struct.unpack("<%dH" % count, data[:count * 2]))

    def write_bits(self, space, addr, vals):
        self._req(0x1401, 0x0001, self._dev(space, addr, len(vals)) + _pack_bits4(vals))

    def write_words(self, space, addr, regs):
        self._req(0x1401, 0x0000, self._dev(space, addr, len(regs)) + struct.pack("<%dH" % len(regs), *[r & 0xFFFF for r in regs]))


class Mc1eClient:
    """MC 1E 二進位（00 位元讀、01 字讀、02 位元寫、03 字寫）"""

    def __init__(self, link, model, timer=0x000A):
        self.link, self.model, self.timer = link, model, timer

    def _req(self, cmd, space, addr, count, data=b"", resp_len=0):
        code = MC_DEVS[space][4]
        frame = struct.pack("<BBHIHBB", cmd, 0xFF, self.timer, addr, code, count & 0xFF, 0) + data
        self.link.send(frame)
        h = self.link.recv(2)
        if h[0] != (cmd | 0x80):
            raise CommError("MC 1E 回應格式錯誤")
        if h[1] != 0:
            extra = self.link.recv(1) if h[1] == 0x5B else b"\x00"
            raise PlcError("MC 1E 回應錯誤 %02X（%02X）" % (h[1], extra[0]))
        return self.link.recv(resp_len) if resp_len else b""

    def read(self, space, start, count):
        if MC_DEVS[space][0]:
            return _unpack_bits4(self._req(0x00, space, start, count, resp_len=(count + 1) // 2), count)
        d = self._req(0x01, space, start, count, resp_len=count * 2)
        return list(struct.unpack("<%dH" % count, d))

    def write_bits(self, space, addr, vals):
        self._req(0x02, space, addr, len(vals), _pack_bits4(vals))

    def write_words(self, space, addr, regs):
        self._req(0x03, space, addr, len(regs), struct.pack("<%dH" % len(regs), *[r & 0xFFFF for r in regs]))


ENQ, STX, ETX, ACK, NAK, CR, LF, DLE = 0x05, 0x02, 0x03, 0x06, 0x15, 0x0D, 0x0A, 0x10


def _sum2(b):
    return ("%02X" % (sum(b) & 0xFF)).encode()


def _ascii_devnum(space, addr, model, width):
    base = MC_DEVS[space][1]
    if base is None:
        base = 8 if model == "fx5" else 16
    s = ("%o" % addr) if base == 8 else ("%X" % addr) if base == 16 else ("%d" % addr)
    if len(s) > width:
        raise PlcError("軟元件編號太長")
    return s.rjust(width, "0")


def _dle_end(b, sl):
    """格式 5：找到沒有被跳脫的 DLE ETX，而且後面的和校驗也收到了"""
    i = 2
    while i < len(b) - 1:
        if b[i] == DLE:
            if b[i + 1] == DLE:
                i += 2
                continue
            if b[i + 1] == ETX:
                return len(b) >= i + 2 + sl
        i += 1
    return False


class Mc4cClient:
    """MC 4C（QnA 相容 4C 框架）。格式 4＝ASCII＋CR LF、格式 1＝ASCII、格式 5＝二進位。"""

    def __init__(self, link, model, station=0, frame=5, use_sum=True):
        self.link, self.model, self.station, self.frame, self.use_sum = link, model, int(station), int(frame), bool(use_sum)

    def _route(self):
        return "F8%02X00FF03FF0000" % self.station

    # --- ASCII（格式 1、4）
    def _req_ascii(self, body, want_data):
        txt = (self._route() + body).encode()
        frame = bytes([ENQ]) + txt + (_sum2(txt) if self.use_sum else b"")
        if self.frame == 4:
            frame += bytes([CR, LF])
        self.link.flush()
        self.link.send(frame)
        crlf = self.frame == 4
        sl = 2 if self.use_sum else 0

        def done(buf):
            if not buf:
                return False
            if buf[0] == STX:
                i = buf.find(bytes([ETX]))
                return i >= 0 and len(buf) >= i + 1 + sl + (2 if crlf else 0)
            if buf[0] == ACK:
                return len(buf) >= 1 + len(self._route()) + (2 if crlf else 0)
            if buf[0] == NAK:
                return len(buf) >= 1 + len(self._route()) + 4 + (2 if crlf else 0)
            return len(buf) > 64
        r = self.link.recv_until(done)
        if r[0] == NAK:
            code = int(r[1 + len(self._route()):5 + len(self._route())], 16)
            raise PlcError(_mc_err(code))
        if r[0] == ACK:
            return b""
        if r[0] != STX:
            raise CommError("MC 4C 回應格式錯誤")
        i = r.find(bytes([ETX]))
        payload = r[1:i]
        if self.use_sum and _sum2(payload + bytes([ETX])) != r[i + 1:i + 3] and _sum2(payload) != r[i + 1:i + 3]:
            raise CommError("MC 4C 和校驗錯誤")
        return payload[len(self._route()):]

    # --- 二進位（格式 5）
    def _req_bin(self, cmd, sub, body):
        route = struct.pack("<BBBBHBB", 0xF8, self.station, 0x00, 0xFF, 0x03FF, 0x00, 0x00)
        data = route + struct.pack("<HH", cmd, sub) + body
        esc = data.replace(bytes([DLE]), bytes([DLE, DLE]))
        ln = struct.pack("<H", len(data))
        frame = bytes([DLE, STX]) + ln.replace(bytes([DLE]), bytes([DLE, DLE])) + esc + bytes([DLE, ETX])
        if self.use_sum:
            frame += _sum2(ln + data)
        self.link.flush()
        self.link.send(frame)
        sl = 2 if self.use_sum else 0
        raw = self.link.recv_until(lambda b: _dle_end(b, sl))
        if raw[:2] != bytes([DLE, STX]):
            raise CommError("MC 4C 格式 5 回應格式錯誤")
        body = raw[2:len(raw) - 2 - sl].replace(bytes([DLE, DLE]), bytes([DLE]))
        if len(body) < 2:
            raise CommError("MC 4C 格式 5 回應太短")
        n = struct.unpack("<H", body[:2])[0]
        content = body[2:2 + n]
        if len(content) != n:
            raise CommError("MC 4C 格式 5 資料位元組數不符（標示 %d，實收 %d）" % (n, len(content)))
        if self.use_sum:
            got = raw[len(raw) - 2:]
            if _sum2(body[:2 + n]) != got:
                raise CommError("MC 4C 格式 5 和校驗錯誤")
        # 內容：路徑 8 bytes（F8、站號、網路、PC、I/O 2、模組站號、本站號）
        #  ＋ 回應 ID 碼 FFFFH ＋ 結束碼（0000H＝正常）＋ 資料
        # 有些機種／舊版沒有 FFFFH 回應 ID 碼，兩種都接受。
        if len(content) < 10:
            raise CommError("MC 4C 格式 5 回應太短")
        if content[0] != 0xF8:
            raise CommError("MC 4C 格式 5 回應的框架 ID 不是 F8")
        if content[8:10] == b"\xff\xff":
            if len(content) < 12:
                raise CommError("MC 4C 格式 5 回應太短")
            end = struct.unpack("<H", content[10:12])[0]
            if end != 0:
                raise PlcError(_mc_err(end))
            return content[12:]
        end = struct.unpack("<H", content[8:10])[0]
        if end != 0:
            raise PlcError(_mc_err(end))
        return content[10:]

    def read(self, space, start, count):
        is_bit = MC_DEVS[space][0]
        if self.frame == 5:
            dev = struct.pack("<I", start)[:3] + bytes([MC_DEVS[space][3]]) + struct.pack("<H", count)
            d = self._req_bin(0x0401, 0x0001 if is_bit else 0x0000, dev)
            if is_bit:
                return _unpack_bits4(d, count)
            return list(struct.unpack("<%dH" % count, d[:count * 2]))
        body = "0401%s%s%s%04X" % ("0001" if is_bit else "0000", MC_DEVS[space][5],
                                   _ascii_devnum(space, start, self.model, 6), count)
        d = self._req_ascii(body, True).decode("ascii")
        if is_bit:
            return [1 if c == "1" else 0 for c in d[:count]]
        return [int(d[i * 4:i * 4 + 4], 16) for i in range(count)]

    def write_bits(self, space, addr, vals):
        if self.frame == 5:
            dev = struct.pack("<I", addr)[:3] + bytes([MC_DEVS[space][3]]) + struct.pack("<H", len(vals))
            self._req_bin(0x1401, 0x0001, dev + _pack_bits4(vals))
            return
        body = "14010001%s%s%04X%s" % (MC_DEVS[space][5], _ascii_devnum(space, addr, self.model, 6), len(vals),
                                     "".join("1" if v else "0" for v in vals))
        self._req_ascii(body, False)

    def write_words(self, space, addr, regs):
        if self.frame == 5:
            dev = struct.pack("<I", addr)[:3] + bytes([MC_DEVS[space][3]]) + struct.pack("<H", len(regs))
            self._req_bin(0x1401, 0x0000, dev + struct.pack("<%dH" % len(regs), *[r & 0xFFFF for r in regs]))
            return
        body = "14010000%s%s%04X%s" % (MC_DEVS[space][5], _ascii_devnum(space, addr, self.model, 6), len(regs),
                                     "".join("%04X" % (r & 0xFFFF) for r in regs))
        self._req_ascii(body, False)


class Mc1cClient:
    """MC 1C（A 相容 1C 框架，格式 1／4，ASCII）：BR 位元讀、WR 字讀、BW 位元寫、WW 字寫"""

    def __init__(self, link, model, station=0, frame=4, use_sum=True):
        self.link, self.model, self.station, self.frame, self.use_sum = link, model, int(station), int(frame), bool(use_sum)

    def _req(self, cmd, space, addr, count, data=""):
        name = space[0]
        dev = name + _ascii_devnum(space, addr, self.model, 4)
        txt = ("%02XFF%s0%s%02X%s" % (self.station, cmd, dev, count & 0xFF, data)).encode()
        frame = bytes([ENQ]) + txt + (_sum2(txt) if self.use_sum else b"")
        if self.frame == 4:
            frame += bytes([CR, LF])
        self.link.flush()
        self.link.send(frame)
        crlf = 2 if self.frame == 4 else 0
        sl = 2 if self.use_sum else 0

        def done(b):
            if not b:
                return False
            if b[0] == STX:
                i = b.find(bytes([ETX]))
                return i >= 0 and len(b) >= i + 1 + sl + crlf
            if b[0] == ACK:
                return len(b) >= 5 + crlf
            if b[0] == NAK:
                return len(b) >= 7 + crlf
            return len(b) > 64
        r = self.link.recv_until(done)
        if r[0] == NAK:
            raise PlcError("MC 1C 回應錯誤碼 %s" % r[5:7].decode("ascii", "replace"))
        if r[0] == ACK:
            return ""
        if r[0] != STX:
            raise CommError("MC 1C 回應格式錯誤")
        i = r.find(bytes([ETX]))
        return r[5:i].decode("ascii")

    def read(self, space, start, count):
        if MC_DEVS[space][0]:
            d = self._req("BR", space, start, count)
            return [1 if c == "1" else 0 for c in d[:count]]
        d = self._req("WR", space, start, count)
        return [int(d[i * 4:i * 4 + 4], 16) for i in range(count)]

    def write_bits(self, space, addr, vals):
        self._req("BW", space, addr, len(vals), "".join("1" if v else "0" for v in vals))

    def write_words(self, space, addr, regs):
        self._req("WW", space, addr, len(regs), "".join("%04X" % (r & 0xFFFF) for r in regs))


def make_client(plc, timeout):
    p = plc_defaults(plc)
    pr = p["proto"]
    if pr in SERIAL_PROTOS:
        link = SerialLink(p["com"], p["baud"], p["dfmt"], timeout)
    else:
        link = (UdpLink if pr == "slmpu" else TcpLink)(p["ip"], p["port"], timeout)
    if pr in ("slmp", "slmpu"):
        c = Slmp3eClient(link, p["model"])
    elif pr == "mc1e":
        c = Mc1eClient(link, p["model"])
    elif pr == "mc4c":
        c = Mc4cClient(link, p["model"], p["station"], p["frame"], p["sum"])
    elif pr == "mc1c":
        c = Mc1cClient(link, p["model"], p["station"], p["frame"], p["sum"])
    else:
        c = ModbusClient(link, p["station"], rtu=(pr == "mbrtu"))
    return c, link


def addr_text(p):
    pr = p.get("proto")
    if pr in SERIAL_PROTOS:
        return "%s 站 %s・%s" % (p.get("com"), p.get("station"), p.get("baud"))
    return "%s:%s" % (p.get("ip"), p.get("port"))


# ------------------------------------------------------------------ 每台 PLC 一條執行緒
class PlcWorker:
    """自己連線、批次讀取、執行寫入；斷線只記一筆事件，重試間隔 5→10→30→60 秒"""

    def __init__(self, plc, timeout, event):
        self.plc = plc_defaults(plc)
        self.timeout = timeout
        self.event = event
        self.blocks = []
        self.poll_s = 1.0
        self.ops = queue.Queue()
        self.data = None       # {space: {addr: val}}
        self.data_time = 0.0
        self.state = "離線"     # 已連線／連線中／斷線／離線
        self.err = ""
        self.fail_n = 0
        self.retry_at = 0.0
        self.client = self.link = None
        self.want = False
        self.running = True
        self.kick = threading.Event()
        self.cycle_ms = 0.0
        self.thread = threading.Thread(target=self._run, name="plc-" + self.plc["id"], daemon=True)
        self.thread.start()

    def set_plan(self, blocks, poll_s):
        self.blocks = list(blocks)
        self.poll_s = poll_s

    def retry_now(self):
        self.retry_at = 0.0
        self.kick.set()

    def next_retry_s(self):
        if self.state != "斷線":
            return None
        return max(0, int(self.retry_at - time.monotonic() + 0.999))

    def stop(self):
        self.running = False
        self.kick.set()

    def _close(self):
        if self.link is not None:
            self.link.close()
        self.client = self.link = None

    def _fail(self, msg):
        self._close()
        self.data = None
        wait = BACKOFF[min(self.fail_n, len(BACKOFF) - 1)]
        self.fail_n += 1
        self.retry_at = time.monotonic() + wait
        if self.state != "斷線":
            self.event("PLC「%s」斷線：%s（之後自動重試，間隔 5→10→30→60 秒，不再重複記錄）" % (self.plc["name"], msg), "連線")
        self.state = "斷線"
        self.err = msg

    def _run(self):
        while self.running:
            if not self.want:
                if self.client is not None:
                    self._close()
                self.data = None
                self.state = "離線"
                self.kick.wait(0.2)
                self.kick.clear()
                continue
            if self.client is None:
                if time.monotonic() < self.retry_at:
                    self.kick.wait(min(0.5, self.retry_at - time.monotonic()))
                    self.kick.clear()
                    continue
                if self.state != "斷線":
                    self.state = "連線中"
                try:
                    c, link = make_client(self.plc, self.timeout)
                    link.open()
                    self.client, self.link = c, link
                    # 讀一次確認真的能通
                    self._read_all()
                    if self.fail_n:
                        self.event("PLC「%s」已重新連上（%s）" % (self.plc["name"], addr_text(self.plc)), "連線")
                    else:
                        self.event("已連線到 PLC「%s」（%s，%s）" % (self.plc["name"], PROTOS.get(self.plc["proto"]), addr_text(self.plc)), "連線")
                    self.state = "已連線"
                    self.err = ""
                    self.fail_n = 0
                except Exception as e:  # noqa 任何錯誤都當成連不上，不能讓執行緒停掉
                    self._fail(str(e) or e.__class__.__name__)
                    continue
            t0 = time.monotonic()
            try:
                while True:
                    try:
                        op = self.ops.get_nowait()
                    except queue.Empty:
                        break
                    kind, space, addr, vals, done = op
                    try:
                        if kind == "bits":
                            self.client.write_bits(space, addr, vals)
                        else:
                            self.client.write_words(space, addr, vals)
                        if done:
                            done(None)
                    except PlcError as e:
                        if done:
                            done(str(e))
                        else:
                            self.event("寫入 PLC「%s」失敗：%s" % (self.plc["name"], e), "連線")
                self._read_all()
            except PlcError as e:
                # 軟元件錯誤：連線還在，只記一次
                if self.err != str(e):
                    self.event("PLC「%s」讀取錯誤：%s" % (self.plc["name"], e), "連線")
                self.err = str(e)
            except Exception as e:  # noqa
                self._fail(str(e) or e.__class__.__name__)
                continue
            self.cycle_ms = (time.monotonic() - t0) * 1000
            rest = self.poll_s - (time.monotonic() - t0)
            if rest > 0:
                self.kick.wait(rest)
                self.kick.clear()

    def _read_all(self):
        snap = BEFORE_READ() if BEFORE_READ else None  # 讀之前的 IV4 結果編號（對位用，sheetmap.py）
        data = {}
        for space, start, count in self.blocks:
            vals = self.client.read(space, start, count)
            d = data.setdefault(space, {})
            for i, v in enumerate(vals):
                d[start + i] = v
        self.data = data
        self.snap = snap
        self.data_time = time.time()

    def write(self, kind, space, addr, vals, done=None):
        self.ops.put((kind, space, addr, list(vals), done))
        self.kick.set()


BEFORE_READ = None  # fn()：每次批次讀之前呼叫（core 設成 ShotMapper.snap）


class PlcPool:
    def __init__(self, event):
        self.event = event
        self.workers = {}
        self.lock = threading.Lock()

    def configure(self, plcs, plan, poll_ms, timeout_ms, want):
        """套用 PLC 清單；設定變了的重建執行緒"""
        with self.lock:
            keep = {}
            for p in plcs:
                p = plc_defaults(p)
                w = self.workers.pop(p["id"], None)
                key_new = {k: p.get(k) for k in ("model", "proto", "ip", "port", "station", "com", "baud", "dfmt", "frame", "sum")}
                if w is not None:
                    key_old = {k: w.plc.get(k) for k in key_new}
                    if key_old != key_new or w.timeout != timeout_ms / 1000.0:
                        w.stop()
                        w = None
                if w is None:
                    w = PlcWorker(p, timeout_ms / 1000.0, self.event)
                w.plc = p
                w.set_plan(plan.get(p["id"], []), poll_ms / 1000.0)
                w.want = bool(want and p.get("enabled") and p.get("auto", True))
                keep[p["id"]] = w
            for w in self.workers.values():
                w.stop()
            self.workers = keep

    def connect_one(self, pid, on=True):
        w = self.workers.get(pid)
        if w:
            w.want = on
            w.retry_now()

    def data(self):
        return {pid: w.data for pid, w in self.workers.items() if w.data is not None and w.state == "已連線"}

    def meta(self, pid):
        """(讀到資料的時間, 讀之前的 BEFORE_READ 值)"""
        w = self.workers.get(pid)
        return (getattr(w, "data_time", None), getattr(w, "snap", None)) if w else (None, None)

    def status(self):
        out = []
        for pid, w in self.workers.items():
            p = w.plc
            if not p.get("enabled"):
                st = "不使用"
            elif not w.want:
                st = "離線"
            else:
                st = w.state
            out.append({"id": pid, "name": p["name"], "model": p["model"], "proto": p["proto"], "state": st,
                        "err": w.err, "retry_s": w.next_retry_s(), "addr": addr_text(p), "cycle_ms": round(w.cycle_ms, 1),
                        "note": p.get("note", "")})
        return out

    def retry_all(self):
        for w in self.workers.values():
            if w.state == "斷線":
                w.retry_now()

    def write(self, pid, kind, space, addr, vals, done=None):
        w = self.workers.get(pid)
        if w is None or w.state != "已連線":
            return False
        w.write(kind, space, addr, vals, done)
        return True

    def shutdown(self):
        with self.lock:
            for w in self.workers.values():
                w.stop()
            self.workers = {}


def _why(p, e):
    """把系統的錯誤換成看得懂、知道要查哪裡的話"""
    pr, port = p["proto"], p.get("port")
    item = "MODBUS/TCP 連接設備" if pr == "mbtcp" else "SLMP 連接設備（%s）" % ("UDP" if pr == "slmpu" else "TCP")
    if pr in SERIAL_PROTOS:
        return str(e)
    if isinstance(e, ConnectionRefusedError) or (pr == "slmpu" and isinstance(e, ConnectionResetError)):
        return "PLC 沒有開埠 %s。查 GX Works3 有沒有加「%s」、埠號對不對、寫入後有沒有斷電重開" % (port, item)
    if isinstance(e, ConnectionResetError) or (isinstance(e, CommError) and "關閉了連線" in str(e)):
        if getattr(e, "early", False):
            return "PLC 一接上就切斷（還沒送資料）。多半是埠 %s 的「%s」名額被別的程式占滿：在 GX Works3 多加一個，或另外開一個專用的埠" % (port, item)
        return "PLC 收到資料後才切斷。查①埠 %s 是不是「%s」②通訊資料代碼是不是「二進位」；也可能是名額被別的程式占滿" % (port, item)
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "PLC 沒有回應。查 IP、網路線、埠號 %s，還有通訊資料代碼是不是「二進位」" % port
    return str(e)


def _early_close(link):
    """接上後先等 0.3 秒不送資料：這時就被切＝PLC 不給連（名額滿），跟資料內容無關"""
    link.sock.settimeout(0.3)
    try:
        gone = link.sock.recv(1, socket.MSG_PEEK) == b""
    except (socket.timeout, TimeoutError):
        gone = False
    except ConnectionError:
        gone = True
    finally:
        link.sock.settimeout(link.timeout)
    if gone:
        e = CommError("PLC 關閉了連線")
        e.early = True
        raise e


def test_connect(plc, timeout=4.0):  # Windows 要 2 秒多才會說「埠沒開」，等太短會誤判成沒回應
    """設定頁的「測試連線」：開連線、讀一個點，回傳 (ok, 訊息)"""
    p = plc_defaults(plc)
    try:
        c, link = make_client(p, timeout)
        link.open()
        try:
            if type(link) is TcpLink:
                _early_close(link)
            if p["proto"] in MB_PROTOS:
                c.read("holding", 0, 1)
            else:
                c.read("SM" if p["proto"] not in ("mc1e", "mc1c") else "M", 0, 1)
        finally:
            link.close()
        return True, "%s 連線成功（%s）" % (p["name"], addr_text(p))
    except PlcError as e:
        return True, "%s 已連上，但讀測試點回應：%s" % (p["name"], e)
    except Exception as e:  # noqa
        return False, "%s 連不上：%s" % (p["name"], _why(p, e))
