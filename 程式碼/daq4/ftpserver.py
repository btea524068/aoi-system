# -*- coding: utf-8 -*-
"""
內建 FTP 伺服器（只用標準函式庫）：接收基恩斯 IV4 上傳的照片。
- 支援主動模式（PORT/EPRT）與被動模式（PASV/EPSV）
- 只接受上傳（STOR/APPE），檔案內容交給 on_file 回呼處理；資料夾是虛擬的，
  IV4 建立資料夾、切換資料夾都會成功，實際存放位置由程式決定
"""
import os
import socket
import threading
import socketserver
import posixpath
import time

MAX_FILE = 64 * 1024 * 1024  # 單檔上限 64 MB（BMP 最大約 5 MB）


class FtpConfig:
    def __init__(self, user="", password="", passive_host=None):
        self.user = user
        self.password = password
        self.passive_host = passive_host


class _Handler(socketserver.StreamRequestHandler):
    timeout = 300

    def setup(self):
        super().setup()
        self.srv = self.server.owner
        self.user = None
        self.authed = False
        self.cwd = "/"
        self.pasv = None
        self.active = None
        self.rnfr = None
        self.binary = True

    def reply(self, text):
        self.wfile.write((text + "\r\n").encode("utf-8", "replace"))
        self.wfile.flush()

    def handle(self):
        peer = self.client_address[0]
        self.srv.on_session(peer, True)
        try:
            self.reply("220 DAQ FTP ready")
            while True:
                line = self.rfile.readline(4096)
                if not line:
                    break
                try:
                    text = line.decode("utf-8")
                except UnicodeDecodeError:
                    text = line.decode("latin-1")
                text = text.rstrip("\r\n")
                if not text:
                    continue
                cmd, _, arg = text.partition(" ")
                cmd = cmd.upper()
                if not self.dispatch(cmd, arg):
                    break
        except (OSError, ConnectionError):
            pass
        finally:
            self._close_pasv()
            self.srv.on_session(peer, False)

    # ---- 指令
    def dispatch(self, cmd, arg):
        if cmd == "QUIT":
            self.reply("221 Bye")
            return False
        if cmd == "USER":
            self.user = arg
            self.authed = False
            self.reply("331 Password required")
            return True
        if cmd == "PASS":
            if self.user is None:
                self.reply("503 Login with USER first")
            elif self.srv.check_login(self.user, arg):
                self.authed = True
                self.reply("230 Login successful")
            else:
                time.sleep(0.5)
                self.srv.on_event("FTP 登入失敗（帳號 %s，來源 %s）：帳號或密碼不符" % (self.user, self.client_address[0]))
                self.reply("530 Login incorrect")
            return True
        if cmd in ("SYST",):
            self.reply("215 UNIX Type: L8")
            return True
        if cmd == "FEAT":
            self.wfile.write(b"211-Features:\r\n PASV\r\n EPSV\r\n SIZE\r\n UTF8\r\n211 End\r\n")
            return True
        if cmd == "OPTS":
            self.reply("200 OK")
            return True
        if cmd == "NOOP":
            self.reply("200 OK")
            return True
        if not self.authed:
            self.reply("530 Please login")
            return True
        if cmd == "TYPE":
            self.binary = arg.strip().upper().startswith("I")
            self.reply("200 Type set")
        elif cmd in ("MODE", "STRU", "ALLO"):
            self.reply("200 OK")
        elif cmd in ("PWD", "XPWD"):
            self.reply('257 "%s" is current directory' % self.cwd)
        elif cmd in ("CWD", "XCWD"):
            self.cwd = self._path(arg)
            self.reply("250 OK")
        elif cmd in ("CDUP", "XCUP"):
            self.cwd = posixpath.dirname(self.cwd.rstrip("/")) or "/"
            self.reply("250 OK")
        elif cmd in ("MKD", "XMKD"):
            self.reply('257 "%s" created' % self._path(arg))
        elif cmd in ("RMD", "XRMD", "DELE"):
            self.reply("250 OK")
        elif cmd == "RNFR":
            self.rnfr = self._path(arg)
            self.reply("350 Ready")
        elif cmd == "RNTO":
            self.reply("250 OK")
        elif cmd == "SIZE":
            self.reply("550 No such file")
        elif cmd == "MDTM":
            self.reply("550 No such file")
        elif cmd == "PASV":
            self._open_pasv(False)
        elif cmd == "EPSV":
            self._open_pasv(True)
        elif cmd == "PORT":
            try:
                p = [int(x) for x in arg.split(",")]
                self._close_pasv()
                self.active = ("%d.%d.%d.%d" % tuple(p[:4]), p[4] * 256 + p[5])
                self.reply("200 PORT OK")
            except (ValueError, IndexError):
                self.reply("501 Bad PORT")
        elif cmd == "EPRT":
            try:
                d = arg[0]
                parts = arg.split(d)
                self._close_pasv()
                self.active = (parts[2], int(parts[3]))
                self.reply("200 EPRT OK")
            except (ValueError, IndexError):
                self.reply("501 Bad EPRT")
        elif cmd in ("LIST", "NLST", "MLSD"):
            conn = self._data_conn()
            if conn is None:
                return True
            self.reply("150 Here comes the listing")
            conn.close()
            self.reply("226 Done")
        elif cmd in ("STOR", "APPE", "STOU"):
            self._store(cmd, arg)
        elif cmd == "RETR":
            self.reply("550 Download not allowed")
        elif cmd == "ABOR":
            self.reply("226 ABOR OK")
        else:
            self.reply("502 Command not implemented")
        return True

    def _path(self, arg):
        arg = (arg or "").strip()
        if not arg:
            return self.cwd
        p = arg if arg.startswith("/") else posixpath.join(self.cwd, arg)
        p = posixpath.normpath(p)
        return p if p.startswith("/") else "/" + p

    # ---- 資料連線
    def _close_pasv(self):
        if self.pasv is not None:
            try:
                self.pasv.close()
            except OSError:
                pass
            self.pasv = None

    def _open_pasv(self, extended):
        self._close_pasv()
        self.active = None
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind((self.srv.bind_host, 0))
        s.listen(1)
        s.settimeout(15)
        self.pasv = s
        port = s.getsockname()[1]
        if extended:
            self.reply("229 Entering Extended Passive Mode (|||%d|)" % port)
            return
        ip = self.srv.cfg.passive_host or self.connection.getsockname()[0]
        if ip in ("0.0.0.0", ""):
            ip = "127.0.0.1"
        self.reply("227 Entering Passive Mode (%s,%d,%d)" % (ip.replace(".", ","), port // 256, port % 256))

    def _data_conn(self):
        try:
            if self.pasv is not None:
                conn, _ = self.pasv.accept()
                self._close_pasv()
            elif self.active is not None:
                conn = socket.create_connection(self.active, timeout=15)
                self.active = None
            else:
                self.reply("425 Use PORT or PASV first")
                return None
            conn.settimeout(60)
            return conn
        except OSError as e:
            self._close_pasv()
            self.reply("425 Can't open data connection")
            self.srv.on_event("FTP 資料連線失敗：%s" % e)
            return None

    def _store(self, cmd, arg):
        path = self._path(arg if cmd != "STOU" else "file_%d" % int(time.time() * 1000))
        conn = self._data_conn()
        if conn is None:
            return
        self.reply("150 Ok to send data")
        chunks, size, ok = [], 0, True
        try:
            while True:
                b = conn.recv(65536)
                if not b:
                    break
                size += len(b)
                if size > MAX_FILE:
                    ok = False
                    break
                chunks.append(b)
        except OSError:
            ok = False
        finally:
            try:
                conn.close()
            except OSError:
                pass
        if not ok:
            self.reply("552 Transfer aborted")
            self.srv.on_event("FTP 接收失敗：%s" % path)
            return
        try:
            self.srv.on_file(path, b"".join(chunks), cmd == "APPE", self.client_address[0])
        except Exception as e:  # noqa  存檔失敗要回報 IV4，讓 IV4 顯示傳送錯誤
            self.srv.on_event("儲存照片失敗：%s（%s）" % (path, e))
            self.reply("451 Local error")
            return
        self.reply("226 Transfer complete")


class _TCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = False
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass  # 連線錯誤已在處理程序內處理


class FtpServer:
    """on_file(path, data, append, peer)、on_event(msg)、on_session(peer, opened)"""

    def __init__(self, port, cfg, on_file, on_event=None, bind_host="0.0.0.0"):
        self.port = port
        self.cfg = cfg
        self.bind_host = bind_host
        self.on_file = on_file
        self.on_event = on_event or (lambda m: None)
        self.sessions = 0
        self.last_peer = None
        self.last_time = None
        self.lock = threading.Lock()
        self.srv = None
        self.thread = None

    def check_login(self, user, pw):
        c = self.cfg
        if str(user) != str(c.user):
            return False
        if not c.password:  # 密碼已清除：任何密碼都可登入
            return True
        return str(pw) == str(c.password)

    def on_session(self, peer, opened):
        with self.lock:
            self.sessions += 1 if opened else -1
            self.last_peer = peer
            self.last_time = time.time()

    def start(self):
        if os.name != "nt":
            _TCPServer.allow_reuse_address = True
        self.srv = _TCPServer((self.bind_host, self.port), _Handler)
        self.srv.owner = self
        self.thread = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.3},
                                       name="ftp", daemon=True)
        self.thread.start()

    def stop(self):
        if self.srv is not None:
            try:
                self.srv.shutdown()
                self.srv.server_close()
            except OSError:
                pass
            self.srv = None

    @property
    def running(self):
        return self.srv is not None
