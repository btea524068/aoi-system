# -*- coding: utf-8 -*-
"""
模擬 PLC 的通訊部分（給 sim_plc.py 和測試用）：
  SLMP／MC 3E 二進位、MC 1E 二進位、MODBUS/TCP（TCP 伺服器）
  MC 4C（格式 1／4／5）、MC 1C（格式 1／4）、MODBUS/RTU（FakeSerial，串列埠用）
記憶體依軟元件分開：mem.space("D")[100]；MODBUS 用 coil／input／holding／inreg。
"""
import socketserver
import struct
import threading
import time

import plcnet

DLE, STX, ETX, ENQ, ACK, NAK, CR, LF = 0x10, 0x02, 0x03, 0x05, 0x06, 0x15, 0x0D, 0x0A


class Memory:
    def __init__(self, model="fx5"):
        self.model = model
        self.spaces = {}
        self.lock = threading.RLock()
        self.requests = 0
        self.writes = []  # [(space, addr, vals)]

    def space(self, name):
        return self.spaces.setdefault(name, {})

    def get(self, name, addr):
        return self.spaces.get(name, {}).get(addr, 0)

    def set(self, name, addr, v):
        with self.lock:
            self.space(name)[addr] = int(v) & 0xFFFF

    def read(self, name, start, count):
        sp = self.spaces.get(name, {})
        return [sp.get(start + i, 0) for i in range(count)]

    def write(self, name, start, vals, record=True):
        with self.lock:
            sp = self.space(name)
            for i, v in enumerate(vals):
                sp[start + i] = int(v) & 0xFFFF
            if record:
                self.writes.append((name, start, list(vals)))

    def set_float(self, name, addr, value):
        raw = struct.unpack("<I", struct.pack("<f", value))[0]
        self.write(name, addr, [raw & 0xFFFF, raw >> 16], record=False)

    def set32(self, name, addr, value):
        value &= 0xFFFFFFFF
        self.write(name, addr, [value & 0xFFFF, value >> 16], record=False)


CODE3E = {v[3]: k for k, v in plcnet.MC_DEVS.items()}
CODE1E = {v[4]: k for k, v in plcnet.MC_DEVS.items() if v[4] is not None}
CODEASC = {v[5]: k for k, v in plcnet.MC_DEVS.items()}


def _bits4(vals):
    return plcnet._pack_bits4(vals)


def _unbits4(data, n):
    return plcnet._unpack_bits4(data, n)


def handle_3e(mem, req):
    """req＝整個 3E 請求 → 回應 bytes"""
    sub, net, pc, io, st, ln = struct.unpack("<HBBHBH", req[:9])
    body = req[9:9 + ln]
    timer, cmd, subc = struct.unpack("<HHH", body[:6])
    d = body[6:]
    head = lambda data, end=0: struct.pack("<HBBHBH", 0x00D0, net, pc, io, st, len(data) + 2) + struct.pack("<H", end) + data
    addr = struct.unpack("<I", d[:3] + b"\x00")[0]
    code = d[3]
    n = struct.unpack("<H", d[4:6])[0]
    space = CODE3E.get(code)
    mem.requests += 1
    if space is None:
        return head(b"", 0xC05B)
    is_bit = plcnet.MC_DEVS[space][0]
    if cmd == 0x0401:
        vals = mem.read(space, addr, n)
        if subc == 0x0001:
            return head(_bits4(vals))
        if is_bit:  # 位元件用字讀：16 點一個字（模擬器不支援）
            return head(b"", 0xC059)
        return head(struct.pack("<%dH" % n, *vals))
    if cmd == 0x1401:
        if subc == 0x0001:
            mem.write(space, addr, _unbits4(d[6:], n))
        else:
            mem.write(space, addr, list(struct.unpack("<%dH" % n, d[6:6 + 2 * n])))
        return head(b"")
    return head(b"", 0xC059)


