# -*- coding: utf-8 -*-
"""AOI生產優化系統 主程式：WebView2 視窗（沒有 WebView2 時改用預設瀏覽器）"""
import os
import sys
import shutil
import logging
import threading
import traceback
import webbrowser
from logging.handlers import RotatingFileHandler

import core
import server


def setup_logging():
    log = logging.getLogger("daq")
    log.setLevel(logging.INFO)
    try:
        fh = RotatingFileHandler(os.path.join(core.app_dir(), "logger.log"), maxBytes=2 * 1024 * 1024,
                                 backupCount=3, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(fh)
    except OSError:
        pass
    return log


def message_box(text, title=core.APP_NAME, error=False):
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text, title, 0x10 if error else 0x40)
            return
        except Exception:  # noqa
            pass
    print(text)


class Api:
    """給畫面呼叫的本機功能（存檔對話框、開資料夾）"""

    def __init__(self, engine):
        self._engine = engine
        self._window = None

    def _dialog(self, kind, **kw):
        import webview
        fd = getattr(webview, "FileDialog", None)
        const = {"save": getattr(fd, "SAVE", None) if fd else None, "open": getattr(fd, "OPEN", None) if fd else None,
                 "folder": getattr(fd, "FOLDER", None) if fd else None}[kind]
        if const is None:
            const = {"save": getattr(webview, "SAVE_DIALOG", 30), "open": getattr(webview, "OPEN_DIALOG", 10),
                     "folder": getattr(webview, "FOLDER_DIALOG", 20)}[kind]
        r = self._window.create_file_dialog(const, **kw)
        if isinstance(r, (list, tuple)):
            r = r[0] if r else None
        return r or None

    def save_file(self, name):
        dest = self._dialog("save", save_filename=os.path.basename(name), file_types=("CSV 檔 (*.csv)",))
        if not dest:
            return None
        if not dest.lower().endswith(".csv"):
            dest += ".csv"
        self._engine.copy_file_to(name, dest)
        return dest

    def export_tags(self, tags_json):
        import json
        dest = self._dialog("save", save_filename="點位表.csv", file_types=("CSV 檔 (*.csv)",))
        if not dest:
            return None
        if not dest.lower().endswith(".csv"):
            dest += ".csv"
        with open(dest, "wb") as f:
            f.write(core.tags_to_csv(json.loads(tags_json), self._engine.cfg["plcs"]))
        return dest

    def save_text(self, name, text):
        dest = self._dialog("save", save_filename=os.path.basename(name), file_types=("CSV 檔 (*.csv)",))
        if not dest:
            return None
        if not dest.lower().endswith(".csv"):
            dest += ".csv"
        with open(dest, "w", encoding="utf-8-sig", newline="") as f:
            f.write(text)
        return dest

    def save_ng_csv(self, folder):
        data, name = self._engine.aoi.ng_csv_bytes(folder or None)
        dest = self._dialog("save", save_filename="NG分析_%s.csv" % name, file_types=("CSV 檔 (*.csv)",))
        if not dest:
            return None
        if not dest.lower().endswith(".csv"):
            dest += ".csv"
        with open(dest, "wb") as f:
            f.write(data)
        return dest

    def browse_folder(self):
        return self._dialog("folder")

    def open_folder(self):
        folder = self._engine.output_dir()
        os.makedirs(folder, exist_ok=True)
        if hasattr(os, "startfile"):
            os.startfile(folder)
        return folder


def main():
    log = setup_logging()
    engine = core.Engine(os.path.join(core.app_dir(), "config.json"), log)
    try:
        httpd, port, webapp = server.start_server(engine, core.resource_path("ui"), log)
    except OSError as ex:
        message_box("無法啟動：%s" % ex, error=True)
        engine.shutdown()
        return 1
    url = "http://127.0.0.1:%d/?t=%s" % (port, webapp.local_token)
    log.info("%s v%s 啟動，網頁 Port %d", core.APP_NAME, core.APP_VERSION, port)
    done = threading.Event()

    def shutdown():
        if done.is_set():
            return
        done.set()
        try:
            engine.shutdown()
        finally:
            threading.Thread(target=httpd.shutdown, daemon=True).start()

    try:
        import webview
    except Exception as ex:  # noqa
        webview = None
        log.error("載入 pywebview 失敗：%s", ex)

    if webview is not None:
        api = Api(engine)
        try:
            kw = dict(js_api=api, width=1440, height=900, min_size=(1200, 760), text_select=True)
            try:
                win = webview.create_window(core.APP_NAME, url, maximized=True, **kw)
            except TypeError:
                win = webview.create_window(core.APP_NAME, url, **kw)
            api._window = win

            def quit_window():
                shutdown()
                try:
                    win.destroy()
                except Exception:  # noqa
                    pass
            webapp.quit_cb = quit_window
            try:
                win.events.closed += shutdown
            except Exception:  # noqa
                pass
            start_kw = {"gui": "edgechromium"} if sys.platform == "win32" else {}
            icon = core.resource_path("app.ico")
            port = os.environ.get("AOI_TEST_PORT", "")
            if port.isdigit() and "REMOTE_DEBUGGING_PORT" in getattr(webview, "settings", {}):
                webview.settings["REMOTE_DEBUGGING_PORT"] = int(port)  # 只給自動測試用，平常不會開
            try:
                webview.start(icon=icon, **start_kw)
            except TypeError:
                webview.start(**start_kw)
            shutdown()
            return 0
        except Exception as ex:  # noqa
            log.error("WebView2 視窗無法開啟：%s\n%s", ex, traceback.format_exc())
            if done.is_set():
                return 0

    # 沒有 WebView2：改用預設瀏覽器，程式在背景執行，按畫面上的「結束程式」結束
    webapp.quit_cb = shutdown
    webbrowser.open(url)
    message_box("這台電腦沒有可用的 WebView2，已改用瀏覽器開啟畫面。\n\n"
                "程式會在背景執行；要結束請按畫面右上方的「結束程式」。\n"
                "若要使用獨立視窗，請安裝 Microsoft Edge WebView2 Runtime。")
    done.wait()
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception:  # noqa
        msg = traceback.format_exc()
        try:
            with open(os.path.join(core.app_dir(), "logger.log"), "a", encoding="utf-8") as f:
                f.write(msg)
        except OSError:
            pass
        message_box("程式發生錯誤，詳細內容已寫入 logger.log\n\n" + msg[-600:], error=True)
        code = 1
    os._exit(code or 0)
