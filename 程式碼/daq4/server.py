# -*- coding: utf-8 -*-
"""AOI生產優化系統 網頁伺服器：本機視窗與遠端（手機 / 人機）共用"""
import os
import re
import datetime
import json
import time
import secrets
import mimetypes
import threading
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

import core
import iv4 as iv4_mod
import auth as auth_mod
import orders as orders_mod
import files as files_mod
import notify as notify_mod

ROLE_LEVEL = {"none": 0, "view": 1, "ops": 2, "admin": 3}


class WebApp:
    def __init__(self, engine, ui_dir):
        self.e = engine
        self.ui_dir = ui_dir
        self.local_token = secrets.token_hex(16)
        self.port = None
        self.quit_cb = None
        self.auth = engine.auth

    # ---- 身分
    #   role：這台裝置能做什麼。admin = 工業電腦上的程式視窗；ops / view = 手機、人機（要先登入）
    #   session：登入的帳號（決定權限頁、設定頁、按鈕密碼保護）
    def is_local(self, cookies, client_ip):
        return cookies.get("daq_local") == self.local_token and client_ip in ("127.0.0.1", "::1")

    def role_of(self, cookies, client_ip, sess):
        if self.is_local(cookies, client_ip):
            return "admin"
        w = self.e.cfg["web"]
        if not w.get("enabled", True) or sess is None:
            return "none"
        return "ops" if w.get("allow_ops") else "view"


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "DAQ"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        # ---- 共用
        def _cookies(self):
            out = {}
            for part in (self.headers.get("Cookie") or "").split(";"):
                if "=" in part:
                    k, v = part.strip().split("=", 1)
                    out[k] = v
            return out

        def _sess(self, touch=False):
            if not hasattr(self, "_s_cache"):
                self._s_cache = app.auth.get(self._cookies().get("daq_sess"), touch=touch)
            return self._s_cache

        def _local(self):
            return app.is_local(self._cookies(), self.client_address[0])

        def _role(self):
            return app.role_of(self._cookies(), self.client_address[0], self._sess())

        def _btn(self, key):
            """主畫面按鈕密碼保護：沒有足夠層級就回 403，畫面會跳登入視窗"""
            if app.auth.button_ok(self._sess(), key):
                return True
            need = int(app.auth.data["buttons"].get(key, 0))
            self._send(403, {"ok": False, "need_login": True, "button": key, "need": need,
                             "error": "這個按鈕需要「%s」以上的帳號" % app.auth.data["accounts"][need - 1]["name"]})
            return False

        def _need_level(self, key, lvl=2):
            if app.auth.level(self._sess(), key) >= lvl:
                return True
            self._send(403, {"ok": False, "error": "沒有權限（請用有權限的帳號登入）"})
            return False

        def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            elif isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                if isinstance(v, list):
                    for vv in v:
                        self.send_header(k, vv)
                else:
                    self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _deny(self, role):
            return self._send(401 if role == "none" else 403,
                              {"error": "請先登入" if role == "none" else
                               ("手機、人機只能觀看" if role in ("view", "ops") else "沒有操作權限")})

        def _need(self, role, level):
            if ROLE_LEVEL[role] < ROLE_LEVEL[level]:
                self._deny(role)
                return False
            return True

        def _read_body(self):
            # 一定要把整個 body 讀完，否則同一條連線的下一個請求會錯亂
            n = int(self.headers.get("Content-Length") or 0)
            if n > 5 * 1024 * 1024:
                self.close_connection = True
                raise ValueError("資料太大")
            self._raw = self.rfile.read(n) if n else b""

        def _body(self):
            return self._raw

        def _json(self):
            d = json.loads(self._body().decode("utf-8") or "{}")
            if not isinstance(d, dict):
                raise ValueError("格式不對")
            return d

        def _crash(self, ex):
            """沒料到的錯誤：回應並記下來，不能直接斷線讓畫面卡住"""
            app.e.event("畫面操作出錯（%s）：%s：%s" % (self.path.split("?")[0], type(ex).__name__, ex), "異常")
            try:
                self._send(400, {"ok": False, "error": "操作失敗：%s" % ex})
            except OSError:
                pass

        def _same_origin(self):
            # 防止其他網站代為送出操作：POST 必須來自本系統頁面
            origin = self.headers.get("Origin")
            if not origin:
                return True
            host = self.headers.get("Host", "")
            return urllib.parse.urlparse(origin).netloc == host

        # ---- GET
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            self.__dict__.pop("_s_cache", None)
            try:
                self._get()
            except (ConnectionError, BrokenPipeError):
                pass
            except Exception as ex:  # noqa
                self._crash(ex)

        def _get(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            e = app.e
            path = u.path
            if path == "/" or path == "/index.html":
                tok = q.get("t", [None])[0]
                if tok and tok == app.local_token and self.client_address[0] in ("127.0.0.1", "::1"):
                    return self._send(302, "", "text/plain", {"Location": "/", "Set-Cookie": "daq_local=%s; Path=/; HttpOnly; SameSite=Strict" % tok})
                return self._static("index.html")
            if path.startswith("/ui/"):
                return self._static(path[4:])
            if path == "/favicon.ico":
                return self._static("icon.png")
            role = self._role()
            if path == "/api/whoami":
                w = e.cfg["web"]
                return self._send(200, {"role": role, "app": core.APP_NAME, "version": core.APP_VERSION, "build": core.BUILD_DATE,
                                        "web_enabled": bool(w.get("enabled", True)),
                                        "me": app.auth.me(self._sess()),
                                        "log_open": bool(e.cfg.get("ui", {}).get("log_open", True)),
                                        "view_fit": bool(e.cfg.get("ui", {}).get("view_fit", False)),
                                        "view_zoom": float(e.cfg.get("ui", {}).get("view_zoom", 1.0) or 1.0)})
            if not self._need(role, "view"):
                return
            if path == "/api/state":
                s = state_for(e, q, role)
                s["me"] = app.auth.me(self._sess())
                return self._send(200, s)
            if path == "/api/tags":
                return self._send(200, e.tag_meta())
            if path == "/api/files":
                return self._send(200, {"folder": e.output_dir(), "files": e.list_files()})
            if path == "/api/file":
                r = e.read_file(q.get("name", [""])[0], max_rows=int(q.get("max", ["2000"])[0]))
                return self._send(200, r) if r else self._send(404, {"error": "找不到檔案"})
            if path == "/download":
                p = e.safe_file_path(q.get("name", [""])[0])
                if not p:
                    return self._send(404, {"error": "找不到檔案"})
                with e.lock:
                    with open(p, "rb") as f:
                        data = f.read()
                fn = os.path.basename(p)
                return self._send(200, data, "text/csv; charset=utf-8",
                                  {"Content-Disposition": "attachment; filename=\"data.csv\"; filename*=UTF-8''%s" % urllib.parse.quote(fn)})
            if path == "/api/aoi/photo":
                try:
                    data, ct = e.aoi.photo(int(q.get("sid", ["0"])[0]), int(q.get("i", ["0"])[0]))
                except ValueError:
                    data, ct = None, None
                if data is None:
                    return self._send(404, {"error": "照片不存在"})
                return self._send(200, data, ct, {"Cache-Control": "private, max-age=3600"})
            if path == "/api/aoi/file":
                data, ct = e.aoi.read_file(q.get("folder", [""])[0], q.get("name", [""])[0])
                if data is None:
                    return self._send(404, {"error": "照片不存在"})
                return self._send(200, data, ct)
            if path == "/api/aoi/wall":
                if not e.feature("wall"):
                    return self._send(403, {"error": "瑕疵照片牆未開啟"})
                g = lambda k, dv="": q.get(k, [dv])[0]
                try:
                    return self._send(200, e.aoi.wall(g("folder") or None, int(g("limit", "24")), g("scope", "batch"), g("pos"), int(g("page", "1"))))
                except ValueError:
                    return self._send(400, {"error": "參數錯誤"})
            if path == "/api/aoi/batches":
                snap = e.aoi.snapshot()
                return self._send(200, {"batches": e.aoi.list_batches(), "current": snap["batch"]["name"] if snap["batch"] else None})
            if path == "/api/aoi/ng":
                return self._send(200, e.aoi.ng_list(q.get("folder", [""])[0] or None))
            if path == "/api/aoi/sheet":
                try:
                    r = e.aoi.sheet_files(q.get("folder", [""])[0], int(q.get("seq", ["0"])[0]))
                except ValueError:
                    r = None
                return self._send(200, r) if r else self._send(404, {"error": "找不到這張紙"})
            if path == "/api/aoi/ng_csv":
                data, folder = e.aoi.ng_csv_bytes(q.get("folder", [""])[0] or None)
                fn = "NG分析_%s.csv" % folder
                return self._send(200, data, "text/csv; charset=utf-8",
                                  {"Content-Disposition": "attachment; filename=\"ng.csv\"; filename*=UTF-8''%s" % urllib.parse.quote(fn)})
            if path == "/api/reject/csv":
                fn = "剔除紀錄_%s.csv" % (e.rejector.batch or "AOI")
                return self._send(200, e.rejector.csv_bytes(), "text/csv; charset=utf-8",
                                  {"Content-Disposition": "attachment; filename=\"reject.csv\"; filename*=UTF-8''%s" % urllib.parse.quote(fn)})
            if path == "/api/spc":
                if not e.feature("spc"):
                    return self._send(403, {"error": "SPC 功能未開啟"})
                return self._send(200, {"batch": e.spc.batch, "rows": e.spc.table(e.cfg.get("spc", {}).get("limits") or [])})
            if path.startswith("/api/fm/"):
                return self._fm_get(path[len("/api/fm/"):], q, role)
            if not self._need(role, "ops"):
                return
            if path == "/api/malarm":
                if role == "none":
                    return self._deny(role)
                if not self._need_level("alarm.page", auth_mod.VIEW):
                    return
                out = e.malarm.snapshot()
                names = {p["id"]: p["name"] for p in e.cfg.get("plcs", [])}
                al = e.cfg.get("alarm") or {}
                out["resets"] = [{"name": r.get("name", ""), "on": bool(r.get("on", True)),
                                  "plc": names.get(core.plcnet.split_dev(r.get("dev", ""))[0] or "", ""),
                                  "dev": core.plcnet.split_dev(r.get("dev", ""))[1], "ms": r.get("ms", 500),
                                  "last": out["reset"].get(r.get("name", ""), "")} for r in al.get("resets") or []]
                out["plcs"] = [p["name"] for p in e.cfg.get("plcs", [])]
                out["reasons"] = list((e.cfg.get("downtime") or {}).get("reasons") or [])
                out["planned"] = list((e.cfg.get("oee") or {}).get("planned") or [])
                sh = e.shifts.snapshot()
                out["shift"] = {"cur": sh["cur"], "since": sh["since"]}
                out["stops"] = e.downtime.between(sh["since"] or time.strftime("%Y-%m-%d 00:00:00"), "9999") if sh["since"] else []
                out["poll_ms"] = e.cfg["plc"].get("poll_ms", 1000)
                return self._send(200, out)
            if path == "/api/malarm/csv":
                fn = "機台異常_%s.csv" % time.strftime("%Y%m%d")
                return self._send(200, e.malarm.history_csv().encode("utf-8"), "text/csv; charset=utf-8",
                                  {"Content-Disposition": "attachment; filename=\"alarm.csv\"; filename*=UTF-8''%s" % urllib.parse.quote(fn)})
            if path == "/api/alarm_list/csv":
                if role != "admin":
                    return self._deny(role)
                names = {p["id"]: p["name"] for p in e.cfg.get("plcs", [])}
                body = core.malarm_mod.list_to_csv((e.cfg.get("alarm") or {}).get("list") or [], names)
                return self._send(200, body.encode("utf-8"), "text/csv; charset=utf-8",
                                  {"Content-Disposition": "attachment; filename=\"alarms.csv\"; filename*=UTF-8''%s" % urllib.parse.quote("異常清單.csv")})
            if path == "/api/timing":
                if role != "admin":
                    return self._deny(role)
                return self._send(200, {"values": e.timing_read(), "road": e.road_info()})
            if path == "/api/lsgain":
                if role != "admin":
                    return self._deny(role)
                return self._send(200, dict(e.lsgain_read(), ok=True))
            if path == "/api/backups":
                if role != "admin":
                    return self._deny(role)
                return self._send(200, {"list": e.backup_list(), "last": getattr(e, "last_backup", None),
                                        "folder": e.backup_dir()})
            if path == "/api/shift":
                return self._send(200, e.shifts.snapshot())
            if path == "/api/downtime/csv":
                m = q.get("month", [""])[0] or None
                fn = "停機紀錄_%s.csv" % (m or time.strftime("%Y%m"))
                return self._send(200, e.downtime.csv_bytes(m), "text/csv; charset=utf-8",
                                  {"Content-Disposition": "attachment; filename=\"downtime.csv\"; filename*=UTF-8''%s" % urllib.parse.quote(fn)})
            if path == "/api/factory":
                if role != "admin":
                    return self._deny(role)
                return self._send(200, e.factory_info())
            if path == "/api/reports":
                if role != "admin" or app.auth.level(self._sess(), "data.report") < auth_mod.VIEW:
                    return self._send(403, {"error": "沒有權限"})
                folder = report_folder(e)
                out = []
                for root, _, fs in os.walk(folder) if os.path.isdir(folder) else []:
                    for n in fs:
                        if n.endswith(".html"):
                            fp = os.path.join(root, n)
                            st = os.stat(fp)
                            rel = os.path.relpath(fp, folder).replace("\\", "/")
                            pdf = os.path.splitext(fp)[0] + ".pdf"
                            out.append({"name": rel, "size": st.st_size, "pdf": os.path.isfile(pdf), "mt": st.st_mtime,
                                        "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime))})
                out.sort(key=lambda x: x["mt"], reverse=True)
                return self._send(200, {"folder": folder, "reports": out[:200]})
            if path == "/api/report":
                if role != "admin" or app.auth.level(self._sess(), "data.report") < auth_mod.VIEW:
                    return self._send(403, {"error": "沒有權限"})
                rel = q.get("name", [""])[0].replace("\\", "/")
                base = os.path.abspath(report_folder(e))
                fp = os.path.abspath(os.path.join(base, rel))
                want_pdf = q.get("pdf", [""])[0] == "1"
                if want_pdf:
                    fp = os.path.splitext(fp)[0] + ".pdf"
                if not fp.startswith(base + os.sep) or not fp.endswith(".pdf" if want_pdf else ".html") or not os.path.isfile(fp):
                    return self._send(404, {"error": "找不到報告"})
                with open(fp, "rb") as f:
                    return self._send(200, f.read(), "application/pdf" if want_pdf else "text/html; charset=utf-8")
            if path == "/api/auth":
                if role != "admin" or self._sess() is None:
                    return self._send(401, {"error": "請先登入"})
                return self._send(200, app.auth.view(self._sess()))
            if path == "/api/auth/genpw":
                return self._send(200, {"pw": auth_mod.gen_password()})
            if path == "/api/config":
                if role != "admin":
                    return self._deny(role)
                cfg = e.get_config()
                ftp = cfg.get("ftp", {})
                has_pw = bool(ftp.pop("password", ""))
                nt = cfg.get("notify") or {}
                for k in ("line_token", "tg_token"):
                    if nt.get(k):
                        nt[k] = notify_mod.MASK
                return self._send(200, {"config": cfg, "type_labels": core.TYPE_LABELS, "type_order": core.TYPE_ORDER,
                                        "word_types": core.WORD_TYPES, "io_items": [[k, l, d, rw] for k, l, d, rw in core.IO_ITEMS],
                                        "config_path": e.cfg_path, "output_dir": e.output_dir(), "role": role,
                                        "lan_urls": ["http://%s:%s" % (ip, app.port) for ip in lan_addresses()],
                                        "running_port": app.port, "ftp_has_password": has_pw})
            if path == "/api/orders":
                if role == "none":
                    return self._deny(role)
                return self._send(200, e.orders.snapshot())
            if path == "/api/orders/versions":
                if role == "none":
                    return self._deny(role)
                g = lambda k, dv="": q.get(k, [dv])[0]
                try:
                    return self._send(200, e.orders.versions(g("fid"), g("q"), g("sort", "new"), int(g("offset", 0)),
                                                             int(g("limit", 30))))
                except ValueError:
                    return self._send(400, {"ok": False, "error": "參數錯誤"})
            if path == "/api/default_map":
                return self._send(200, core.DEFAULT_DEVICE_MAP)
            if path == "/api/tags_export":
                with e.lock:
                    data = core.tags_to_csv(e.cfg["tags"], e.cfg["plcs"])
                return self._send(200, data, "text/csv; charset=utf-8",
                                  {"Content-Disposition": "attachment; filename=\"tags.csv\"; filename*=UTF-8''%s" % urllib.parse.quote("點位表.csv")})
            return self._send(404, {"error": "not found"})

        def _static(self, name):
            name = name.split("?")[0]
            p = os.path.normpath(os.path.join(app.ui_dir, name))
            if not p.startswith(os.path.normpath(app.ui_dir) + os.sep) or not os.path.isfile(p):
                return self._send(404, {"error": "not found"})
            with open(p, "rb") as f:
                data = f.read()
            ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            if p.endswith(".js"):
                ctype = "text/javascript; charset=utf-8"
            return self._send(200, data, ctype)

        # ---- POST
        def do_POST(self):
            self.__dict__.pop("_s_cache", None)
            self._raw = b""
            try:
                self._read_body()
                self._post()
            except (ConnectionError, BrokenPipeError):
                pass
            except (ValueError, KeyError, TypeError) as ex:
                try:
                    self._send(400, {"ok": False, "error": "資料錯誤：%s" % ex})
                except OSError:
                    pass
            except Exception as ex:  # noqa
                self._crash(ex)

        def _post(self):
            u = urllib.parse.urlparse(self.path)
            e = app.e
            path = u.path
            if not self._same_origin():
                return self._send(403, {"error": "來源不符"})
            if path == "/api/login":
                d = self._json()
                local = self._local()
                if not local and not e.cfg["web"].get("enabled", True):
                    return self._send(403, {"ok": False, "error": "網頁功能未開啟"})
                old = self._cookies().get("daq_sess")
                try:
                    s = app.auth.login(d.get("user", ""), d.get("password", ""), self.client_address[0], local)
                except auth_mod.AuthError as ex:
                    time.sleep(0.3)
                    return self._send(403, {"ok": False, "error": str(ex)})
                if old:
                    with app.auth.lock:
                        app.auth.sessions.pop(old, None)
                return self._send(200, {"ok": True, "me": app.auth.me(s)}, headers={
                    "Set-Cookie": "daq_sess=%s; Path=/; HttpOnly; SameSite=Strict" % s.token})
            if path == "/api/logout":
                app.auth.logout(self._cookies().get("daq_sess"))
                return self._send(200, {"ok": True}, headers={"Set-Cookie": "daq_sess=; Path=/; Max-Age=0"})
            if path == "/api/touch":
                s = self._sess(touch=True)
                return self._send(200, {"ok": True, "me": app.auth.me(s)})
            self._sess(touch=True)  # 有按按鈕就算有操作（自動登出計時重來）
            role = self._role()
            if not self._need(role, "ops"):
                return
            if path == "/api/connect":
                e.set_connected(True)
                return self._send(200, {"ok": True})
            if path == "/api/disconnect":
                e.set_connected(False)
                return self._send(200, {"ok": True})
            if path == "/api/press":
                d = self._json()
                key, action = d.get("key"), d.get("action")
                if key in ("start_btn", "stop_btn") and action == "toggle":
                    if not self._btn("collect"):
                        return
                    ok = e.press_toggle(key)
                else:
                    return self._send(400, {"ok": False, "error": "未知的按鈕"})
                return self._send(200 if ok else 409, {"ok": ok, "error": "" if ok else "尚未連線到 PLC"})
            if path == "/api/plc/retry":
                e.plc_retry()
                return self._send(200, {"ok": True})
            if path == "/api/aoi/press":
                d = self._json()
                if d.get("key") not in ("start_btn", "stop_btn"):
                    return self._send(400, {"ok": False, "error": "未知的按鈕"})
                if not self._btn("aoi_check"):
                    return
                ok = e.press_aoi(d["key"])
                return self._send(200 if ok else 409, {"ok": ok, "error": "" if ok else "尚未連線到 PLC"})
            if path == "/api/aoi/rejudge":
                d = self._json()
                if not self._btn("rejudge"):
                    return
                j = d.get("judge")
                who = app.auth.display_name(self._sess()) if self._sess() else ""
                try:
                    sh = e.aoi.rejudge(int(d.get("sid", -1)), j if j in ("OK", "NG") else None, who)
                except (ValueError, TypeError) as ex:
                    return self._send(400, {"ok": False, "error": str(ex)})
                return self._send(200, {"ok": True, "sheet": sh})
            if path == "/api/aoi/reset_totals":
                e.aoi.reset_totals()
                return self._send(200, {"ok": True})
            if path == "/api/iv4/connect":
                e.iv4.set_connected(True)
                e.set_ui_option("iv4_on", True)
                return self._send(200, {"ok": True})
            if path == "/api/iv4/disconnect":
                e.iv4.set_connected(False)
                e.set_ui_option("iv4_on", False)
                return self._send(200, {"ok": True})
            if path == "/api/iv4/cmd":
                return self._send(200, iv4_cmd(e, self._json()))
            if path == "/api/iv4/backup":
                d = self._json()
                if not self._need_level("aoi.backup", 1 if d.get("op") in ("list", "compare") else 2):
                    return
                who = app.auth.display_name(self._sess()) if self._sess() else ""
                return self._send(200, iv4_backup(e, d, who))
            if path == "/api/iv4/test":
                d = self._json()
                c = iv4_mod.Iv4Client(str(d.get("ip", "")).strip(), int(d.get("port") or 8500), 3.0)
                try:
                    c.connect()
                    v = c.cmd("VI")
                    return self._send(200, {"ok": True, "result": " ".join(v)})
                except (OSError, iv4_mod.Iv4Error) as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
                finally:
                    c.close()
            if path == "/api/ftp_password":
                if role != "admin":
                    return self._send(403, {"ok": False, "error": "FTP 密碼只能在工業電腦上修改"})
                if not self._need_level("conn"):
                    return
                d = self._json()
                try:
                    if d.get("clear"):
                        with e.lock:
                            e.cfg["ftp"]["password"] = ""
                            e._write_config(e.cfg)
                            e.ftp_cfg.password = ""
                        e.event("FTP 密碼已清除（忘記密碼）")
                    else:
                        if not str(d.get("new", "")):
                            raise ValueError("新密碼不可空白")
                        e.set_ftp_password(d.get("old", ""), d.get("new", ""))
                except ValueError as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
                return self._send(200, {"ok": True})
            if path == "/api/recipe":
                d = self._json()
                op = d.get("op")
                who = app.auth.display_name(self._sess()) if self._sess() else ""
                if op in ("plan", "apply"):
                    # 選版號時套用：照原本選版號的權限
                    if app.auth.level(self._sess(), "order.cust") < auth_mod.EDIT and not self._btn("order"):
                        return
                elif op == "get":
                    if role == "none":
                        return self._deny(role)
                    if not self._need_level("order.recipe", auth_mod.VIEW):
                        return
                else:
                    if role != "admin":
                        return self._deny(role)
                    if not self._need_level("order.recipe"):
                        return
                cid, ver = str(d.get("fid") or d.get("cid", "")), str(d.get("version", ""))
                try:
                    if op == "get":
                        out = {"recipe": e.orders.get_recipe(cid, ver)}
                    elif op == "read_iv4":
                        out = {"draft": e.recipe_read_iv4()}
                    elif op == "diff":
                        out = {"rows": e.recipe_diff(e.orders.get_recipe(cid, ver), d.get("recipe") or {})}
                    elif op == "save":
                        r, rows = e.recipe_save(cid, ver, d.get("recipe") or {}, who)
                        out = {"recipe": r, "rows": rows}
                    elif op == "delete":
                        e.orders.set_recipe(cid, ver, None)
                        e.event("刪除配方：%s%s" % (e.orders.label(cid, ver), "，" + who if who else ""), "設定")
                        out = {}
                    elif op == "copy":
                        out = {"recipe": e.recipe_copy(str(d.get("src_fid") or d.get("src_cid", "")), str(d.get("src_version", "")), cid, ver,
                                                       who, bool(d.get("overwrite")))}
                    elif op == "plan":
                        out = e.recipe_plan(cid, ver)
                    elif op == "apply":
                        out = {"results": e.recipe_apply(cid, ver, who)}
                    elif op == "photo_name":
                        e.orders.set_photo_name(cid, d.get("mode", "default"), d.get("prefix", ""))
                        out = {}
                    else:
                        return self._send(400, {"ok": False, "error": "未知的操作"})
                except orders_mod.OrderError as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
                except Exception as ex:  # noqa  IV4 沒連線、逾時等
                    return self._send(200, {"ok": False, "error": str(ex)})
                out["ok"] = True
                out["orders"] = e.orders.snapshot()
                return self._send(200, out)
            if path == "/api/orders":
                d = self._json()
                op = d.get("op")
                if op in ("select_customer", "select_factory", "select_version", "quick"):
                    if app.auth.level(self._sess(), "order.cust") < auth_mod.EDIT and not self._btn("order"):
                        return
                else:
                    if role != "admin":
                        return self._deny(role)
                    if not self._need_level("order.cust"):
                        return
                try:
                    e.order_op(op, d)
                except orders_mod.OrderError as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
                return self._send(200, {"ok": True, "orders": e.orders.snapshot()})
            if path == "/api/machine_reset":
                if not self._btn("reset"):
                    return
                s = self._sess()
                try:
                    res = e.machine_reset(app.auth.display_name(s) if s else "")
                except ValueError as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
                return self._send(200, {"ok": all(r["ok"] for r in res), "results": res})
            if path == "/api/shift":
                if not self._btn("shift"):
                    return
                d = self._json()
                s = self._sess()
                try:
                    r = e.switch_shift(str(d.get("name", "")), bool(d.get("force")), app.auth.display_name(s) if s else "")
                except ValueError as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
                return self._send(200, r)
            if path == "/api/plc/test":
                if role != "admin":
                    return self._deny(role)
                ok, msg = core.plcnet.test_connect(self._json().get("plc") or {})
                return self._send(200, {"ok": ok, "msg": msg})
            if path == "/api/timing/write":
                if role != "admin" or not self._need_level("aoi.timing"):
                    return self._deny(role) if role != "admin" else None
                if not self._btn("timing"):
                    return
                s = self._sess()
                return self._send(200, {"ok": True, "results": e.timing_write(app.auth.display_name(s) if s else "")})
            if path == "/api/lsgain/write":
                if role != "admin" or not self._need_level("aoi.timing"):
                    return self._deny(role) if role != "admin" else None
                if not self._btn("timing"):
                    return
                s = self._sess()
                try:
                    v = e.lsgain_write(self._json().get("value"), app.auth.display_name(s) if s else "")
                except ValueError as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
                return self._send(200, {"ok": True, "value": v, "last_write": e.cfg["lsgain"]["last_write"]})
            if path == "/api/alarm_list/import":
                if role != "admin" or not self._need_level("alarm.list"):
                    return self._deny(role) if role != "admin" else None
                fn = urllib.parse.unquote(self.headers.get("X-Filename", "list.csv"))
                names = {p["name"]: p["id"] for p in e.cfg.get("plcs", [])}
                try:
                    items, errs = core.malarm_mod.parse_list(self._body(), fn, names, e.cfg["downtime"].get("reasons") or [])
                except Exception as ex:  # noqa
                    return self._send(200, {"ok": False, "error": "讀不懂這個檔案：%s" % ex})
                return self._send(200, {"ok": True, "items": items, "errors": errs})
            if path == "/api/backup/now":
                if role != "admin" or not self._need_level("data.backup"):
                    return self._deny(role) if role != "admin" else None
                s = self._sess()
                try:
                    return self._send(200, {"ok": True, "last": e.backup_now(who=app.auth.display_name(s) if s else "")})
                except OSError as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
            if path == "/api/backup/restore":
                if role != "admin" or not self._need_level("data.backup"):
                    return self._deny(role) if role != "admin" else None
                d = self._json()
                if d.get("confirm") != "還原":
                    return self._send(200, {"ok": False, "error": "請輸入「還原」兩個字"})
                s = self._sess()
                try:
                    got = e.backup_restore(str(d.get("name", "")), list(d.get("parts") or []),
                                           app.auth.display_name(s) if s else "")
                except (ValueError, OSError) as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
                return self._send(200, {"ok": True, "restored": got})
            if path == "/api/alarm_reset":
                if not self._btn("alarm_reset"):
                    return
                s = self._sess()
                e.alarm_reset(app.auth.display_name(s) if s else "")
                return self._send(200, {"ok": True})
            if path == "/api/flap/relearn":
                if not self._btn("flap"):
                    return
                s = self._sess()
                e.flap_relearn(app.auth.display_name(s) if s else "")
                return self._send(200, {"ok": True})
            if path == "/api/downtime/reason":
                d = self._json()
                try:
                    e.downtime.set_reason(int(d.get("id")), d.get("reason", ""))
                except ValueError as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
                return self._send(200, {"ok": True})
            if path.startswith("/api/fm/"):
                return self._fm_post(path[len("/api/fm/"):], role)
            if path == "/api/factory":
                return self._factory_post(role)
            if path == "/api/settings_backup":
                return self._settings_post(role)
            if path == "/api/report/make":
                if role != "admin":
                    return self._deny(role)
                if not e.feature("report"):
                    return self._send(403, {"ok": False, "error": "訂單報告功能未開啟"})
                if not self._need_level("data.report"):
                    return
                try:
                    p = e.make_report(self._json().get("name") or None)
                except OSError as ex:
                    return self._send(200, {"ok": False, "error": str(ex)})
                return self._send(200, {"ok": True, "name": os.path.basename(p)})
            if path == "/api/notify/test":
                if role != "admin":
                    return self._deny(role)
                if not self._need_level("feat.notify"):
                    return
                ok, msg = e.notifier.test(self._json().get("channel", "line"))
                return self._send(200, {"ok": ok, "error": "" if ok else msg, "msg": msg})
            if path == "/api/finish":
                e.manual_finish()
                return self._send(200, {"ok": True})
            if path == "/api/ui":
                d = self._json()
                if "speed_pcs" in d:
                    e.set_ui_option("speed_pcs", bool(d["speed_pcs"]))
                if "log_open" in d:
                    e.set_ui_option("log_open", bool(d["log_open"]))
                if "view_fit" in d and role == "admin":
                    e.set_ui_option("view_fit", bool(d["view_fit"]))
                if "view_zoom" in d and role == "admin":
                    z = float(d["view_zoom"])
                    e.set_ui_option("view_zoom", min(2.0, max(0.5, z)))
                return self._send(200, {"ok": True})
            if path == "/api/quit":
                if role != "admin":
                    return self._deny(role)
                if not self._btn("quit"):
                    return
                self._send(200, {"ok": True})
                if app.quit_cb:
                    threading.Timer(0.3, app.quit_cb).start()
                return
            if path == "/api/tags_import":
                tags, errors = core.parse_tags_csv(self._body(), e.cfg["plcs"])
                return self._send(200, {"tags": tags, "errors": errors})
            if path.startswith("/api/auth/"):
                return self._auth_post(path[len("/api/auth/"):])
            if path == "/api/config":
                if role != "admin":
                    return self._deny(role)
                d = self._json()
                cur = e.get_config()
                new = d.get("config") or {}
                if not isinstance(new, dict) or not new:      # 沒帶內容不能當成「全部改回預設」
                    return self._send(400, {"ok": False, "errors": ["沒有收到設定內容"]})
                ftp_new = dict(new.get("ftp") or cur["ftp"])
                ftp_new["password"] = cur["ftp"].get("password", "")  # 密碼只能用「變更密碼」修改
                new["ftp"] = ftp_new
                w = dict(new.get("web") or cur["web"])
                w.pop("password", None)
                w.pop("secret", None)
                new["web"] = w
                new["ui"] = cur.get("ui", {})
                if isinstance(new.get("notify"), dict):
                    for k in ("line_token", "tg_token"):
                        if new["notify"].get(k) == notify_mod.MASK:
                            new["notify"][k] = (cur.get("notify") or {}).get(k, "")
                # 權限檢查：只看有改的欄位
                bad = check_config_perm(app.auth, self._sess(), core.merge_config(json.loads(json.dumps(cur))), core.merge_config(json.loads(json.dumps(new))))
                if bad:
                    return self._send(403, {"ok": False, "errors": ["沒有權限修改：" + "、".join(bad)]})
                try:
                    old_port = cur["web"].get("port")
                    e.apply_config(new)
                    restart = int(new["web"].get("port", 8080)) != int(old_port) or \
                        bool(new["web"].get("enabled", True)) != bool(cur["web"].get("enabled", True))
                    return self._send(200, {"ok": True, "restart_needed": restart})
                except core.ConfigError as ce:
                    return self._send(400, {"ok": False, "errors": ce.errors})
            return self._send(404, {"error": "not found"})

        # ---- 資料管理（只在工業電腦上；按鈕保護「資料管理分頁」；刪除、改名要再輸入有權限的帳號密碼）
        def _fm_ok(self, role):
            if role != "admin":
                self._send(403, {"ok": False, "error": "資料管理只能在工業電腦上使用"})
                return False
            return self._btn("files_tab")

        def _fm_get(self, op, q, role):
            if not self._fm_ok(role):
                return
            fm = app.e.fm
            root = q.get("root", ["rec"])[0]
            rel = q.get("path", [""])[0]
            try:
                if op == "roots":
                    return self._send(200, {"roots": fm.roots(), "usb": files_mod.usb_drives()})
                if op == "tree":
                    return self._send(200, fm.tree(root))
                if op == "list":
                    return self._send(200, fm.listdir(root, rel))
                if op == "preview":
                    return self._send(200, fm.preview_csv(root, rel))
                if op == "raw":
                    p = fm.path_of(root, rel)
                    with open(p, "rb") as f:
                        data = f.read()
                    ext = os.path.splitext(p)[1].lower()
                    ct = mimetypes.types_map.get(ext, "application/octet-stream")
                    if ext == ".csv":
                        ct = "text/csv; charset=utf-8"
                    hdr = {"Cache-Control": "private, max-age=60"}
                    if q.get("dl", [""])[0]:
                        hdr["Content-Disposition"] = "attachment; filename=\"file\"; filename*=UTF-8''%s" % urllib.parse.quote(os.path.basename(p))
                    return self._send(200, data, ct, hdr)
            except files_mod.FileError as ex:
                return self._send(200 if op != "raw" else 404, {"ok": False, "error": str(ex)})
            except OSError as ex:
                return self._send(200 if op != "raw" else 404, {"ok": False, "error": "讀取失敗：%s" % ex})
            return self._send(404, {"error": "not found"})

        def _fm_post(self, op, role):
            if not self._fm_ok(role):
                return
            fm = app.e.fm
            d = self._json()
            root = d.get("root", "rec")
            rels = d.get("paths") or ([d["path"]] if d.get("path") else [])
            try:
                if op in ("delete", "rename"):
                    try:
                        who = app.auth.verify(d.get("user", ""), d.get("pw", ""), "data.manage", self.client_address[0])
                    except auth_mod.AuthError as ex:
                        return self._send(200, {"ok": False, "need_pw": True, "error": str(ex)})
                    if op == "delete":
                        r = fm.delete(root, rels)
                        app.e.event("資料管理：刪除（%s 確認）" % who, "操作")
                    else:
                        r = fm.rename(root, d.get("path", ""), d.get("name", ""))
                    return self._send(200, {"ok": True, "result": r})
                if op == "mkdir":
                    return self._send(200, {"ok": True, "result": fm.mkdir(root, d.get("path", ""), d.get("name", ""))})
                if op in ("copy", "move"):
                    r = fm.transfer(root, rels, d.get("dest_root", root), d.get("dest", ""), move=(op == "move"))
                    return self._send(200, {"ok": True, "result": r})
                if op == "zip":
                    return self._send(200, {"ok": True, "result": fm.make_zip(root, rels, d.get("name") or None)})
                if op == "export":
                    return self._send(200, {"ok": True, "result": fm.export(root, rels, d.get("dest", ""))})
            except files_mod.FileError as ex:
                return self._send(200, {"ok": False, "error": str(ex)})
            except OSError as ex:
                return self._send(200, {"ok": False, "error": "操作失敗：%s" % ex})
            return self._send(404, {"error": "not found"})

        # ---- 恢復出廠
        def _factory_post(self, role):
            if role != "admin":
                return self._deny(role)
            e = app.e
            d = self._json()
            op = d.get("op")
            s = self._sess()
            who = app.auth.display_name(s) if s else ""
            need = {"clear_rec": ("fac.clear", "清除"), "clear_aoi": ("fac.clear", "清除"),
                    "restore": ("fac.clear", "恢復"), "save": ("fac.save", None)}.get(op)
            if need is None:
                return self._send(400, {"ok": False, "error": "未知的操作"})
            if not self._need_level(need[0]):
                return
            if need[1] and str(d.get("confirm", "")).strip() != need[1]:
                return self._send(200, {"ok": False, "error": "請輸入「%s」兩個字確認" % need[1]})
            try:
                if op == "clear_rec":
                    return self._send(200, {"ok": True, "result": e.clear_records(who)})
                if op == "clear_aoi":
                    return self._send(200, {"ok": True, "result": e.clear_aoi(who)})
                if op == "save":
                    return self._send(200, {"ok": True, "result": e.factory_save(who)})
                if op == "restore":
                    src = e.factory_restore(who)
                    return self._send(200, {"ok": True, "result": src, "relogin": True},
                                      headers={"Set-Cookie": "daq_sess=; Path=/; Max-Age=0; SameSite=Strict"})
            except (OSError, core.ConfigError) as ex:
                msg = "；".join(ex.errors) if isinstance(ex, core.ConfigError) else str(ex)
                return self._send(200, {"ok": False, "error": msg})

        def _settings_post(self, role):
            if role != "admin":
                return self._deny(role)
            e = app.e
            d = self._json()
            op = d.get("op")
            s = self._sess()
            who = app.auth.display_name(s) if s else ""
            if op not in ("list", "export", "import", "delete"):
                return self._send(400, {"ok": False, "error": "未知的操作"})
            if not self._need_level("fac.backup", auth_mod.VIEW if op == "list" else auth_mod.EDIT):
                return
            try:
                if op == "list":
                    return self._send(200, dict(e.settings_list(), ok=True))
                if op == "export":
                    return self._send(200, {"ok": True, "name": e.settings_export(who, d.get("note", ""))})
                if op == "delete":
                    e.settings_delete(d.get("name"), who)
                    return self._send(200, {"ok": True})
                if str(d.get("confirm", "")).strip() != "匯入":
                    return self._send(200, {"ok": False, "error": "請輸入「匯入」兩個字確認"})
                r = e.settings_import(d.get("name"), who)
                return self._send(200, {"ok": True, "result": r, "relogin": True},
                                  headers={"Set-Cookie": "daq_sess=; Path=/; Max-Age=0; SameSite=Strict"})
            except (OSError, core.ConfigError) as ex:
                msg = "；".join(ex.errors) if isinstance(ex, core.ConfigError) else str(ex)
                return self._send(200, {"ok": False, "error": msg})

        def _auth_post(self, op):
            sess = self._sess()
            if self._role() != "admin":
                return self._send(403, {"ok": False, "error": "帳號和權限只能在工業電腦上設定"})
            if sess is None:
                return self._send(401, {"ok": False, "error": "請先登入"})
            d = self._json()
            A = app.auth
            try:
                if op == "save":
                    ch = A.save(sess, d)
                    return self._send(200, {"ok": True, "changes": ch})
                if op == "password":
                    if d.get("new") != d.get("confirm", d.get("new")):
                        raise auth_mod.AuthError("兩次輸入的新密碼不一樣")
                    A.change_own_password(sess, d.get("old", ""), d.get("new", ""))
                    return self._send(200, {"ok": True})
                if op == "temp_add":
                    A.temp_add(sess, d.get("user", ""), d.get("pw", ""), d.get("hours", 24))
                    return self._send(200, {"ok": True})
                if op == "temp_revoke":
                    A.temp_revoke(sess, d.get("user", ""))
                    return self._send(200, {"ok": True})
                if op == "temp_delete":
                    A.temp_delete(sess, d.get("user", ""))
                    return self._send(200, {"ok": True})
                if op == "unlock_add":
                    A.unlock_add(sess, d.get("code", ""), d.get("hours", 8))
                    return self._send(200, {"ok": True})
                if op == "unlock_revoke":
                    A.unlock_revoke(sess, d.get("code", ""))
                    return self._send(200, {"ok": True})
                if op == "unlock_delete":
                    A.unlock_revoke(sess, d.get("code", ""), delete=True)
                    return self._send(200, {"ok": True})
                if op == "unlock_use":
                    A.unlock_use(sess, d.get("code", ""))
                    return self._send(200, {"ok": True})
                if op == "unlock_end":
                    A.unlock_end(sess)
                    return self._send(200, {"ok": True})
            except auth_mod.AuthError as ex:
                return self._send(200, {"ok": False, "error": str(ex)})
            return self._send(404, {"error": "not found"})

    return Handler


# 主畫面可以直接改的設定（不用權限）：曲線要看哪個點位
FREE_PATHS = ("chart.device", "chart.name", "chart.type", "chart.decimals")
ITEM_NAMES = {x[0]: x[2] for x in auth_mod.perm_items_all()}


def check_config_perm(A, sess, cur, new):
    """回傳沒有權限修改的項目名稱清單"""
    bad = []
    for p in auth_mod.config_diff(cur, new):
        if p in FREE_PATHS or p.startswith("ui"):
            continue
        key = auth_mod.config_perm(p)
        if key is None:
            key = "conn"
        if A.level(sess, key) < auth_mod.EDIT:
            name = ITEM_NAMES.get(key, key)
            if name not in bad:
                bad.append(name)
    return bad


def state_for(e, q, role):
    since = int(q.get("since", ["0"])[0] or 0)
    sess = q.get("sess", [""])[0]
    have = int(q.get("have", ["0"])[0] or 0)
    s = e.snapshot(since)
    ch = s["chart"]
    pts = ch.pop("points")
    if sess != str(ch["session"]) or have > len(pts):
        ch["reset"] = True
        ch["points"] = pts
    else:
        ch["reset"] = False
        ch["points"] = pts[have:]
    ch["count"] = len(pts)
    s["chart"] = ch
    s["role"] = role
    s["now"] = time.strftime("%Y-%m-%d %H:%M:%S")
    s["unit"] = e.cfg["chart"].get("unit", "")
    s["y_min"] = e.cfg["chart"].get("y_min", 0)
    s["y_max"] = e.cfg["chart"].get("y_max", 400)
    s["web"] = {"allow_ops": bool(e.cfg["web"].get("allow_ops")), "port": e.cfg["web"].get("port")}
    p0 = (e.cfg.get("plcs") or [{}])[0]
    s["plc"] = {"poll_ms": s["plc"].get("poll_ms"), "ip": p0.get("ip", ""), "unit_id": p0.get("station", 0)}
    ivs = e.iv4.snapshot()
    if ivs["connected"] and ivs["info"].get("program") is not None and ivs["info"].get("program_name"):
        e.aoi.set_prog_name(ivs["info"]["program"], ivs["info"]["program_name"])
    s["aoi"] = {"snap": e.aoi.snapshot(), "cap": e.aoi.capacity(), "iv4": ivs,
                "iv4_ip": e.cfg["iv4"]["ip"], "iv4_port": e.cfg["iv4"]["port"],
                "ftp": {"state": e.ftp_state, "port": e.ftp_port, "user": e.cfg["ftp"].get("user", "")},
                "names": dict(e.aoi.prog_names), "notes": dict(e.aoi.tool_notes)}
    return s


def report_folder(e):
    folder = str(e.cfg.get("report", {}).get("folder") or "品質報告")
    return folder if os.path.isabs(folder) else os.path.join(e.base, folder)


BK_NAME = re.compile(r"^[^\\/:*?\"<>|]{1,120}\.json$")


def iv4_backup(e, d, who=""):
    """IV4 設定部分備份／比較／還原（無協議指令讀得到的部分）"""
    op = d.get("op")
    L = iv4_mod
    folder = os.path.join(e.base, "IV4備份")
    try:
        if op == "list":
            out = []
            if os.path.isdir(folder):
                for fn in sorted(os.listdir(folder), reverse=True):
                    if not fn.endswith(".json"):
                        continue
                    try:
                        with open(os.path.join(folder, fn), encoding="utf-8") as f:
                            b = json.load(f)
                        out.append({"file": fn, "time": b.get("time", ""), "by": b.get("by", ""), "model": b.get("model", ""),
                                    "version": b.get("version", ""), "programs": [[p["program"], p.get("name", "")] for p in b.get("programs", [])],
                                    "note": b.get("note", "")})
                    except (OSError, ValueError, KeyError, TypeError):
                        out.append({"file": fn, "bad": True})
            return {"ok": True, "result": out, "folder": folder}
        if op == "backup":
            scope = d.get("scope", "current")
            if scope == "all":
                if e.collecting:
                    return {"ok": False, "error": "全部程式備份會逐一切換 IV4 程式，請先停止採集"}
                progs = list(range(0, 32))
            else:
                progs = None
            data = e.iv4.call(lambda c: L.backup(c, progs), timeout=600)
            now = datetime.datetime.now()
            data.update({"time": now.strftime("%Y-%m-%d %H:%M:%S"), "by": who, "app_version": core.APP_VERSION,
                         "note": str(d.get("note", ""))[:60], "scope": scope})
            os.makedirs(folder, exist_ok=True)
            fn = "IV4備份_%s_%s.json" % (now.strftime("%Y%m%d_%H%M%S"), "全部程式" if scope == "all" else "P%03d" % (data["original_program"] or 0))
            with open(os.path.join(folder, fn), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            e.event("IV4 設定備份：%s（%d 個程式）" % (fn, len(data["programs"])))
            return {"ok": True, "result": {"file": fn, "programs": len(data["programs"]), "skipped": data["skipped"]}}
        if op in ("compare", "restore", "delete"):
            fn = str(d.get("file", ""))
            if not BK_NAME.match(fn) or fn != os.path.basename(fn):
                return {"ok": False, "error": "檔名不正確"}
            path = os.path.join(folder, fn)
            if op == "delete":
                os.remove(path)
                e.event("刪除 IV4 備份 %s" % fn)
                return {"ok": True}
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            progs = d.get("programs")
            multi = len(data.get("programs", [])) > 1 if progs is None else len(progs) > 1
            if (multi or op == "restore") and e.collecting:
                return {"ok": False, "error": "比較或還原會切換 IV4 程式，請先停止採集" if multi else "還原前請先停止採集"}
            rep = e.iv4.call(lambda c: L.restore(c, data, progs, write=(op == "restore")), timeout=600)
            if op == "restore":
                n = sum(r["written"] for r in rep)
                bad = sum(len(r["failed"]) + len(r["left"]) for r in rep)
                e.event("IV4 設定還原：%s，寫入 %d 項%s" % (fn, n, "，%d 項沒成功" % bad if bad else ""))
            return {"ok": True, "result": rep}
        return {"ok": False, "error": "未知的指令"}
    except (L.Iv4Error, OSError) as ex:
        return {"ok": False, "error": str(ex)}
    except (KeyError, TypeError, ValueError) as ex:
        return {"ok": False, "error": "參數錯誤：%s" % ex}


def iv4_cmd(e, d):
    """相機設定頁的 IV4 指令"""
    op = d.get("op")
    L = iv4_mod
    try:
        if op == "trigger":
            res = e.iv4.call(lambda c: c.cmd("T1"))
        elif op == "clear_warn":
            res = e.iv4.call(lambda c: c.cmd("WC"))
        elif op == "stats_reset":
            res = e.iv4.call(lambda c: c.cmd("STC"))
            e.iv4.force_slow = True
        elif op == "sync_time":
            res = e.iv4.call(L.sync_time)
            e.iv4.force_slow = True
        elif op == "scan":
            res = e.iv4.call(L.scan_tools, timeout=30)
        elif op == "read_tool":
            n = int(d["tool"])
            res = e.iv4.call(lambda c: {"tool": n, "lower": L.read_threshold(c, n, False), "upper": _try(lambda: L.read_threshold(c, n, True))})
        elif op == "write_tool":
            n = int(d["tool"])

            def fn(c):
                if d.get("lower") is not None:
                    L.write_threshold(c, n, False, int(d["lower"]))
                if d.get("upper") is not None:
                    L.write_threshold(c, n, True, int(d["upper"]))
                return {"tool": n, "lower": L.read_threshold(c, n, False), "upper": _try(lambda: L.read_threshold(c, n, True))}
            res = e.iv4.call(fn)
            e.event("IV4 工具 %02d 界定值寫入：下限 %s、上限 %s" % (n, d.get("lower"), d.get("upper")))
        elif op == "switch":
            no = int(d["no"])
            res = e.iv4.call(lambda c: L.switch_program(c, no))
            with e.iv4.lock:          # 馬上換成新的程式編號，接著改名、改工具名稱才不會記到上一個程式
                e.iv4.info.update(program=no, program_name=res)
            e.aoi.set_prog_name(no, res)
            e.event("IV4 切換程式 P%03d %s" % (no, res))
        elif op == "rename":
            res = e.iv4.call(lambda c: L.rename_program(c, d.get("name", "")))
            prog = e.iv4.snapshot()["info"].get("program")
            e.aoi.set_prog_name(prog, res)
            with e.iv4.lock:
                e.iv4.info["program_name"] = res
            e.event("IV4 程式 P%03d 改名為 %s" % (prog or 0, res))
        elif op == "ftp_read":
            cond = int(d.get("cond", 1))
            res = e.iv4.call(lambda c: L.read_ftp_name(c, cond))
        elif op == "ftp_write":
            cond, name = int(d.get("cond", 1)), str(d.get("name", ""))
            res = e.iv4.call(lambda c: L.write_ftp_name(c, cond, name))
            e.event("IV4 FTP 檔名（條件 %d）改為 %s" % (cond, name))
        elif op == "note":
            prog = e.iv4.snapshot()["info"].get("program")
            e.aoi.set_tool_note(prog, int(d["tool"]), d.get("note", ""))
            res = True
        else:
            return {"ok": False, "error": "未知的指令"}
        return {"ok": True, "result": res}
    except (L.Iv4Error, OSError) as ex:
        return {"ok": False, "error": str(ex)}
    except (KeyError, TypeError, ValueError) as ex:
        return {"ok": False, "error": "參數錯誤：%s" % ex}


def _try(fn):
    try:
        return fn()
    except iv4_mod.Iv4Error:
        return None


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # 瀏覽器關閉、網路中斷造成的連線重置不是錯誤，不需要印出
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def start_server(engine, ui_dir, log=None):
    """依網頁設定啟動伺服器，回傳 (httpd, port, webapp)"""
    app = WebApp(engine, ui_dir)
    w = engine.cfg["web"]
    host = "0.0.0.0" if w.get("enabled", True) else "127.0.0.1"
    port = int(w.get("port", 8080))
    httpd = None
    for p in [port] + list(range(port + 1, port + 20)):
        try:
            httpd = _Server((host, p), make_handler(app))
            port = p
            break
        except OSError:
            continue
    if httpd is None:
        raise OSError("找不到可用的網頁 Port（%d 起 20 個都被佔用）" % int(w.get("port", 8080)))
    httpd.daemon_threads = True
    app.port = port
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True).start()
    if log and port != int(w.get("port", 8080)):
        log.info("網頁 Port %s 被佔用，改用 %s", w.get("port"), port)
    return httpd, port, app


def lan_addresses():
    """取得本機區網 IP（顯示連線網址用）"""
    import socket
    ips = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        if not ip.startswith("127.") and ip not in ips:
            ips.insert(0, ip)
    except OSError:
        pass
    return ips