def handle_1e(mem, req):
    cmd, pc, timer, addr, code, n, _ = struct.unpack("<BBHIHBB", req[:12])
    n = n or 256
    space = CODE1E.get(code)
    mem.requests += 1
    if space is None:
        return bytes([cmd | 0x80, 0x5B, 0x10])
    if cmd == 0x00:
        return bytes([0x80, 0]) + _bits4(mem.read(space, addr, n))
    if cmd == 0x01:
        return bytes([0x81, 0]) + struct.pack("<%dH" % n, *mem.read(space, addr, n))
    if cmd == 0x02:
        mem.write(space, addr, _unbits4(req[12:], n))
        return bytes([0x82, 0])
    if cmd == 0x03:
        mem.write(space, addr, list(struct.unpack("<%dH" % n, req[12:12 + 2 * n])))
        return bytes([0x83, 0])
    return bytes([cmd | 0x80, 0x50])


def handle_modbus_pdu(mem, pdu):
    fc = pdu[0]
    mem.requests += 1
    if fc in (1, 2, 3, 4):
        a, n = struct.unpack(">HH", pdu[1:5])
        sp = {1: "coil", 2: "input", 3: "holding", 4: "inreg"}[fc]
        vals = mem.read(sp, a, n)
        if fc in (1, 2):
            by = bytearray((n + 7) // 8)
            for i, v in enumerate(vals):
                if v:
                    by[i >> 3] |= 1 << (i & 7)
            return bytes([fc, len(by)]) + bytes(by)
        return bytes([fc, n * 2]) + struct.pack(">%dH" % n, *vals)
    if fc == 5:
        a, v = struct.unpack(">HH", pdu[1:5])
        mem.write("coil", a, [1 if v == 0xFF00 else 0])
        return pdu[:5]
    if fc == 6:
        a, v = struct.unpack(">HH", pdu[1:5])
        mem.write("holding", a, [v])
        return pdu[:5]
    if fc == 15:
        a, n, nb = struct.unpack(">HHB", pdu[1:6])
        mem.write("coil", a, [(pdu[6 + (i >> 3)] >> (i & 7)) & 1 for i in range(n)])
        return pdu[:5]
    if fc == 16:
        a, n, nb = struct.unpack(">HHB", pdu[1:6])
        mem.write("holding", a, list(struct.unpack(">%dH" % n, pdu[6:6 + 2 * n])))
        return pdu[:5]
    return bytes([fc | 0x80, 1])


def _num(space, txt, model):
    base = plcnet.MC_DEVS[space][1]
    if base is None:
        base = 8 if model == "fx5" else 16
    return int(txt, base)


def handle_4c_ascii(mem, txt):
    """txt＝ENQ 後面、和校驗前面的 ASCII（含路徑）→ (回應種類, 內容)"""
    route, body = txt[:16], txt[16:]
    cmd, sub, dc = body[0:4], body[4:8], body[8:10]
    space = CODEASC.get(dc)
    addr = _num(space, body[10:16], mem.model)
    n = int(body[16:20], 16)
    mem.requests += 1
    if cmd == "0401":
        vals = mem.read(space, addr, n)
        return "STX", route + ("".join(str(v & 1) for v in vals) if sub == "0001" else "".join("%04X" % v for v in vals))
    if sub == "0001":
        mem.write(space, addr, [1 if c == "1" else 0 for c in body[20:20 + n]])
    else:
        mem.write(space, addr, [int(body[20 + 4 * i:24 + 4 * i], 16) for i in range(n)])
    return "ACK", route


def handle_1c_ascii(mem, txt):
    st, pc, cmd, wait, dev, n = txt[0:2], txt[2:4], txt[4:6], txt[6], txt[7:12], int(txt[12:14], 16)
    space = dev[0]
    addr = _num(space, dev[1:], mem.model)
    mem.requests += 1
    if cmd == "BR":
        return "STX", st + pc + "".join(str(v & 1) for v in mem.read(space, addr, n))
    if cmd == "WR":
        return "STX", st + pc + "".join("%04X" % v for v in mem.read(space, addr, n))
    data = txt[14:]
    if cmd == "BW":
        mem.write(space, addr, [1 if c == "1" else 0 for c in data[:n]])
    else:
        mem.write(space, addr, [int(data[4 * i:4 * i + 4], 16) for i in range(n)])
    return "ACK", st + pc


class FakeSerial:
    """假的串列埠：寫入一個完整請求後，馬上把模擬 PLC 的回應放進讀取緩衝"""

    def __init__(self, mem, proto, frame=4, use_sum=True, unit=1):
        self.mem, self.proto, self.frame, self.use_sum, self.unit = mem, proto, frame, use_sum, unit
        self.rx = b""
        self.inbuf = b""

    def __call__(self, com, baud, bits, par, stop, timeout):  # 當成 SERIAL_FACTORY
        return self

    def close(self):
        pass

    def reset_input_buffer(self):
        self.rx = b""

    def read(self, n):
        out, self.rx = self.rx[:n], self.rx[n:]
        if not out:
            time.sleep(0.001)
        return out

    def write(self, b):
        self.inbuf += b
        self._try()

    def _sum(self, b):
        return ("%02X" % (sum(b) & 0xFF)).encode()

    def _try(self):
        b = self.inbuf
        sl = 2 if self.use_sum else 0
        crlf = b"\r\n" if self.frame == 4 else b""
        if self.proto == "mbrtu":
            if len(b) < 8:
                return
            fc = b[1]
            need = 8 if fc in (1, 2, 3, 4, 5, 6) else 9 + b[6]
            if len(b) < need:
                return
            frame, self.inbuf = b[:need], b[need:]
            if plcnet.crc16(frame[:-2]) != struct.unpack("<H", frame[-2:])[0]:
                return
            resp = bytes([frame[0]]) + handle_modbus_pdu(self.mem, frame[1:-2])
            self.rx += resp + struct.pack("<H", plcnet.crc16(resp))
            return
        if self.proto in ("mc4c", "mc1c") and self.frame in (1, 4):
            if b[:1] != bytes([ENQ]):
                self.inbuf = b""
                return
            if self.frame == 4:
                if not b.endswith(b"\r\n"):
                    return
                txt = b[1:-2]
            else:
                # 格式 1 沒有結尾字元：請求長度要自己算
                txt = b[1:]
                if not self._complete1(txt, sl):
                    return
            self.inbuf = b""
            if sl:
                txt, s = txt[:-2], txt[-2:]
                if self._sum(txt) != s:
                    self.rx += bytes([NAK]) + b"F800FF03FF0000" + b"7C10" + crlf
                    return
            txt = txt.decode("ascii")
            kind, content = (handle_4c_ascii if self.proto == "mc4c" else handle_1c_ascii)(self.mem, txt)
            if kind == "STX":
                body = content.encode()
                self.rx += bytes([STX]) + body + bytes([ETX]) + (self._sum(body + bytes([ETX])) if sl else b"") + crlf
            else:
                self.rx += bytes([ACK]) + content.encode() + crlf
            return
        if self.proto == "mc4c" and self.frame == 5:
            if not b.startswith(bytes([DLE, STX])):
                self.inbuf = b""
                return
            # 找到沒有被跳脫的 DLE ETX
            i = 2
            end = None
            while i < len(b) - 1:
                if b[i] == DLE:
                    if b[i + 1] == DLE:
                        i += 2
                        continue
                    if b[i + 1] == ETX:
                        end = i
                        break
                i += 1
            if end is None or len(b) < end + 2 + sl:
                return
            self.inbuf = b""
            raw = b[2:end].replace(bytes([DLE, DLE]), bytes([DLE]))
            n = struct.unpack("<H", raw[:2])[0]
            data = raw[2:2 + n]
            self.last_bad = None
            if len(data) != n:
                self.last_bad = "len"
            elif sl and self._sum(raw[:2 + n]) != b[end + 2:end + 2 + sl]:
                self.last_bad = "sum"
            route, req = data[:8], data[8:]
            cmd, sub = struct.unpack("<HH", req[:4])
            dev = req[4:]
            addr = struct.unpack("<I", dev[:3] + b"\x00")[0]
            space = CODE3E[dev[3]]
            cnt = struct.unpack("<H", dev[4:6])[0]
            self.mem.requests += 1
            if cmd == 0x0401:
                vals = self.mem.read(space, addr, cnt)
                out = _bits4(vals) if sub == 1 else struct.pack("<%dH" % cnt, *vals)
            else:
                if sub == 1:
                    self.mem.write(space, addr, _unbits4(dev[6:], cnt))
                else:
                    self.mem.write(space, addr, list(struct.unpack("<%dH" % cnt, dev[6:6 + 2 * cnt])))
                out = b""
            rid = b"" if getattr(self, "f5_no_rid", False) else b"\xff\xff"
            if self.last_bad:
                # 長度或和校驗錯：回錯誤碼（模擬 PLC 的反應）
                content = route + rid + struct.pack("<H", 0x7151 if self.last_bad == "sum" else 0x7155)
            else:
                content = route + rid + struct.pack("<H", 0) + out
            ln = struct.pack("<H", len(content))
            frame = bytes([DLE, STX]) + (ln + content).replace(bytes([DLE]), bytes([DLE, DLE])) + bytes([DLE, ETX])
            if sl:
                frame += self._sum(ln + content)
            self.rx += frame

    def _complete1(self, txt, sl):
        try:
            if self.proto == "mc4c":
                if len(txt) < 36:
                    return False
                cmd, sub, n = txt[16:20], txt[20:24], int(txt[32:36], 16)
                if cmd == b"0401":
                    need = 36
                else:
                    need = 36 + (n if sub == b"0001" else 4 * n)
                return len(txt) >= need + sl
            if len(txt) < 14:
                return False
            cmd, n = txt[4:6], int(txt[12:14], 16)
            need = 14 if cmd in (b"BR", b"WR") else 14 + (n if cmd == b"BW" else 4 * n)
            return len(txt) >= need + sl
        except ValueError:
            return False


# ------------------------------------------------------------------ TCP 伺服器
class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        sock = self.request
        mem, proto = self.server.mem, self.server.proto
        try:
            while True:
                if proto == "slmp":
                    head = self._recv(sock, 9)
                    ln = struct.unpack("<H", head[7:9])[0]
                    req = head + self._recv(sock, ln)
                    sock.sendall(handle_3e(mem, req))
                elif proto == "mc1e":
                    head = self._recv(sock, 12)
                    cmd, n = head[0], head[10] or 256
                    extra = b""
                    if cmd == 0x02:
                        extra = self._recv(sock, (n + 1) // 2)
                    elif cmd == 0x03:
                        extra = self._recv(sock, n * 2)
                    sock.sendall(handle_1e(mem, head + extra))
                else:
                    head = self._recv(sock, 7)
                    tid, pr, ln, unit = struct.unpack(">HHHB", head)
                    pdu = self._recv(sock, ln - 1)
                    resp = handle_modbus_pdu(mem, pdu)
                    sock.sendall(struct.pack(">HHHB", tid, 0, len(resp) + 1, unit) + resp)
        except (ConnectionError, OSError):
            pass

    @staticmethod
    def _recv(sock, n):
        buf = b""
        while len(buf) < n:
            c = sock.recv(n - len(buf))
            if not c:
                raise ConnectionError
            buf += c
        return buf


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_server(mem, proto, port, host="0.0.0.0"):
    srv = Server((host, port), _Handler)
    srv.mem, srv.proto = mem, proto
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
