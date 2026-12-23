# -*- coding: utf-8 -*-
"""打包成 EXE：在 Windows 上雙擊 build_exe.bat（或執行 python build.py）"""
import os
import sys
import re
import datetime
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SEP = os.pathsep  # Windows 為 ;


def run(cmd, dry):
    print(">", " ".join(cmd), flush=True)
    if not dry:
        subprocess.check_call(cmd, cwd=HERE)


def app_version():
    """版本號只寫在 core.py 的 APP_VERSION，這裡直接讀出來"""
    with open(os.path.join(HERE, "core.py"), "r", encoding="utf-8") as f:
        m = re.search(r'^APP_VERSION = "([^"]+)"', f.read(), re.M)
    if not m:
        raise SystemExit("core.py 裡找不到 APP_VERSION")
    return m.group(1)


def main():
    dry = "--dry-run" in sys.argv
    if sys.version_info < (3, 8) or sys.version_info >= (3, 14):
        print("目前 Python 版本 %d.%d。WebView2 視窗元件（pythonnet）需要 Python 3.8～3.13，建議安裝 Python 3.12。" % sys.version_info[:2])
        if not dry:
            raise SystemExit(1)
    py = sys.executable
    ver = app_version()
    name = "AOI生產優化系統_v%s" % ver
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    if not dry:
        with open(os.path.join(HERE, "build_info.py"), "w", encoding="utf-8") as f:
            f.write("# -*- coding: utf-8 -*-\n# build.py 自動產生，不用手動改\nBUILD_DATE = %r\n" % stamp)
    print("版本 v%s，建置時間 %s" % (ver, stamp))
    run([py, "-m", "pip", "install", "--upgrade", "pyinstaller", "pywebview", "pyserial"], dry)
    for f in ("core.py", "plcnet.py", "shifts.py", "machalarm.py", "sheetmap.py", "server.py", "auth.py", "orders.py", "aoi.py", "iv4.py", "ftpserver.py", "sim_iv4.py", "app.ico", "ui/index.html", "ui/app.js", "ui/app.css", "ui/logo.png", "ui/icon.png"):
        if not os.path.exists(os.path.join(HERE, f)):
            raise SystemExit("缺少檔案：%s" % f)
    run([py, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
         "--name", name, "--icon", "app.ico", "--hidden-import", "build_info", "--hidden-import", "serial",
         "--add-data", "ui%sui" % SEP, "--add-data", "app.ico%s." % SEP,
         "--collect-all", "webview", "main.py"], dry)
    if not dry:
        os.remove(os.path.join(HERE, "build_info.py"))  # 原始碼執行時不留舊的建置時間
    run([py, "-m", "PyInstaller", "--noconfirm", "--onefile", "--console",
         "--name", "FX5_Simulator", "--icon", "app.ico", "--hidden-import", "sim_iv4", "--hidden-import", "sim_mc", "sim_plc.py"], dry)
    print()
    print("完成：")
    print("  dist\\%s.exe   主程式" % name)
    print("  dist\\FX5_Simulator.exe  模擬 AOI（FX5U）＋糊箱機（R04EN）SLMP、印刷機 MODBUS（沒有實機時測試用，加 --aoi 會同時模擬 IV4 上傳照片）")


if __name__ == "__main__":
    main()
