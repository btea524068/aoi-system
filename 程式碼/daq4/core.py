# -*- coding: utf-8 -*-
"""
AOI生產優化系統 核心邏輯（不含畫面）
- v4.3：多台 PLC（三菱 SLMP／MC、MODBUS TCP／RTU），每台一條執行緒批次讀取（plcnet.py）
- 軟體採集：按開始後每個取樣週期記錄一筆 CSV，按停止存檔（不再用 PLC 的觸發／存檔信號）
- 指示燈、曲線圖採樣資料
只用 Python 標準函式庫。
"""
import os
import sys
import io
import re
import csv
import json
import time
import math
import queue
import socket
import struct
import threading
import datetime
import collections
import shutil

import aoi as aoi_mod
import orders as orders_mod
import iv4 as iv4_mod
import ftpserver
import auth as auth_mod
import files as files_mod
import reject as reject_mod
import downtime as downtime_mod
import notify as notify_mod
import report as report_mod
import plcnet
import machalarm
import shifts as shifts_mod
import flap as flap_mod
import reclog
import sheetmap
malarm_mod = machalarm

APP_NAME = "AOI生產優化系統"
APP_VERSION = "4.4.8"  # 版本號只改這裡（檔名、畫面、更新紀錄都跟著它）
try:
    from build_info import BUILD_DATE  # build.py 打包時寫入
except ImportError:
    BUILD_DATE = "原始碼執行"
SETTINGS_KIND = "AOI生產優化系統設定"


def exe_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def app_dir():
    r"""資料（設定、配方、帳號、紀錄）放哪裡：
    1. 環境變數 AOI_DATA 有指定就用它
    2. EXE 旁邊已經有 config.json（舊的裝法）→ 照舊用 EXE 資料夾
    3. EXE 放在「…\程式\」裡 → 用旁邊的「…\資料\」（C:\AOI生產優化系統\程式＋資料，換版只換 EXE）
    4. 其他 → EXE 資料夾"""
    env = os.environ.get("AOI_DATA")
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    d = exe_dir()
    if os.path.isfile(os.path.join(d, "config.json")):
        return d
    if os.path.basename(d.rstrip("\\/")) == "程式":
        data = os.path.join(os.path.dirname(d.rstrip("\\/")), "資料")
        try:
            os.makedirs(data, exist_ok=True)
            return data
        except OSError:
            pass
    return d


def resource_path(name):
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, name)


# ---------------------------------------------------------------- 預設值
DEFAULT_DEVICE_MAP = [
    {"dev": "X", "table": "input", "start": "0000", "count": 1024, "base": "oct"},
    {"dev": "Y", "table": "coil", "start": "0000", "count": 1024, "base": "oct"},
    {"dev": "M", "table": "coil", "start": "2000", "count": 7680, "base": "dec"},
    {"dev": "SM", "table": "coil", "start": "5000", "count": 2048, "base": "dec"},
    {"dev": "L", "table": "coil", "start": "5800", "count": 7680, "base": "dec"},
    {"dev": "B", "table": "coil", "start": "7800", "count": 256, "base": "hex"},
    {"dev": "F", "table": "coil", "start": "9800", "count": 128, "base": "dec"},
    {"dev": "SB", "table": "coil", "start": "A000", "count": 256, "base": "hex"},
    {"dev": "S", "table": "coil", "start": "B000", "count": 4096, "base": "dec"},
    {"dev": "TC", "table": "coil", "start": "D000", "count": 512, "base": "dec"},
    {"dev": "TS", "table": "coil", "start": "D800", "count": 512, "base": "dec"},
    {"dev": "CC", "table": "coil", "start": "F000", "count": 256, "base": "dec"},
    {"dev": "CS", "table": "coil", "start": "F800", "count": 256, "base": "dec"},
    {"dev": "D", "table": "holding", "start": "0000", "count": 8000, "base": "dec"},
    {"dev": "SD", "table": "holding", "start": "5000", "count": 10000, "base": "dec"},
    {"dev": "W", "table": "holding", "start": "7800", "count": 512, "base": "hex"},
    {"dev": "SW", "table": "holding", "start": "A000", "count": 512, "base": "hex"},
    {"dev": "TN", "table": "holding", "start": "D000", "count": 512, "base": "dec"},
    {"dev": "CN", "table": "holding", "start": "F000", "count": 256, "base": "dec"},
]

TYPES = {"bit": (True, 1), "int16": (False, 1), "uint16": (False, 1),
         "int32": (False, 2), "uint32": (False, 2), "float32": (False, 2)}
TYPE_LABELS = {"float32": "單精度浮點數", "int16": "16位元整數", "uint16": "16位元無號整數",
               "int32": "32位元整數", "uint32": "32位元無號整數", "bit": "位元 ON/OFF"}
TYPE_ORDER = ["float32", "int16", "uint16", "int32", "uint32", "bit"]
WORD_TYPES = ["float32", "int16", "uint16", "int32", "uint32"]
LABEL_TO_TYPE = {v: k for k, v in TYPE_LABELS.items()}
BIT_TABLES = ("coil", "input")
WORD_TABLES = ("holding",)

# 指示燈與按鈕
IO_ITEMS = [
    # key, 顯示名稱, 預設軟元件, 讀/寫（v4.3：觸發、採集兩個燈改由軟體自己亮；開始／停止、異常復歸不再寫 PLC）
    ("alarm_lamp", "異常指示燈（紅）", "M4", "read"),
]


# AOI（PLC 端）
# v4.4.2：照「功能」留，位址使用者自己填。檢測啟動（mAOIStartBtn）ON＝檢測中；
#   檢測停止（mAOIStopBtn）寫 ON 後，PLC 把這張拍完，自己把兩個都關掉（BeltSeat「整張拍完才停止」）
AOI_IO = [
    ("start_btn", "開始檢查按鈕（寫 ON）", "M1", "write"),
    ("stop_btn", "停止檢查按鈕（寫 ON）", "M2", "write"),
    ("lamp_alarm", "ALARM 燈（紅）", "M4", "read"),
]
# 升級時拿掉的功能：資料夾開始／結束信號（改跟檢測啟動）、紙張計數與歸零、漏觸發計數（改讀每張紙紀錄）、
#   啟動燈（跟檢測啟動同一件事）、BUSY 與 NG 燈（新 PLC 程式不看 BUSY、不算 NG，都由軟體判）
DROPPED_AOI = ("start_sig", "end_sig", "lamp_busy", "lamp_ng1", "lamp_ng2", "lamp_ng3", "lamp_run", "sheet_reset",
               "sheet_count", "sheet_type", "miss_dev")
STOP_DELAY_S = 5.0   # M1 OFF 後等幾秒才結束資料夾：最後一張的 IV4 判定、照片還在路上（sheetmap.WAIT_S＝3 秒）
SHEET_TYPES = ["uint16", "int16", "uint32", "int32"]


CFG_VER = 8  # 8 = v4.4.4（單機／連線兩種模式）；7 = v4.4.3（捆數預設自己數）；6 = v4.4.2（拿掉 PLC 沒有的軟元件、加線速度校正係數）；5 = v4.3（多台 PLC、軟體採集）；2 = v4.1 步驟 2（存檔信號改 SM1312、按鈕 SET 型）；3 = 步驟 2 修正（等存檔信號預設 5 秒）；4 = 步驟 3～6


def default_config():
    return {
        # 讀取週期（＝取樣週期）、逾時；每台 PLC 在 plcs 清單
        "plc": {"poll_ms": 1000, "timeout_ms": 1000},
        "plcs": plcnet.default_plcs(),
        "cfg_ver": CFG_VER,
        # 車速：線速度（曲線軟元件，m/min）→ Pcs/min = 線速度 × 1000 ÷ 印刷輪圓周（mm）
        "speed": {"set_device": "", "set_type": "int16", "set_decimals": 1,
                  "wheel": "FB922", "wheels": [{"name": "FB922", "circ": 953}]},
        "file": {"prefix": "記錄", "folder": "記錄資料"},
        "io": {k: d for k, _, d, _ in IO_ITEMS},
        "chart": {"device": "D0", "name": "線速度", "type": "float32", "decimals": 1,
                  "unit": "M/Min", "y_min": 0, "y_max": 400},
        "tags": [
            {"device": "D0", "name": "目前線速度", "type": "float32", "decimals": 1},
            {"device": "D10", "name": "目前皮帶位置", "type": "float32", "decimals": 1},
            {"device": "D300", "name": "糊合面長", "type": "float32", "decimals": 1},
        ],
        "web": {"enabled": True, "port": 8080, "allow_ops": False},
        "device_map": [dict(d) for d in DEFAULT_DEVICE_MAP],
        "ui": {"log_open": True, "view_fit": False, "view_zoom": 1.0, "speed_pcs": True},
        "ftp": {"enabled": True, "port": 21, "user": "iv4", "password": "iv4"},
        "iv4": {"ip": "192.168.3.20", "port": 8500, "auto_result": True},
        "aoi": dict({k: d for k, _, d, _ in AOI_IO}, folder="AOI影像", name="一號機",
                    save_mode="all", capacity_gb=500, over_action="delete",
                    judge="filename", delay_ms=0, ftp_ng_only=False,
                    position={"enabled": False, "shots": 3, "action": "alarm",
                              "masters": [{"master": 0, "order": 1, "name": "前角"},
                                          {"master": 1, "order": 2, "name": "糊面"},
                                          {"master": 2, "order": 3, "name": "後角"}]}),
        "run_mode": "solo",      # solo 單機（只連 AOI 這台、不算捆數）；link 連線（讀其他 PLC 來算）
        "reject": reject_mod.default_reject(),
        "reject_dev": reject_mod.default_reject_dev(),
        "road": reject_mod.default_road(),
        "downtime": downtime_mod.default_downtime(),
        "shift": shifts_mod.default_shift(),
        "oee": shifts_mod.default_oee(),
        "alarm": malarm_mod.default_alarm(),
        "timing": default_timing(),
        "lsgain": default_lsgain(),
        "tools": default_tools(),
        "backup": {"on": True, "time": "23:30", "folder": "", "keep_days": 30, "what": "settings"},
        "report": report_mod.default_report(),
        "spc": report_mod.default_spc(),
        "notify": notify_mod.default_notify(),
    }


OLD_TIMING_DEV = {"cam_dist": "D3000", "pitch": "D3002", "comp_ms": "D3004", "min_on": "D3006", "long_on": "D3008",
                  "learned": "D3010", "trig_w": "D3014", "flap_len": "D3016"}


def migrate_timing(tm):
    """v4.4.0：拍照時機改用 PLC 原本的浮點數標籤（D400 起）；還是舊預設值的才換，自己改過的不動"""
    items = tm.get("items") or {}
    items.pop("paper_len", None)      # 後角＝糊面最尾端，不用紙長
    new = default_timing()["items"]
    for k, old in OLD_TIMING_DEV.items():
        it = items.get(k)
        if isinstance(it, dict) and str(it.get("dev", "")).upper() == "AOI:" + old and it.get("type") == "int16":
            it.update(dev=new[k]["dev"], type=new[k]["type"], dec=new[k]["dec"])
    for k, v in new.items():
        items.setdefault(k, v)
    tm["items"] = items
    if str(tm.get("log_dev", "") or "").upper() == "AOI:D1000":   # D1000 是 PLC 的 EabAOICheck
        tm["log_dev"] = "aoi:D1100"


RUN_MODES = {"solo": "單機", "link": "連線"}


def own_plc(cfg):
    """AOI 自己那台 PLC 的 id（「開始檢查」那一點在哪台，就是哪台）"""
    pid = plcnet.split_dev(str((cfg.get("aoi") or {}).get("start_btn") or ""))[0]
    ps = [p for p in cfg.get("plcs") or [] if isinstance(p, dict)]
    return pid or (ps[0].get("id") if ps else "")


def active_plcs(cfg):
    """單機模式：只有 AOI 自己那台算「使用」；其他台的設定原封不動，切回連線就恢復"""
    if cfg.get("run_mode") != "solo":
        return cfg.get("plcs") or []
    own = own_plc(cfg)
    return [p if p.get("id") == own else dict(p, enabled=False) for p in cfg.get("plcs") or []]


def merge_config(loaded, notes=None):
    base = default_config()
    for k, v in (loaded or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k].update(v)
        elif k in base:
            base[k] = v
    if loaded and isinstance(loaded.get("plcs"), list) and loaded["plcs"]:
        base["plcs"] = [plcnet.plc_defaults(p) for p in loaded["plcs"] if isinstance(p, dict)]
    migrate_timing(base["timing"])
    for k in ("signals", "timer", "collect"):  # v4.3 拿掉的 PLC 觸發方式
        base.pop(k, None)
    for k in ("ip", "port", "unit_id", "word_order"):
        base["plc"].pop(k, None)
    try:  # 取樣週期超出範圍時自動拉回（不要因為一個數字讓整份設定失效）
        base["plc"]["poll_ms"] = min(10000, max(200, int(base["plc"].get("poll_ms", 1000))))
    except (TypeError, ValueError):
        base["plc"]["poll_ms"] = 1000
    for k in list(base["io"]):
        if k not in dict((x[0], 1) for x in IO_ITEMS):
            base["io"].pop(k, None)
    base["web"].pop("password", None)  # v4.1 改用帳號登入
    base["web"].pop("secret", None)
    for t in base.get("tags", []):
        if isinstance(t, dict):
            t.pop("scale", None)
    base["chart"].pop("scale", None)
    if loaded and "auto" not in (loaded.get("timing") or {}):      # v4.4.3 以前沒有自動計算
        base["timing"]["recipe"] = False
        if isinstance(base["timing"]["items"].get("flap_len"), dict):
            base["timing"]["items"]["flap_len"]["value"] = None
    base["reject_dev"].pop("source", None)
    more = []
    if loaded and "run_mode" not in loaded:      # v4.4.3 以前：有在用別台 PLC 的就是連線模式，原本讀的都照讀
        own = own_plc(base)
        base["run_mode"] = "link" if any(p.get("enabled") and p.get("id") != own for p in base["plcs"]) else "solo"
        more.append("運轉模式設成「%s」，可以到「設定 › 連線」改" % RUN_MODES[base["run_mode"]])
    if loaded and loaded.get("cfg_ver") in (5, 6):      # v4.3～v4.4.2 的設定（開啟、匯入、還原備份都走這裡）
        more += migrate_v442(base)
    if loaded and loaded.get("cfg_ver") in (5, 6, 7):
        base["cfg_ver"] = CFG_VER
    if notes is not None:
        notes += more
    auto_timing(base["timing"])
    return base


# 拍照時機（寫入 PLC）：每個參數都可以選 PLC・軟元件、格式；learned 是讀取
TIMING_ITEMS = [
    ("cam_dist", "光電到相機距離", "D400", "write", 300.0, 0, 5000),
    ("pitch", "拍攝間距", "D402", "write", 75.0, 1, 1000),
    ("comp_ms", "車速補償時間", "D408", "write", 2.6, 0, 100),
    ("min_on", "光電最短 ON 長度", "D410", "write", 5.0, 0, 200),
    ("long_on", "糊面長度容許誤差（±）", "D412", "write", 20.0, 0, 500),
    ("learned", "學到的紙距", "D418", "read", None, None, None),
    ("trig_w", "觸發寬度", "D414", "write", 2.0, 0.5, 20),
    ("flap_len", "糊面長度基準（光電自己學，軟體自動寫）", "D416", "write", None, 0, 3000),
    ("flap_now", "這張量到的糊面長度", "D300", "read", None, None, None),
]


# IV4-G500CA 視野（產品規格 PDF 1，參考值）：高 50 mm → 22×16、高 3000 mm → 1184×888，中間按直線算
FOV_H = (50.0, 3000.0)
FOV_W = {"long": (22.0, 1184.0), "short": (16.0, 888.0)}
TRIG_MIN_MS = 0.3    # 觸發 ON 時間：IV4 最短 0.1 ms（使用者手冊 PDF 458），抓 3 倍
MAX_PPM = 400.0      # 用最高車速算觸發寬度


def fov_of(height, side="long"):
    a, b = FOV_W.get(side, FOV_W["long"])
    return a + (float(height) - FOV_H[0]) * (b - a) / (FOV_H[1] - FOV_H[0])


def auto_pitch(fov, overlap, flap=None):
    """拍攝間距。PLC 從前角每隔一個間距拍，最後一張糊面到後角會隔 0.5～1.5 個間距。
    知道糊面長度：平均分成 k 段（間距＝長度÷k），每一段都不超過 視野−重疊 → 不會有沒拍到的地方，張數也最少。
    還不知道：用 視野÷1.5，最壞情況也蓋得住。"""
    if flap:
        k = max(1, math.ceil(flap / max(1.0, fov - overlap)))
        return max(10.0, round(flap / k, 1))
    return max(10.0, math.floor(fov / 1.5 * 10) / 10.0)


def auto_timing(tm, circ=953.0):
    """自動計算打開時：視野、拍攝間距、觸發寬度、光電最短 ON 都由軟體算（間距之後再照學到的糊面長度調）"""
    if not tm.get("auto", True):
        return
    try:
        h = float(tm.get("cam_h", 230))
        ov = float(tm.get("overlap", 10))
        if not FOV_H[0] <= h <= FOV_H[1]:
            return      # 高度填錯，由檢查設定時擋下來
    except (TypeError, ValueError):
        return
    tm["fov"] = round(fov_of(h, tm.get("cam_side", "long")), 1)
    vals = {"pitch": auto_pitch(tm["fov"], ov), "min_on": 5.0,
            "trig_w": max(2.0, math.ceil(MAX_PPM * circ / 60000.0 * TRIG_MIN_MS * 2) / 2.0)}
    for k, v in vals.items():
        if isinstance((tm.get("items") or {}).get(k), dict):
            tm["items"][k]["value"] = v


def default_timing():
    return {"recipe": False, "auto": True, "cam_h": 230.0, "cam_side": "long", "proc_ms": 14.0, "fov": 93.0, "overlap": 10.0,
            "items": {k: {"dev": "aoi:" + d, "type": "float32", "dec": 1, "value": v}
                      for k, _, d, _, v, _, _ in TIMING_ITEMS}, "last_write": "",
            "log_dev": "aoi:D1100"}  # PLC 每張紙紀錄區塊起點


def default_lsgain():
    """線速度校正係數（EabLsGain）：PLC 算 線速度 = SD4538 ÷ 10 × 係數。軟元件、上下限都可以改"""
    return {"dev": "aoi:D420", "type": "float32", "dec": 3, "value": 1.0, "min": 0.5, "max": 2.0, "last_write": ""}


def lsgain_value(g, v):
    """檢查係數在上下限裡面，回傳 float；不行就丟 ValueError"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError("校正係數要填數字")
    lo, hi = float(g.get("min", 0.5)), float(g.get("max", 2.0))
    if not lo <= v <= hi:      # nan 也會被擋
        raise ValueError("校正係數 %g 超出上下限 %g～%g" % (v, lo, hi))
    return v


def migrate_v442(cfg):
    """v4.4.2：拿掉沒有用到的功能；使用者填過的位址一律不動，只有空白的「每張紙紀錄」補預設值"""
    notes = []
    gone = [k for k in DROPPED_AOI if str(cfg["aoi"].pop(k, "") or "").strip()]
    if gone:
        notes.append("拿掉沒用到的功能：資料夾開始／結束信號、紙張計數與歸零、漏觸發計數、BUSY／NG／啟動燈（其他位址都沒有動）")
    if not plcnet.split_dev(str(cfg["timing"].get("log_dev") or ""))[1]:
        cfg["timing"]["log_dev"] = "aoi:D1100"
        cfg["iv4"]["auto_result"] = True
        notes.append("每張紙紀錄原本空白，先填 AOI・D1100，判定結果改成 IV4 自動傳送")
    return notes


TOOL_NAMES = [("01", "M_Area 糊面"), ("02", "F_Edge 前邊緣"), ("03", "F_Area 前面積"), ("04", "B_Edge 後邊緣"),
              ("05", "B_Area 後面積")]


def default_tools():
    """位置 → 看哪幾個工具：升級時不自動轉換，預設關閉、全部不勾（阿量 2026-12-19）"""
    return {"enabled": False, "unchecked": "alarm",
            "rows": [{"name": "前角", "order": "first", "tools": []},
                     {"name": "糊面", "order": "middle", "tools": []},
                     {"name": "後角", "order": "last", "tools": []}]}


def migrate_v43(raw, cfg):
    """v4.2 → v4.3：單台 MODBUS PLC 改成 PLC 清單；拿掉 PLC 觸發方式（觸發、存檔信號、觸發時間、開始／停止按鈕）"""
    notes = []
    old = raw.get("plc") or {}
    if not raw.get("plcs"):
        plcs = plcnet.default_plcs()
        if old.get("ip"):
            plcs[0]["ip"] = str(old["ip"])
        cfg["plcs"] = plcs
        notes.append("PLC 改成清單：AOI（FX5U，SLMP，%s 埠 5000）、糊箱機（R04EN）、印刷機（不使用）；"
                     "原本的 MODBUS 連線改用 SLMP，請在 GX Works3 加 SLMP 連線設備" % plcs[0]["ip"])
    try:
        pm = int(old.get("poll_ms", 1000))
    except (TypeError, ValueError):
        pm = 1000
    cfg["plc"]["poll_ms"] = 1000 if pm < 200 else min(pm, 10000)
    cfg["plc"]["timeout_ms"] = int(old.get("timeout_ms", 1000) or 1000)
    rdo = raw.get("reject_dev") or {}
    if rdo and not rdo.get("in_dev"):
        nd = reject_mod.default_reject_dev()
        for k in ("out_reject", "out_alarm", "out_stop", "pulse_s"):
            if rdo.get(k) not in (None, ""):
                nd[k] = rdo[k]
        cfg["reject_dev"] = nd
        notes.append("捆數改成讀糊箱機（每捆張數 D400、目前張數 D402、總捆數 D404、強制排出 M410）")
    if raw.get("signals") or raw.get("timer"):
        notes.append("PLC 觸發方式（觸發信號、存檔信號、觸發時間、開始／停止按鈕）拿掉，改成軟體採集，取樣週期 %d ms" % cfg["plc"]["poll_ms"])
    return notes


class ConfigError(Exception):
    def __init__(self, errors):
        super().__init__("；".join(errors))
        self.errors = errors


# ---------------------------------------------------------------- 軟元件解析
class DeviceMap:
    def __init__(self, rows):
        self.rows = {}
        errors = []
        for i, r in enumerate(rows):
            try:
                dev = str(r["dev"]).strip().upper()
                if not re.match(r"^[A-Z]{1,3}$", dev):
                    raise ValueError("軟元件代號需為英文字母")
                table = r["table"]
                if table not in ("coil", "input", "holding"):
                    raise ValueError("MODBUS 種類錯誤")
                start = int(str(r["start"]).strip(), 16)
                count = int(r["count"])
                base = r.get("base", "dec")
                if base not in ("dec", "oct", "hex"):
                    raise ValueError("編號進位錯誤")
                if not (0 <= start <= 0xFFFF) or count <= 0 or start + count > 0x10000:
                    raise ValueError("位址範圍超出 0000~FFFF")
                if dev in self.rows:
                    raise ValueError("軟元件代號重複")
                self.rows[dev] = {"dev": dev, "table": table, "start": start, "count": count, "base": base}
            except (KeyError, ValueError, TypeError) as e:
                errors.append("軟元件分配第 %d 列：%s" % (i + 1, e))
        if errors:
            raise ConfigError(errors)
        self.names = sorted(self.rows.keys(), key=len, reverse=True)

    def parse(self, text):
        """回傳 (dev, number, table, modbus_address)"""
        t = str(text).strip().upper().replace(" ", "")
        if not t:
            raise ValueError("軟元件空白")
        for name in self.names:
            if t.startswith(name):
                num_txt = t[len(name):]
                if not num_txt:
                    continue
                r = self.rows[name]
                b = {"dec": 10, "oct": 8, "hex": 16}[r["base"]]
                try:
                    num = int(num_txt, b)
                except ValueError:
                    continue
                if num >= r["count"]:
                    raise ValueError("%s 超出分配範圍（最多 %d 點）" % (t, r["count"]))
                return name, num, r["table"], r["start"] + num
        m = re.match(r"^([A-Z]+)", t)
        if m and m.group(1) not in self.rows:
            raise ValueError("%s：軟元件 %s 沒有 MODBUS 分配（請在 GX Works3 設定並在『進階：MODBUS 軟元件分配』加入）" % (t, m.group(1)))
        raise ValueError("無法解析軟元件 %s" % t)

    def range_end(self, dev):
        r = self.rows[dev]
        return r["start"] + r["count"]

    def format_number(self, dev, num):
        b = self.rows[dev]["base"]
        if b == "oct":
            return dev + "%o" % num
        if b == "hex":
            return dev + "%X" % num
        return dev + "%d" % num


def sanitize_prefix(s):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", str(s)).strip().strip(".")
    return s or "記錄"


def _point(book, text, typ, label, decimals=0, scale=1.0, name="", write=False):
    """編譯單一軟元件格子（PLC 代號:軟元件），錯誤丟 ValueError"""
    try:
        p = book.point(text, typ, label, decimals, name, write=write)
    except plcnet.DevError as e:
        raise ValueError(str(e))
    p["scale"] = float(scale)
    return p


class CompiledConfig:
    def __init__(self, cfg):
        errors = []
        self.cfg = cfg
        try:
            self.devmap = DeviceMap(cfg.get("device_map") or [])
        except ConfigError as e:
            errors += e.errors
            self.devmap = None
        self.book = plcnet.PlcBook(active_plcs(cfg), self.devmap)
        if cfg.get("run_mode") not in RUN_MODES:
            errors.append("運轉模式要選單機或連線")
        self.solo = cfg.get("run_mode") == "solo"
        errors += self.book.check()
        dm = self.book
        plc = cfg.get("plc", {})
        for key, lo, hi, label in (("poll_ms", 200, 10000, "取樣週期（ms）"), ("timeout_ms", 100, 30000, "逾時")):
            try:
                v = int(plc.get(key))
                if not lo <= v <= hi:
                    raise ValueError
            except (TypeError, ValueError):
                errors.append("%s 需為 %d~%d 的整數" % (label, lo, hi))
        self.signals = {}
        self.timer = {}
        # 車速
        sp = cfg.get("speed", {})
        self.speed_set = None
        self.wheels = {}
        try:
            sdev = str(sp.get("set_device", "") or "").strip()
            if sdev:
                stype = sp.get("set_type", "int16")
                if stype not in WORD_TYPES:
                    raise ValueError("格式需為字元件格式")
                sdec = int(sp.get("set_decimals", 1))
                if not 0 <= sdec <= 6:
                    raise ValueError("小數位數需為 0～6")
                self.speed_set = _point(dm, sdev, stype, "設定車速軟元件", sdec, 1.0, "設定車速")
        except (ValueError, TypeError) as e:
            errors.append("設定車速軟元件：%s" % e)
        wl = sp.get("wheels") or []
        if not wl:
            errors.append("印刷輪清單至少要有一筆")
        for i, w in enumerate(wl):
            try:
                n = str(w.get("name", "")).strip()
                if not n:
                    raise ValueError("名稱不可空白")
                if len(n) > 30:
                    raise ValueError("名稱最多 30 個字")
                if n in self.wheels:
                    raise ValueError("名稱「%s」重複" % n)
                c = float(w.get("circ"))
                if not 100 <= c <= 5000:
                    raise ValueError("圓周需為 100～5000 mm")
                self.wheels[n] = c
            except (ValueError, TypeError, AttributeError) as e:
                errors.append("印刷輪第 %d 筆：%s" % (i + 1, e))
        if self.wheels and str(sp.get("wheel", "")) not in self.wheels:
            errors.append("使用的印刷輪不在清單裡")

        # 指示燈 / 按鈕
        self.io = {}
        for key, label, _, _ in IO_ITEMS:
            try:
                self.io[key] = _point(dm, cfg.get("io", {}).get(key, ""), "bit", label)
            except ValueError as e:
                errors.append("%s：%s" % (label, e))

        # 曲線圖
        ch = cfg.get("chart", {})
        self.chart = None
        try:
            cdec = int(ch.get("decimals", 1))
            if not 0 <= cdec <= 6:
                raise ValueError("曲線圖小數位數需為 0~6")
            ctype = ch.get("type", "float32")
            if ctype not in WORD_TYPES:
                raise ValueError("曲線圖軟元件格式需為字元件格式")
            self.chart = _point(dm, ch.get("device", ""), ctype, "曲線圖軟元件", cdec, 1.0, ch.get("name", ""))
            float(ch.get("y_min", 0)), float(ch.get("y_max", 400))
            if float(ch.get("y_max", 400)) <= float(ch.get("y_min", 0)):
                raise ValueError("曲線圖縱軸上限需大於下限")
        except (ValueError, TypeError) as e:
            errors.append("曲線圖：%s" % e)

        # AOI
        a = cfg.get("aoi", {})
        self.aoi = {}
        for key, label, _, rw in AOI_IO:
            try:
                self.aoi[key] = _point(dm, a.get(key, ""), "bit", label, write=(rw == "write"))
            except ValueError as e:
                errors.append("AOI %s：%s" % (label.split("（")[0], e))
        self.sheet = None
        if str(a.get("sheet_count", "") or "").strip():      # 舊方法（沒有每張紙紀錄的 PLC），畫面上不開放
            try:
                st = a.get("sheet_type", "uint16")
                if st not in SHEET_TYPES:
                    raise ValueError("格式錯誤")
                self.sheet = _point(dm, a.get("sheet_count", ""), st, "紙張計數")
            except ValueError as e:
                errors.append("AOI 紙張計數：%s" % e)
        if len(self.aoi) == len(AOI_IO) and (self.aoi["start_btn"]["plc"], self.aoi["start_btn"]["device"]) == (self.aoi["stop_btn"]["plc"], self.aoi["stop_btn"]["device"]):
            errors.append("AOI 開始檢查與停止檢查不可用同一個軟元件")
        if not str(a.get("folder", "")).strip():
            errors.append("AOI 照片儲存資料夾不可空白")
        if a.get("save_mode") not in ("all", "ng"):
            errors.append("AOI 儲存條件錯誤")
        if a.get("over_action") not in ("delete", "stop"):
            errors.append("AOI 超過上限時的動作錯誤")
        try:
            cap = float(a.get("capacity_gb"))
            if not 1 <= cap <= 100000:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("AOI 總容量上限需為 1～100000 GB")
        try:
            dl = int(a.get("delay_ms", 0))
            if not 0 <= dl <= 10000:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("照片傳送延遲補償需為 0～10000 毫秒")
        f2 = cfg.get("ftp", {})
        try:
            fp = int(f2.get("port", 21))
            if not 1 <= fp <= 65535:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("FTP Port 需為 1～65535")
        if not str(f2.get("user", "")).strip() or len(str(f2.get("user", ""))) > 48:
            errors.append("FTP 帳號需為 1～48 個字（IV4 最多 48 字）")
        if len(str(f2.get("password", ""))) > 16:
            errors.append("FTP 密碼最多 16 個字（IV4 最多 16 字）")
        iv = cfg.get("iv4", {})
        try:
            ip = str(iv.get("ip", "")).strip()
            socket.inet_aton(ip)
            if ip.count(".") != 3:
                raise ValueError
        except (OSError, ValueError):
            errors.append("IV4 IP 格式錯誤")
        try:
            ipp = int(iv.get("port", 8500))
            if not 1 <= ipp <= 65535:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("IV4 Port 需為 1～65535")

        w = cfg.get("web", {})
        try:
            wp = int(w.get("port", 8080))
            if not 1 <= wp <= 65535:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("網頁 Port 需為 1~65535")

        f = cfg.get("file", {})
        if not str(f.get("folder", "")).strip():
            errors.append("儲存資料夾不可空白")

        self.tags = []
        seen = set()
        for i, t in enumerate(cfg.get("tags", [])):
            try:
                dec = int(t.get("decimals", 2) if t.get("decimals", 2) not in ("", None) else 2)
                if not 0 <= dec <= 6:
                    raise ValueError("小數位數需為 0~6")
                p = _point(dm, t.get("device", ""), t.get("type", "float32"), "格式", dec, 1.0,
                           str(t.get("name", "")).strip())
                key = (p["plc"], p["device"], p["type"])      # 不同台 PLC 可以用同一個號碼
                if key in seen:
                    raise ValueError("%s 重複設定" % p["device"])
                seen.add(key)
                self.tags.append(p)
            except (ValueError, TypeError) as e:
                errors.append("點位第 %d 列：%s" % (i + 1, e))
        self._compile_extras(cfg, dm, errors)
        self.skipped = []
        if self.solo and not errors:
            self._only_own(own_plc(cfg))
        if errors:
            raise ConfigError(errors)
        self.word_order = "low_first"
        self.plan = self.book.plan(self.all_points())

    def _only_own(self, own):
        """單機模式：別台 PLC 的點不讀、不寫，也不存；記下來給設定畫面看"""
        away = lambda p: bool(p) and p.get("plc") != own
        note = lambda what, p: self.skipped.append("%s（%s・%s）" % (what, p.get("plc_name", p.get("plc")), p.get("device", "")))
        for x in [x for x in self.tags if away(x)]:
            note(x["name"], x)
        self.tags = [x for x in self.tags if not away(x)]
        self.reject_in = {}
        for k in [k for k, p in self.reject_out.items() if away(p)]:
            note("剔除／警報輸出", self.reject_out.pop(k))
        if away(self.speed_set):
            note("設定車速", self.speed_set)
            self.speed_set = None
        if away(self.paper_pt):
            self.paper_pt = None
        for what, p in ([("線速度", self.chart)] + [(k, p) for k, p in self.aoi.items()] + [(k, p) for k, p in self.timing.items()]
                        + [("每張紙紀錄", self.shotlog), ("線速度校正", self.lsgain)]):
            if away(p):
                note("⚠ " + what, p)      # 單機一定要用到的，要改成 AOI 這台

    def _compile_extras(self, cfg, dm, errors):
        """步驟 3～6：位置辨識、剔除與警報、停機、報告、通知的檢查"""
        a = cfg.get("aoi", {})
        pos = a.get("position") or {}
        try:
            shots = int(pos.get("shots", 3))
            if not 1 <= shots <= 16:
                raise ValueError("每張紙拍攝張數需為 1～16")
            if pos.get("action", "alarm") not in ("alarm", "mark"):
                raise ValueError("順序不對時的動作設定錯誤")
            seen, orders = set(), set()
            for m in pos.get("masters") or []:
                mn, od = int(m.get("master")), int(m.get("order"))
                if not 0 <= mn <= 99:
                    raise ValueError("基準編號需為 0～99")
                if mn in seen:
                    raise ValueError("基準編號 %02d 重複" % mn)
                if not 1 <= od <= shots:
                    raise ValueError("拍攝順序需為 1～%d" % shots)
                if od in orders:
                    raise ValueError("拍攝順序 %d 重複" % od)
                if not str(m.get("name", "")).strip():
                    raise ValueError("位置名稱不可空白")
                seen.add(mn)
                orders.add(od)
        except (ValueError, TypeError) as e:
            errors.append("位置辨識：%s" % e)
        r = cfg.get("reject", {})
        for key, lo, hi, label in (("bundle_size", 1, 100000, "一捆張數"), ("consec_ng", 0, 10000, "連續 NG 張數"),
                                   ("rate_n", 10, 100000, "NG 率計算張數")):
            try:
                v = int(r.get(key))
                if not lo <= v <= hi:
                    raise ValueError
            except (TypeError, ValueError):
                errors.append("剔除與警報：%s需為 %d～%d" % (label, lo, hi))
        try:
            v = float(r.get("rate_pct"))
            if not 0 < v <= 100:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("剔除與警報：NG 率上限需為 0～100 %")
        rd = dict(reject_mod.default_reject_dev(), **(cfg.get("reject_dev") or {}))
        self.reject_in = {}
        self.reject_out = {}
        dtype = rd.get("dev_type", "uint16")
        if dtype not in SHEET_TYPES:
            errors.append("捆計數格式錯誤")
            dtype = "uint16"
        for key, label, typ in (("size_dev", "每捆張數", dtype), ("in_dev", "目前捆內張數", dtype),
                                ("total_dev", "總捆數", dtype), ("eject_dev", "強制排出信號", "bit")):
            dev = str(rd.get(key, "") or "").strip()
            if not plcnet.split_dev(dev)[1]:
                continue          # 空白＝這項不讀（例：只連印刷機，沒有糊箱機）
            try:
                self.reject_in[key] = _point(dm, dev, typ, label)
            except ValueError as e:
                errors.append("%s：%s" % (label, e))
        for key, label in (("out_reject", "剔除這一捆"), ("out_alarm", "警報輸出"), ("out_stop", "停機要求")):
            dev = str(rd.get(key, "") or "").strip()
            if not dev:
                continue
            try:
                self.reject_out[key] = _point(dm, dev, "bit", label, write=True)
            except ValueError as e:
                errors.append("%s：%s" % (label, e))
        try:
            ps = float(rd.get("pulse_s", 1.0))
            if not 0.1 <= ps <= 10:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("剔除信號 ON 秒數需為 0.1～10")
        dt = cfg.get("downtime", {})
        try:
            v = float(dt.get("threshold_s", 60))
            if not 5 <= v <= 3600:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("停機判斷秒數需為 5～3600")
        rs = dt.get("reasons") or []
        if not rs or any(not str(x).strip() or len(str(x)) > 20 for x in rs):
            errors.append("停機原因清單至少一個，每個 1～20 個字")
        if not str(cfg.get("report", {}).get("folder", "")).strip():
            errors.append("訂單報告資料夾不可空白")
        # v4.3 班別、OEE、機台異常、拍照時機、路上幾張紙、位置 → 工具
        errors += shifts_mod.check_cfg(cfg.get("shift") or {}, cfg.get("oee") or {})
        reasons = list((cfg.get("downtime") or {}).get("reasons") or [])
        for r in (cfg.get("oee") or {}).get("planned") or []:
            if r not in reasons:
                errors.append("OEE 計畫停機「%s」不在停機原因清單" % r)
        e2, self.alarm_src, self.alarm_reset = malarm_mod.check_cfg(cfg.get("alarm") or {}, dm, reasons)
        errors += e2
        self.timing = {}
        tm = cfg.get("timing") or {}
        try:
            if not FOV_H[0] <= float(tm.get("cam_h", 230)) <= FOV_H[1]:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("拍照時機 鏡頭到紙板高度：要 50～3000 mm（IV4-G500CA 安裝距離）")
        try:
            if not 0 <= float(tm.get("overlap", 10)) < float(tm.get("fov", 93)):
                raise ValueError
        except (TypeError, ValueError):
            errors.append("拍照時機 重疊：要 0 以上，而且比視野小")
        for key, label, _, rw, _, lo, hi in TIMING_ITEMS:
            it = (tm.get("items") or {}).get(key) or {}
            dev = str(it.get("dev", "") or "")
            if not plcnet.split_dev(dev)[1]:
                self.timing[key] = None
                continue
            try:
                if it.get("type", "int16") not in WORD_TYPES:
                    raise ValueError("格式要是字")
                p = _point(dm, dev, it.get("type", "int16"), label, int(it.get("dec", 1)), write=(rw == "write"))
                self.timing[key] = p
                if rw == "write" and it.get("value") not in (None, ""):
                    v = float(it["value"])
                    if not lo <= v <= hi:
                        raise ValueError("數值要 %g～%g" % (lo, hi))
            except (ValueError, TypeError) as ex:
                errors.append("拍照時機 %s：%s" % (label, ex))
        self.shotlog = None
        ld = str(tm.get("log_dev", "") or "")
        if plcnet.split_dev(ld)[1]:
            try:
                self.shotlog = _point(dm, ld, "uint16", "每張紙紀錄區塊")
                self.shotlog["nregs"] = sheetmap.WORDS
            except ValueError as ex:
                errors.append("每張紙紀錄區塊：%s" % ex)
        elif self.sheet is None:
            errors.append("拍照時機 每張紙紀錄：軟元件空白，軟體會分不出每一張紙（預設 AOI・D1100）")
        # 線速度校正係數
        self.lsgain = None
        lg = dict(default_lsgain(), **(cfg.get("lsgain") or {}))
        if plcnet.split_dev(str(lg.get("dev", "") or ""))[1]:
            try:
                if lg.get("type") not in WORD_TYPES:
                    raise ValueError("格式要是字")
                dec = int(lg.get("dec", 3))
                if not 0 <= dec <= 6:
                    raise ValueError("小數位數要 0～6")
                try:
                    lo, hi = float(lg.get("min")), float(lg.get("max"))
                except (TypeError, ValueError):
                    raise ValueError("上限、下限要填數字")
                if not 0 < lo < hi <= 1000:
                    raise ValueError("下限要大於 0，上限要大於下限（最大 1000）")
                if lg.get("value") not in (None, ""):
                    lsgain_value(lg, lg["value"])
                self.lsgain = _point(dm, lg["dev"], lg["type"], "線速度校正係數", dec, write=True)
            except (ValueError, TypeError) as ex:
                errors.append("線速度校正：%s" % ex)
        rd2 = dict(reject_mod.default_road(), **(cfg.get("road") or {}))
        self.paper_pt = None
        try:
            if not 0 <= float(rd2["distance"]) <= 100000 or not 0 <= float(rd2["gap"]) <= 5000:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("路上幾張紙：距離要 0～100000 mm、紙間隙 0～5000 mm")
        if rd2.get("paper_src") == "plc":
            try:
                self.paper_pt = _point(dm, rd2.get("paper_dev", ""), "int16", "紙幅軟元件", 1)
            except ValueError as ex:
                errors.append("紙幅軟元件：%s" % ex)
        tl = cfg.get("tools") or {}
        if tl.get("unchecked", "alarm") not in ("alarm", "reject", "mark"):
            errors.append("未檢查的處理方式錯誤")
        nt = notify_mod.merge_notify(cfg.get("notify"))
        for t in ("from", "to"):
            try:
                notify_mod._hm(nt["quiet"].get(t))
            except (ValueError, AttributeError):
                errors.append("通知安靜時段時間格式需為 HH:MM")
        try:
            v = int(nt.get("hour_cap", 20))
            if not 0 <= v <= 1000:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("通知每小時上限需為 0～1000")

    def all_points(self):
        pts = list(self.tags) + list(self.io.values())
        if self.chart:
            pts.append(self.chart)
        if self.speed_set:
            pts.append(self.speed_set)
        pts += list(self.aoi.values())
        if self.sheet:
            pts.append(self.sheet)
        pts += list(self.reject_in.values())
        pts += list(self.alarm_src)
        pts += [p for p in self.timing.values() if p]
        if self.lsgain:
            pts.append(self.lsgain)
        if self.paper_pt:
            pts.append(self.paper_pt)
        if self.shotlog:
            pts.append(self.shotlog)
        return pts

    def _build_plan(self):
        groups = {}
        for p in self.all_points():
            g = groups.setdefault((p["table"], p["dev"]), set())
            for k in range(p["nregs"]):
                g.add(p["addr"] + k)
        blocks = []
        for (table, dev), addrs in sorted(groups.items()):
            is_reg = table in WORD_TABLES
            limit = 125 if is_reg else 2000
            gap = 32 if is_reg else 256
            s = sorted(addrs)
            start = end = s[0]
            for a in s[1:]:
                if a - end <= gap and a - start + 1 <= limit:
                    end = a
                else:
                    blocks.append((table, start, end - start + 1))
                    start = end = a
            blocks.append((table, start, end - start + 1))
        return blocks


# ---------------------------------------------------------------- MODBUS TCP
class ModbusError(Exception):
    pass


EXC_TEXT = {1: "不支援的功能碼", 2: "位址未分配（請檢查 PLC 的 MODBUS 軟元件分配）", 3: "資料數量錯誤",
            4: "PLC 處理錯誤", 6: "PLC 忙碌中"}


class ModbusTcpClient:
    def __init__(self, host, port, unit, timeout):
        self.host, self.port, self.unit, self.timeout = host, port, unit, timeout
        self.sock = None
        self.tid = 0

    def connect(self):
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

    def _recv_exact(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("PLC 關閉了連線")
            buf += chunk
        return buf

    def _request(self, fc, payload):
        self.tid = (self.tid + 1) & 0xFFFF
        pdu = bytes([fc]) + payload
        self.sock.sendall(struct.pack(">HHHB", self.tid, 0, len(pdu) + 1, self.unit) + pdu)
        while True:
            tid, proto, length, unit = struct.unpack(">HHHB", self._recv_exact(7))
            if length < 2 or length > 260:
                raise ConnectionError("收到錯誤的 MODBUS 封包長度")
            body = self._recv_exact(length - 1)
            if tid == self.tid:
                break
        if body[0] == (fc | 0x80):
            code = body[1] if len(body) > 1 else 0
            raise ModbusError("MODBUS 例外 %d：%s" % (code, EXC_TEXT.get(code, "未知錯誤")))
        if body[0] != fc:
            raise ConnectionError("回應功能碼不符")
        return body

    def read_bits(self, fc, addr, count):
        body = self._request(fc, struct.pack(">HH", addr, count))
        nbytes = body[1]
        data = body[2:2 + nbytes]
        if nbytes < (count + 7) // 8 or len(data) < nbytes:
            raise ConnectionError("位元資料長度不足")
        return [(data[i >> 3] >> (i & 7)) & 1 for i in range(count)]

    def read_registers(self, fc, addr, count):
        body = self._request(fc, struct.pack(">HH", addr, count))
        nbytes = body[1]
        if nbytes != count * 2 or len(body) < 2 + nbytes:
            raise ConnectionError("暫存器資料長度不足")
        return list(struct.unpack(">%dH" % count, body[2:2 + nbytes]))

    def write_coil(self, addr, on):
        self._request(5, struct.pack(">HH", addr, 0xFF00 if on else 0))

    def write_registers(self, addr, regs):
        if len(regs) == 1:
            self._request(6, struct.pack(">HH", addr, regs[0] & 0xFFFF))
        else:
            self._request(16, struct.pack(">HHB", addr, len(regs), len(regs) * 2)
                          + struct.pack(">%dH" % len(regs), *[r & 0xFFFF for r in regs]))


FC = {"coil": 1, "input": 2, "holding": 3}


def read_plan(client, plan):
    data = {"coil": {}, "input": {}, "holding": {}}
    for table, start, count in plan:
        if table in WORD_TABLES:
            vals = client.read_registers(FC[table], start, count)
        else:
            vals = client.read_bits(FC[table], start, count)
        d = data[table]
        for i, v in enumerate(vals):
            d[start + i] = v
    return data


def decode_point(p, data, word_order=None):
    """data＝{PLC代號: {軟元件: {編號: 值}}}；那台沒連上或沒讀到 → None"""
    if p is None:
        return None
    try:
        tb = data[p["plc"]][p["space"]]
        a = p["addr"]
        typ = p["type"]
        if typ == "bit":
            return tb[a]
        r0 = tb[a]
        if typ == "uint16":
            return r0
        if typ == "int16":
            return r0 - 0x10000 if r0 & 0x8000 else r0
        r1 = tb[a + 1]
    except (KeyError, TypeError):
        return None
    lo, hi = (r0, r1) if p.get("wo", "low_first") == "low_first" else (r1, r0)
    raw = (hi << 16) | lo
    if typ == "uint32":
        return raw
    if typ == "int32":
        return raw - 0x100000000 if raw & 0x80000000 else raw
    return struct.unpack(">f", struct.pack(">I", raw))[0]


def encode_value(typ, raw, word_order):
    """把要寫入的原始值轉成暫存器清單"""
    if typ == "int16":
        if not -32768 <= raw <= 32767:
            raise ValueError("超出 16 位元整數範圍（-32768~32767）")
        return [raw & 0xFFFF]
    if typ == "uint16":
        if not 0 <= raw <= 65535:
            raise ValueError("超出 16 位元無號整數範圍（0~65535）")
        return [raw]
    if typ in ("int32", "uint32"):
        lo_lim, hi_lim = (-2 ** 31, 2 ** 31 - 1) if typ == "int32" else (0, 2 ** 32 - 1)
        if not lo_lim <= raw <= hi_lim:
            raise ValueError("超出 32 位元範圍")
        u = raw & 0xFFFFFFFF
    else:
        u = struct.unpack(">I", struct.pack(">f", float(raw)))[0]
    lo, hi = u & 0xFFFF, u >> 16
    return [lo, hi] if word_order == "low_first" else [hi, lo]


def scaled(p, v):
    """整數格式依小數位數自動換算（12345、2 位 → 123.45）；浮點數直接使用"""
    if p["type"] == "float32":
        return v
    return v / (10 ** p["decimals"]) if p["decimals"] else v


def format_value(p, v):
    """點位顯示值，固定小數位數"""
    if v is None:
        return ""
    if p["type"] == "bit":
        return "1" if v else "0"
    x = scaled(p, v)
    if isinstance(x, float) and not math.isfinite(x):
        return "NaN" if math.isnan(x) else ("Inf" if x > 0 else "-Inf")
    return "%.*f" % (p["decimals"], x)


def value_of(p, v):
    """點位數值（float），給曲線圖用"""
    if v is None:
        return None
    x = float(scaled(p, v))
    return x if math.isfinite(x) else None


def timer_value(p, raw):
    """觸發時間：整數格式為隱含小數（100 → 1.00），浮點數直接使用"""
    if raw is None:
        return None
    if p["type"] == "float32":
        return float(raw) if math.isfinite(raw) else None
    return raw / (10 ** p["decimals"])


def timer_raw(p, seconds):
    if p["type"] == "float32":
        return float(seconds)
    return int(round(float(seconds) * (10 ** p["decimals"])))


def format_signed(x, decimals):
    s = "%.*f" % (decimals, x)
    if s.startswith("-"):
        if float(s) == 0:
            s = s[1:]
        else:
            return s
    return "+" + s


# ---------------------------------------------------------------- 曲線圖座標
def chart_axis(t_last, dt, left_step=None, ngrid=10):
    """
    回傳 (left_step, max_left_step)。橫軸固定 ngrid 格，每格 dt 秒。
    跟隨模式（left_step=None）：最新點落在最右格；不足 ngrid 格時從 0 開始。
    """
    if dt <= 0:
        dt = 1.0
    n_last = int(math.floor(t_last / dt + 1e-6)) if t_last and t_last > 0 else 0
    if t_last and t_last / dt - n_last > 1e-6:
        n_last += 1
    max_left = max(0, n_last - ngrid)
    if left_step is None:
        return max_left, max_left
    return max(0, min(int(left_step), max_left)), max_left


def tick_label(v, dt):
    if abs(dt - round(dt)) < 1e-9:
        return "%d" % int(round(v))
    if abs(dt * 10 - round(dt * 10)) < 1e-9:
        return "%.1f" % v
    return "%.2f" % v


# ---------------------------------------------------------------- 引擎
class Engine:
    def __init__(self, cfg_path, log=None):
        self.cfg_path = cfg_path
        self.log = log
        self.lock = threading.RLock()
        self.ev_lock = threading.Lock()
        self.events = collections.deque(maxlen=1000)
        self.event_seq = 0
        self._migrated = None
        self._upgrade_note = self._upgrade_backup(cfg_path)
        self.cfg = self._load_config()
        if self._upgrade_note:
            self.event(self._upgrade_note, "設定")
        if self._migrated:
            self.event(self._migrated, "設定")
        try:
            self.cc = CompiledConfig(self.cfg)
            self.config_error = None
        except ConfigError as e:
            self.config_error = e.errors
            bad = ""
            try:  # 先把有錯的設定檔另存一份，之後存設定才不會蓋掉客戶原本的設定
                if os.path.isfile(cfg_path):
                    bad = os.path.splitext(cfg_path)[0] + "_有錯誤_%s.json" % time.strftime("%Y%m%d_%H%M%S")
                    shutil.copy2(cfg_path, bad)
            except OSError:
                bad = ""
            self.event("設定檔有錯誤，暫時改用預設值：" + "；".join(e.errors) +
                       ("。原本的設定已另存為 %s，可用「恢復出廠 › 匯入設定」或請廠商修正" % os.path.basename(bad) if bad else ""), "異常")
            self.cfg = default_config()
            self.cc = CompiledConfig(self.cfg)
        self.config_version = 1
        self.want_connected = False
        self.manual_conn = False     # 有人按「連線」：沒勾「自動連線」的 PLC 也要連
        self.state = "離線"
        self.last_error = ""
        self.client = None
        self.data = {}
        self.pool = plcnet.PlcPool(self.event)
        self._pool_apply()
        self.reconnect_flag = False
        self.ops = queue.Queue()
        self._reset_live()
        self.cycle_ms = self.cycle_avg = self.cycle_max = 0.0
        self.poll_count = 0
        self.error_count = 0
        self.last_read_time = None
        # 記錄檔
        self.rec_fp = self.rec_writer = self.rec_name = self.rec_tags = None
        self.rec_rows = 0
        self.rec_order = {"customer": "", "factory": "", "version": ""}
        self.last_saved = None
        self.trigger_count = 0
        # 採集中狀態（按開始才進入，存檔後退出；不在採集中時的觸發不記錄）
        self.collecting = False
        self.stop_deadline = None   # 按停止後等存檔信號的期限（monotonic）
        self.idle_trig_logged = False
        self.btn_prev = {"start_btn": None, "stop_btn": None}
        self.speed_set_val = None
        # 曲線
        self.chart_points = []  # [(t 秒, 值)]
        self.chart_t0 = None
        self.chart_session = 0
        self.chart_active = False
        self.chart_point_cfg = dict(self.cc.chart)
        # AOI
        self.aoi_io = {}
        self.run_prev = None      # 上一次讀到的檢測啟動（M1）
        self.miss_last = None
        self.end_at = None        # M1 OFF 後，預定結束資料夾的時間（monotonic）
        self.sheet_raw = None
        self.timed = []  # [(到期 monotonic, op)]
        base = os.path.dirname(os.path.abspath(cfg_path))
        self.base = base
        self.auth = auth_mod.Auth(os.path.join(base, "auth.json"), self.event)
        self.orders = orders_mod.OrderBook(os.path.join(base, "orders.json"), self.event)
        self.aoi = aoi_mod.AoiManager(lambda: self.cfg.get("aoi", {}), base, self.event, self.current_values,
                                      get_order=self.orders.current, get_root=lambda: self.cfg)
        self.iv4 = iv4_mod.Iv4Link(lambda: dict(self.cfg.get("iv4", {})), self.event)
        self._init_extras(base)
        self.ftp = None
        self.ftp_cfg = ftpserver.FtpConfig()
        self.ftp_state = "停止"
        self.ftp_port = None
        self._ftp_apply()
        self.running = True
        self.thread = threading.Thread(target=self._run, name="poller", daemon=True)
        self.thread.start()
        self.extras_thread = threading.Thread(target=self._extras_loop, name="extras", daemon=True)
        self.extras_thread.start()
        # v4.3：開程式就照上次的選擇自動連線（預設連線），現場不用每次按「連線」
        ui = self.cfg.get("ui", {})
        if ui.get("plc_on", True) and os.environ.get("AOI_NO_AUTOCONNECT") != "1":
            self.set_connected(True, remember=False)
        if ui.get("iv4_on", True) and os.environ.get("AOI_NO_AUTOCONNECT") != "1":
            self.iv4.set_connected(True)

    # ---- 步驟 3～6：資料管理、恢復出廠、剔除與警報、停機、報告、SPC、通知
    def _init_extras(self, base):
        self._lamp_was = False
        self._disk_checked = 0.0
        self.notifier = notify_mod.Notifier(lambda: self.cfg.get("notify", {}), base, self.event,
                                            get_name=lambda: self.cfg.get("aoi", {}).get("name", ""),
                                            feature_on=lambda: self.auth.feature_on("notify"))
        self.watch = notify_mod.Watch(self.notifier)
        self.rejector = reject_mod.RejectTracker(lambda: self.cfg.get("reject", {}), lambda: self.cfg.get("reject_dev", {}),
                                                 self.event, writer=self._reject_write, notify=self._notify,
                                                 linked=lambda: not self.cc.solo, on_close=self._on_bundle_close)
        self.sheet_log = reclog.RowLog("每張紙紀錄", ["時間", "紙張序號", "PLC 紙號", "判定", "NG 位置", "原因", "線速度(m/min)", "車速(Pcs/min)"], self.event)
        self.bundle_log = reclog.RowLog("每捆紀錄", ["時間", "捆號", "張數", "每捆張數", "NG 張數", "有問題的張（捆內第幾張）", "結束方式", "結果"], self.event)
        self.downtime = downtime_mod.DowntimeTracker(lambda: self.cfg.get("downtime", {}), base, self.event,
                                                     notify=self._notify)
        self.spc = report_mod.SpcCollector()
        self.speed_log = report_mod.SpeedLog()
        self.fm = files_mod.FileManager(self._fm_roots, self._fm_locked, self.event)
        self.factory_path = os.path.join(base, "factory.json")
        self.bundle_raw = {"bundle": None, "in": None}
        self.last_report = None
        self.shifts = shifts_mod.Shifts(lambda: self.cfg.get("shift", {}), base, self.event,
                                        get_oee=lambda: self.cfg.get("oee", {}))
        self.malarm = malarm_mod.MachineAlarms(lambda: self.cfg.get("alarm", {}), base, self.event,
                                               get_ctx=self._alarm_ctx)
        self.timing_learned = None
        self.flap = flap_mod.FlapLearner(os.path.join(base, "flap_state.json"), self.event)
        self._auto_wr = {}
        self.ptimes = collections.deque(maxlen=200)     # IV4 每張的處理時間
        self._pitch_warned = None
        self._last_proc = None
        self.aoi.on_sheet_final = self._on_sheet_final
        self.aoi.on_batch_end = self._on_batch_end
        self.aoi.on_rejudge = self._on_rejudge
        self.sheet_judged = collections.OrderedDict()   # (資料夾, 序號) → (哪一班, 哪一天, 判定)，改判時扣回來
        self.stop_cnt = [0.0, 0.0, None]                # 這次停機已經算進班別的 [停機秒, 計畫停機秒, 哪一筆]
        self.done_batch = {}                            # 最近結束的一批：數量、車速曲線、SPC（報告用）
        self.iv4.on_result = self._on_iv4_result
        self.mapper = sheetmap.ShotMapper(lambda m: self.event(m, "AOI"))
        self.iv4.on_stats = self.mapper.on_stats
        plcnet.BEFORE_READ = self.mapper.snap
        self._log_time = None

    def feature(self, key):
        return self.auth.feature_on(key)

    def _notify(self, key, val):
        """各模組的通知入口：停機過久要先比分鐘數"""
        if key == "stop_long":
            mins = float(self.notifier.cond("stop_long").get("val") or 15)
            if float(val) < mins * 60:
                return False
            return self.notifier.fire("stop_long", "停機已 %s" % downtime_mod.fmt_secs(val))
        return self.notifier.fire(key, str(val))

    def _reject_write(self, kind, on, pulse=None):
        """剔除／警報／停機要求寫到 PLC；沒設定軟元件回傳 False"""
        key = {"reject": "out_reject", "alarm": "out_alarm", "stop": "out_stop"}[kind]
        with self.lock:
            p = self.cc.reject_out.get(key)
        if p is None:
            return False
        if not self.want_connected:
            if on:
                self.event("尚未連線到 PLC，%s 沒有寫入" % p["device"], "AOI")
            else:
                self.ops.put(("rj_bit", key, False))
            return False
        self.ops.put(("rj_bit", key, bool(on)))
        if pulse and on:
            self.timed.append((time.monotonic() + float(pulse), ("rj_bit", key, False)))
        return True

    def _on_iv4_result(self, r):
        if r.get("ptime"):
            self.ptimes.append(int(r["ptime"]))
        if self.aoi.mapped:
            self.mapper.on_result(r)  # 對位模式：等 PLC 的紙張紀錄再歸
            return
        if not self.aoi.on_result(r["judge"], r.get("values"), r.get("master"), tools=r.get("tools")):
            pass  # 沒有進行中的資料夾：不記

    def _on_shotlog(self, cc, now):
        """對位模式：讀 PLC 每張紙紀錄 → 對 IV4 判定 → 一張一張結算"""
        p = cc.shotlog
        d = self.data.get(p["plc"])      # 編號要跟數值同一次讀到的，分開拿會把照片對到後面的紙
        t, snap = getattr(d, "time", None), getattr(d, "snap", None)
        if t is None or t == self._log_time:
            return  # 同一次讀到的資料不要算兩次
        self._log_time = t
        try:
            tb = d[p["space"]]
            block = [tb[p["addr"] + i] for i in range(sheetmap.WORDS)]
        except (KeyError, TypeError):
            return
        # 漏觸發＝紀錄區塊 +4「來不及拍的張數」（EabLostCnt），不用另外填軟元件
        mv, last = int(block[4]), self.miss_last
        self.miss_last = mv
        if last is not None and 0 < mv - last < 1000:
            self._add_missed(mv - last)
            self.event("漏觸發 %d 次（紙來不及拍；PLC 累計 %d）" % (mv - last, mv), "AOI")
        items = self.mapper.on_plc(block, snap, stopped=self.run_prev is False)
        lost, self.mapper.dropped = self.mapper.dropped, 0
        if 0 < lost < 1000:
            self._add_missed(lost)
        for item in items:
            self.aoi.on_mapped(item, now)

    def _flap_tick(self, cc, data):
        """糊面長度：光電自己量、自己學；基準值跟 PLC 不一樣就寫過去"""
        pn, pw = cc.timing.get("flap_now"), cc.timing.get("flap_len")
        if pn is None or pw is None:
            return
        o = self.orders.current()
        tol = float(((self.cfg["timing"]["items"].get("long_on") or {}).get("value")) or 20)
        cnt = None
        if cc.shotlog is not None:
            cnt = ((data.get(cc.shotlog["plc"]) or {}).get(cc.shotlog["space"]) or {}).get(cc.shotlog["addr"])
        warn = self.flap.feed(value_of(pn, decode_point(pn, data)), cnt, "/".join((o["customer"], o["factory"], o["version"])), tol)
        if warn:
            self.event(warn, "警告")          # 已經有別的警報時，警報文字不會換，所以事件也要寫
            self.rejector.seq_alarm(warn)
        want = [(pw, self.flap.want())]
        tm = self.cfg["timing"]
        pp = cc.timing.get("pitch")
        if tm.get("auto", True):
            v = auto_pitch(float(tm["fov"]), float(tm["overlap"]), self.flap.ref)
            tm["items"]["pitch"]["value"] = v
            if pp is not None and self.flap.ref:            # 還沒學好前，間距等人按「寫入 PLC」
                want.append((pp, v))
        for p, v in want:
            have = value_of(p, decode_point(p, data))
            t0 = self._auto_wr.get(p["device"], 0.0)
            if have is None or abs(have - v) < 0.06 or time.monotonic() - t0 < 3:       # 最快 3 秒寫一次
                continue
            self._auto_wr[p["device"]] = time.monotonic()
            self.ops.put(("pt_val", p, float(v) if p["type"] == "float32" else int(round(v * 10 ** p["decimals"])), "", ""))

    def flap_relearn(self, who=""):
        self.flap.relearn("按了「重新學」" + ("，" + who if who else ""))

    def _add_missed(self, n):
        """光電有過紙、但沒有拍到或沒有紀錄：張數、捆數照樣要算，才不會跟實際差掉"""
        self.aoi.add_miss(n)
        self.shifts.add(miss=n)
        b, vals = self.aoi.batch, self.current_values()
        for _ in range(n):
            if b:
                self._log_sheet({"batch": b["name"], "seq": "", "no": None, "tagv": vals}, "漏觸發")
            if self.feature("reject"):
                self.rejector.on_sheet("-", False, pos="漏觸發", unchecked=True)

    def _log_sheet(self, f, judge):
        """每張紙一列，跟點位表的數值一起存在那一批的資料夾"""
        line = self.chart_live
        pcs = self.pcs(line)
        self.sheet_log.add(os.path.join(self.aoi.root(), f["batch"]),
                           [time.strftime("%Y-%m-%d %H:%M:%S"), f["seq"], "" if f.get("no") is None else f["no"], judge,
                            f.get("pos_text", ""), f.get("seq_err") or "", "" if line is None else "%.*f" % (self.cc.chart["decimals"], line),
                            "" if pcs is None else "%.*f" % (self.cc.chart["decimals"], pcs)], f.get("tagv") or [])

    def _on_bundle_close(self, row):
        b = self.aoi.batch
        if b:
            self.bundle_log.add(b["path"], [row["time"], row["no"], row["count"], row.get("size") or "", row["ng"],
                                            "、".join(str(x["at"]) for x in row["ng_at"]), row["end"], row["result"]], self.current_values())

    def _alarm_ctx(self):
        o = self.orders.current()
        return {"shift": self.shifts.st.get("cur") or "", "customer": o["customer"], "factory": o["factory"],
                "version": o["version"]}

    def _on_sheet_final(self, f):
        unchecked = bool(f.get("unchecked"))
        self.shifts.add(sheets=1, ok=0 if (f["ng"] or unchecked) else 1, ng=1 if f["ng"] and not unchecked else 0,
                        unchecked=1 if unchecked else 0)
        judge = "未檢查" if unchecked else ("NG" if f["ng"] else "OK")
        self._log_sheet(f, judge)
        self.sheet_judged[(f["batch"], f["seq"])] = (self.shifts.st["since"], self.shifts.st["day"], judge)
        while len(self.sheet_judged) > 1000:
            self.sheet_judged.popitem(last=False)
        self.rejector.on_batch(f["batch"])
        self.spc.on_batch(f["batch"])
        vals = [v for vs in (f.get("values") or []) for v in (vs or [])]
        self.spc.add(f["seq"], vals)
        if self.feature("reject") or self.feature("notify"):
            self.rejector.on_sheet(f["seq"], f["ng"], pos=f.get("pos_text", ""), unchecked=unchecked)
        if unchecked:
            act = (self.cfg.get("tools") or {}).get("unchecked", "alarm")
            text = "第 %d 張紙未檢查（%s）" % (f["seq"], f.get("seq_err") or "")
            if act == "alarm" or (act == "reject" and self.cc.solo):      # 單機沒有捆可以剔除，改亮警報
                self.rejector.seq_alarm(text)
            return
        if f.get("seq_err"):
            _, _, _, action = aoi_mod.position_cfg(self.cfg.get("aoi", {}))
            text = "第 %d 張紙 %s" % (f["seq"], f["seq_err"])
            if action == "alarm":
                self.rejector.seq_alarm(text)
            else:
                self._notify("seq_err", text)

    def _on_rejudge(self, batch, seq, judge):
        """人工改判：本班、當日的 OK／NG 一起改（已經換班、換日的不動）"""
        k = (batch, seq)
        if k not in self.sheet_judged:
            return
        since, day, old = self.sheet_judged[k]
        if old == judge:
            return
        key = {"OK": "ok", "NG": "ng", "未檢查": "unchecked"}
        self.shifts.move(key[old], key[judge], since, day)
        self.sheet_judged[k] = (since, day, judge)

    def _on_batch_end(self, b):
        # 結束當下就留一份：5 秒後產生報告時，下一批可能已經開始了
        self.done_batch = {"b": dict(b), "order": self.orders.current(),
                           "speed": self.speed_log.points() if self.speed_log.batch == b["name"] else [],
                           "spc": self.spc.table(self.cfg.get("spc", {}).get("limits") or []) if self.spc.batch == b["name"] else []}

        def later():
            try:
                if self.feature("report") and self.cfg.get("report", {}).get("auto", True):
                    self.make_report(b["name"], auto=True)
            except Exception as e:  # noqa
                self.event("訂單報告產生失敗：%s" % e, "AOI")
            n = int(b.get("ok", 0)) + int(b.get("ng", 0))
            rate = 100.0 * int(b.get("ng", 0)) / n if n else 0.0
            self._notify("batch_end", "%s 結束：%d 張、NG %d 張（%.2f%%）" % (b["name"], n, int(b.get("ng", 0)), rate))
        t = threading.Timer(5.0, later)
        t.daemon = True
        t.start()

    def _extras_loop(self):
        while self.running:
            try:
                self._extras_tick()
            except Exception as e:  # noqa
                self.event("背景工作錯誤：%s" % e)
            time.sleep(1.0)

    def _extras_tick(self, now=None):
        nowts = time.time() if now is None else now
        with self.lock:
            want, conn = self.want_connected, self.state == "已連線"
            speed, setv = self.chart_live, self.speed_set_val
        self.watch.link("plc_down", want, conn, "PLC ", nowts)
        ivs = self.iv4.snapshot()
        self.watch.link("aoi_down", ivs["want"], ivs["connected"], "AOI（IV4）", nowts)
        self.watch.shift(self._shift_summary)
        self.shifts.tick()
        self.sheet_log.flush()
        self.bundle_log.flush()
        self._backup_tick(datetime.datetime.now())
        # 異常燈亮、硬碟空間不足（冷卻時間由通知模組控制）
        with self.lock:
            lamp_on = bool(conn and self.io_state.get("alarm_lamp"))
        if lamp_on and not self._lamp_was:
            self.notifier.fire("alarm_lamp", "PLC 異常指示燈亮")
        self._lamp_was = lamp_on
        if nowts - self._disk_checked >= 60:
            self._disk_checked = nowts
            try:
                free_gb = shutil.disk_usage(self.aoi.root()).free / 1024 ** 3
                lim = float(self.notifier.cond("disk_low").get("val") or 50)
                if free_gb < lim:
                    self.notifier.fire("disk_low", "硬碟剩 %.0f GB（低於 %.0f GB）" % (free_gb, lim))
            except (OSError, ValueError, TypeError):
                pass
        b = self.aoi.batch
        if b and b.get("end") is None:
            self.speed_log.on_batch(b["name"])
            self.rejector.on_batch(b["name"])
            self.spc.on_batch(b["name"])
            if conn:
                self.speed_log.add(nowts, speed, setv)

    def _shift_summary(self):
        snap = self.aoi.snapshot()
        t = snap["totals"]
        dt = self.downtime.snapshot()["recent"]
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        dts = [d for d in dt if d["start"].startswith(today)]
        return "累計 OK %d、NG %d；今天停機 %d 次、共 %s" % (t["ok"], t["ng"], len(dts),
                                                    downtime_mod.fmt_secs(sum(int(d["secs"]) for d in dts)))

    # ---- 機台異常復歸：同時點動最多 3 個點
    def machine_reset(self, who=""):
        with self.lock:
            pts = list(self.cc.alarm_reset)
        if not pts:
            raise ValueError("沒有設定要復歸的點（設定｜機台異常 › 異常復歸）")
        res = []
        now = time.strftime("%H:%M:%S")
        for p in pts:
            try:
                self._write_bit(p, True)
                self.timed.append((time.monotonic() + p["ms"] / 1000.0, ("pt_bit", p, False, "")))
                res.append({"name": p["label"], "ok": True})
                self.malarm.reset_result[p["label"]] = "%s 成功" % now
            except ValueError as e:
                res.append({"name": p["label"], "ok": False, "error": str(e)})
                self.malarm.reset_result[p["label"]] = "%s 失敗" % now
                self.event("異常復歸 %s 失敗：%s" % (p["label"], e), "異常")
        self.event("異常復歸（%s）%s" % ("、".join(r["name"] + ("" if r["ok"] else "失敗") for r in res),
                                    "，" + who if who else ""), "操作")
        return res

    # ---- 每天自動備份（設定、帳號、客戶與配方；可選加即時數據紀錄）
    BACKUP_FILES = ("config.json", "auth.json", "orders.json", "factory.json")

    def backup_dir(self):
        f = str((self.cfg.get("backup") or {}).get("folder") or "").strip()
        return f if f and os.path.isabs(f) else os.path.join(self.base, f or "備份")

    def backup_now(self, auto=False, who=""):
        import zipfile
        bk = self.cfg.get("backup") or {}
        folder = self.backup_dir()
        os.makedirs(folder, exist_ok=True)
        base = "%s備份_%s%s" % (APP_NAME, datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), "_自動" if auto else "")
        name, k = base + ".zip", 1
        while os.path.exists(os.path.join(folder, name)):      # 不可以蓋掉已經有的備份
            k += 1
            name = "%s_%d.zip" % (base, k)
        path = os.path.join(folder, name)
        try:
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                for fn in self.BACKUP_FILES:
                    p = os.path.join(self.base, fn)
                    if os.path.exists(p):
                        z.write(p, fn)
                if bk.get("what") == "with_records" and os.path.isdir(self.output_dir()):
                    for root, _, files in os.walk(self.output_dir()):
                        for f in files:
                            fp = os.path.join(root, f)
                            z.write(fp, os.path.join("即時數據紀錄", os.path.relpath(fp, self.output_dir())))
            size = os.path.getsize(path)
        except OSError as e:
            self.event("備份失敗：%s" % e, "異常")
            self._notify("backup_fail", "備份失敗：%s" % e) if hasattr(self, "notifier") else None
            raise
        keep = int(bk.get("keep_days", 30) or 30)
        cut = time.time() - keep * 86400
        for f in os.listdir(folder):
            fp = os.path.join(folder, f)
            if f.startswith(APP_NAME + "備份_") and f.endswith(".zip") and os.path.getmtime(fp) < cut:
                try:
                    os.remove(fp)
                except OSError:
                    pass
        self.last_backup = {"time": time.strftime("%Y-%m-%d %H:%M"), "size": size, "name": name, "ok": True}
        self.event("%s備份完成：%s（%.1f MB）%s" % ("自動" if auto else "", name, size / 1048576.0, "，" + who if who else ""), "設定")
        return self.last_backup

    def backup_list(self):
        folder = self.backup_dir()
        out = []
        if os.path.isdir(folder):
            for f in sorted(os.listdir(folder), reverse=True):
                if f.endswith(".zip"):
                    p = os.path.join(folder, f)
                    out.append({"name": f, "size": os.path.getsize(p),
                                "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(p)))})
        for name, folder2 in self.settings_list_upgrade():
            out.append({"name": name, "size": 0, "time": "", "upgrade": folder2})
        return out

    def settings_list_upgrade(self):
        d = os.path.join(self.base, "設定備份")
        if not os.path.isdir(d):
            return []
        return [(x, os.path.join(d, x)) for x in sorted(os.listdir(d), reverse=True) if x.startswith("換版前_")]

    def backup_restore(self, name, parts, who=""):
        """parts：settings／auth／orders；還原前先把目前的另存一份"""
        import zipfile
        if self._busy():
            raise ValueError("採集中不能還原，請先停止採集")
        files = {"settings": ("config.json", "factory.json"), "auth": ("auth.json",), "orders": ("orders.json",)}
        want = [f for k in parts for f in files.get(k, ())]
        if not want:
            raise ValueError("請勾選要還原的內容")
        self.backup_now(who="還原前自動另存")
        src = None
        for b in self.backup_list():
            if b["name"] == name:
                src = b
        if src is None:
            raise ValueError("找不到這個備份")
        got = {}
        if src.get("upgrade"):
            for f in want:
                p = os.path.join(src["upgrade"], f)
                if os.path.exists(p):
                    got[f] = open(p, "rb").read()
        else:
            with zipfile.ZipFile(os.path.join(self.backup_dir(), name)) as z:
                for f in want:
                    if f in z.namelist():
                        got[f] = z.read(f)
        for f, data in got.items():
            with open(os.path.join(self.base, f), "wb") as fp:
                fp.write(data)
        if "config.json" in got:
            cfg = merge_config(json.loads(got["config.json"].decode("utf-8-sig")))
            self.apply_config(cfg, quiet=True)
        if "auth.json" in got:
            self.auth.reload()
        if "orders.json" in got:
            self.orders.import_data(json.loads(got["orders.json"].decode("utf-8-sig")))
        self.event("從備份還原：%s（%s）%s" % (name, "、".join(sorted(got)), "，" + who if who else ""), "設定")
        return sorted(got)

    def _backup_tick(self, now):
        bk = self.cfg.get("backup") or {}
        if not bk.get("on", True):
            return
        key = now.strftime("%Y-%m-%d") + " " + str(bk.get("time", "23:30"))
        if now.strftime("%H:%M") == str(bk.get("time", "23:30")) and getattr(self, "_backup_done", "") != key:
            self._backup_done = key
            try:
                self.backup_now(auto=True)
            except OSError:
                pass

    # ---- 班別
    def switch_shift(self, name, force=False, who=""):
        return self.shifts.switch(name, force, who)

    # ---- 拍照時機
    def timing_write(self, who=""):
        """把設定頁的數值寫進 PLC（每個參數各自的 PLC・軟元件）"""
        with self.lock:
            tm = self.cfg.get("timing") or {}
            pts = dict(self.cc.timing)
        out = []
        for key, label, _, rw, _, _, _ in TIMING_ITEMS:
            p = pts.get(key)
            if rw != "write" or p is None:
                continue
            v = ((tm.get("items") or {}).get(key) or {}).get("value")
            if key == "flap_len":
                v = self.flap.want()                         # 光電自己學的；還沒學好＝0＝PLC 先不判
            if v in (None, ""):
                continue
            raw = float(v) if p["type"] == "float32" else int(round(float(v) * 10 ** p["decimals"]))
            try:
                self._write_value(p, raw)
                out.append({"item": label, "ok": True, "value": v})
            except ValueError as e:
                out.append({"item": label, "ok": False, "error": str(e)})
        if any(x["ok"] for x in out):
            with self.lock:
                self.cfg.setdefault("timing", {})["last_write"] = time.strftime("%Y-%m-%d %H:%M")
                try:
                    self._write_config(self.cfg)
                except OSError:
                    pass
        self.event("拍照時機寫入 PLC：%s%s" % ("、".join("%s=%s" % (x["item"], x["value"]) if x["ok"] else x["item"] + "失敗" for x in out) or "沒有可寫的項目",
                                         "，" + who if who else ""), "設定")
        return out

    def timing_read(self):
        """從 PLC 讀目前值（最後一次批次讀到的）"""
        with self.lock:
            pts = dict(self.cc.timing)
            out = {}
            for key, *_ in TIMING_ITEMS:
                p = pts.get(key)
                v = value_of(p, decode_point(p, self.data)) if p else None
                out[key] = round(v, 2) if isinstance(v, float) else v     # 浮點數 953.2 讀回來會是 953.2000122
            return out

    # ---- 線速度校正係數（EabLsGain）
    def lsgain_read(self):
        with self.lock:
            g = dict(default_lsgain(), **(self.cfg.get("lsgain") or {}))
            p = self.cc.lsgain
            v = value_of(p, decode_point(p, self.data)) if p else None
            return {"plc": round(v, 6) if isinstance(v, float) else v, "speed": self.chart_live, "dev": p["device"] if p else "",
                    "value": g["value"], "min": g["min"], "max": g["max"], "last_write": g["last_write"]}

    def lsgain_write(self, value, who=""):
        """檢查上下限 → 寫 PLC → 存設定。超出範圍、沒連線都不會寫"""
        with self.lock:
            g = dict(default_lsgain(), **(self.cfg.get("lsgain") or {}))
            p = self.cc.lsgain
            if p is None:
                raise ValueError("線速度校正係數沒有設定軟元件")
            v = round(lsgain_value(g, value), p["decimals"])
            lsgain_value(g, v)
            old = value_of(p, decode_point(p, self.data))
        self._write_value(p, v if p["type"] == "float32" else int(round(v * 10 ** p["decimals"])))
        with self.lock:
            g.update(value=v, last_write=time.strftime("%Y-%m-%d %H:%M"))
            self.cfg["lsgain"] = g
            try:
                self._write_config(self.cfg)
            except OSError:
                pass
        self.event("線速度校正係數寫入 %s：%s → %g%s" % (p["device"], "-" if old is None else "%g" % round(old, 6), v,
                                                "，" + who if who else ""), "設定")
        return v

    def road_info(self):
        """路上幾張紙：距離 ÷（紙幅＋紙間隙）"""
        rd = dict(reject_mod.default_road(), **(self.cfg.get("road") or {}))
        paper = None
        src = "version"
        if rd.get("paper_src") == "plc" and self.cc.paper_pt:
            paper = value_of(self.cc.paper_pt, decode_point(self.cc.paper_pt, self.data))
            src = "plc"
        else:
            paper = self.orders.current().get("paper")
        if paper is None and self.timing_learned:
            paper = max(0.0, self.timing_learned - float(rd["gap"]))
            src = "learned"
        n = reject_mod.road_sheets(rd["distance"], paper, rd["gap"]) if paper else None
        return {"distance": float(rd["distance"]), "gap": float(rd["gap"]), "paper": paper, "src": src,
                "pitch": (paper + float(rd["gap"])) if paper else None, "sheets": round(n, 1) if n else None,
                "learned": self.timing_learned}

    def alarm_reset(self, who=""):
        self.rejector.alarm_reset(who)
        self.aoi.alarm_reset()

    # ---- 訂單報告
    def make_report(self, name=None, auto=False):
        snap = self.aoi.snapshot()
        name = name or (snap["batch"]["name"] if snap["batch"] else None)
        if not name:
            batches = self.aoi.list_batches()
            name = batches[0] if batches else None
        if not name:
            raise OSError("還沒有任何 AOI 資料夾")
        ng = self.aoi.ng_list(name)
        b = snap["batch"] if snap["batch"] and snap["batch"]["name"] == name else None
        done = self.done_batch if not b and (self.done_batch.get("b") or {}).get("name") == name else None
        rcfg = dict(report_mod.default_report(), **(self.cfg.get("report") or {}))
        info = {"batch": name, "machine": self.cfg.get("aoi", {}).get("name", ""), "title": rcfg.get("title", ""),
                "sign": bool(rcfg.get("sign", True)),
                "start": (b or {}).get("start") or "", "end": (b or {}).get("end") or ""}
        parts = name.split("_")
        o = self.orders.current()
        if b:
            info.update(customer=o.get("customer", ""), factory=o.get("factory", ""), version=o.get("version", ""))
            c = snap["batch_counts"]
            info["sheets"] = c["ok"] + c["ng"] + c.get("seq", 0)
            info["ng"] = c["ng"]
            info["unchecked"] = c.get("seq", 0)
        else:
            if len(parts) >= 5:
                info.update(customer=parts[0], factory=parts[1], version=parts[2])
            info["ng"] = len(ng["rows"])
            info["sheets"] = 0
            if done:
                o = done["order"]
                info.update(customer=o.get("customer", ""), factory=o.get("factory", ""), version=o.get("version", ""),
                            start=done["b"]["start"], end=done["b"]["end"], ng=done["b"]["ng"], unchecked=done["b"]["unchecked"],
                            sheets=done["b"]["ok"] + done["b"]["ng"] + done["b"]["unchecked"])
        # 每張紙紀錄才是整個資料夾的數量（按「開始檢查」會把畫面上的本批數量歸零）
        self.sheet_log.flush()
        sm = self.aoi.batch_summary(name)
        if sm and sm["ok"] + sm["ng"] + sm["unchecked"] >= int(info["sheets"] or 0):
            info.update(sheets=sm["ok"] + sm["ng"] + sm["unchecked"], ng=sm["ng"], unchecked=sm["unchecked"],
                        start=info["start"] or sm["start"], end=info["end"] or ("" if b else sm["end"]))
        info["seq_err"] = sum(1 for r in ng["rows"] if r.get("seq_err"))
        items = dict(report_mod.default_report()["items"])
        items.update(self.cfg.get("report", {}).get("items") or {})
        if not self.feature("downtime"):
            items["downtime"] = False
        live = self.speed_log.batch == name
        photos = []
        if items.get("photos"):
            for cap, path in self.aoi.ng_photo_files(name, report_mod.MAX_PHOTOS + 1):
                try:
                    with open(path, "rb") as f:
                        photos.append((cap, f.read(), aoi_mod.CTYPE.get(os.path.splitext(path)[1].lower(), "image/jpeg")))
                except OSError:
                    pass
        t0 = info["start"] or "0"
        t1 = info["end"] or "9"
        spc = self.spc.table(self.cfg.get("spc", {}).get("limits") or []) if (self.feature("spc") and self.spc.batch == name) else (None if not self.feature("spc") else (done["spc"] if done else []))
        html_text = report_mod.build_html(info, items, self.speed_log.points() if live else (done["speed"] if done else []), photos,
                                          self.downtime.between(t0, t1), spc)
        folder = str(self.cfg.get("report", {}).get("folder") or "品質報告")
        if not os.path.isabs(folder):
            folder = os.path.join(self.base, folder)
        sub = "_".join(x for x in (info.get("customer", ""), info.get("factory", "")) if x and x != orders_mod.NO_FACTORY)
        if sub:
            folder = os.path.join(folder, "".join(c for c in sub if c not in '\\/:*?"<>|'))
        p = report_mod.write_report(folder, info, html_text)
        self.last_report = p
        self.event("品質報告已產生：%s%s" % (os.path.basename(p), "（批次結束自動產生）" if auto else ""), "AOI")
        if rcfg.get("pdf", True):
            def conv():
                ok, msg = report_mod.html_to_pdf(p)
                self.event(("品質報告 PDF：%s" % os.path.basename(msg)) if ok else ("品質報告轉 PDF 失敗：%s（HTML 版照常可用）" % msg),
                           "AOI" if ok else "警告")
            threading.Thread(target=conv, name="pdf", daemon=True).start()
        return p

    # ---- 資料管理
    def _fm_roots(self):
        return {"rec": ("即時數據記錄", self.output_dir()), "aoi": ("AOI 影像", self.aoi.root())}

    def _fm_locked(self):
        out = []
        with self.lock:
            if self.rec_fp is not None and self.rec_name:
                out.append(os.path.join(self.output_dir(), self.rec_name))
        b = self.aoi.batch
        if b and b.get("end") is None:
            out.append(b["path"])
        return out

    # ---- 恢復出廠
    def factory_info(self):
        try:
            with open(self.factory_path, "r", encoding="utf-8") as f:
                d = json.load(f)
            return {"saved": True, "time": d.get("time", ""), "by": d.get("by", "")}
        except (OSError, ValueError):
            return {"saved": False, "time": "", "by": ""}

    def factory_save(self, who=""):
        with self.lock:
            cfg = json.loads(json.dumps(self.cfg))
        d = {"time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "by": who, "version": APP_VERSION,
             "config": cfg, "auth": self.auth.factory_data()}
        tmp = self.factory_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.factory_path)
        self.event("儲存目前設定為出廠值（%s）" % (who or "—"), "設定")
        return d["time"]

    # ---- 設定匯出／匯入（換電腦、更新前備份）
    def settings_dir(self):
        return os.path.join(self.base, "設定備份")

    def settings_list(self):
        folder = self.settings_dir()
        out = []
        if os.path.isdir(folder):
            for n in sorted(os.listdir(folder), reverse=True):
                fp = os.path.join(folder, n)
                if not n.endswith(".json") or not os.path.isfile(fp):
                    continue
                try:
                    with open(fp, "r", encoding="utf-8") as f:
                        d = json.load(f)
                    if d.get("kind") != SETTINGS_KIND:
                        continue
                    out.append({"name": n, "time": d.get("time", ""), "by": d.get("by", ""), "note": d.get("note", ""),
                                "app_version": d.get("app_version", ""), "size": os.path.getsize(fp)})
                except (OSError, ValueError, AttributeError):
                    continue
        return {"folder": folder, "files": out[:200]}

    def settings_export(self, who="", note=""):
        with self.lock:
            cfg = json.loads(json.dumps(self.cfg))
        try:
            with open(self.factory_path, "r", encoding="utf-8") as f:
                fac = json.load(f)
        except (OSError, ValueError):
            fac = None
        now = datetime.datetime.now()
        d = {"kind": SETTINGS_KIND, "app_version": APP_VERSION, "time": now.strftime("%Y-%m-%d %H:%M:%S"),
             "by": who, "note": str(note or "")[:60], "config": cfg, "auth": self.auth.factory_data(),
             "orders": self.orders.export_data(), "factory": fac}
        folder = self.settings_dir()
        os.makedirs(folder, exist_ok=True)
        name = "%s_v%s_%s.json" % (APP_NAME + "設定", APP_VERSION, now.strftime("%Y%m%d_%H%M%S"))
        fp = os.path.join(folder, name)
        n = 1
        while os.path.exists(fp):
            n += 1
            fp = os.path.join(folder, name[:-5] + "_%d.json" % n)
        tmp = fp + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        self.event("匯出設定：%s%s" % (os.path.basename(fp), "（%s）" % who if who else ""), "設定")
        return os.path.basename(fp)

    def settings_import(self, name, who=""):
        """匯入設定：連線、即時數據、AOI 等設定，帳號權限，客戶版號（含配方）。廠商與臨時帳號不動，所有人登出。"""
        n = os.path.basename(str(name or ""))
        fp = os.path.join(self.settings_dir(), n)
        if not n.endswith(".json") or not os.path.isfile(fp):
            raise OSError("找不到設定檔")
        with self.lock:
            if self.collecting or self.rec_fp is not None:
                raise OSError("採集中不能匯入，請先停止採集")
        try:
            with open(fp, "r", encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            raise OSError("設定檔讀不出來，可能已損壞")
        if not isinstance(d, dict) or d.get("kind") != SETTINGS_KIND or not isinstance(d.get("config"), dict):
            raise OSError("這不是 AOI生產優化系統 的設定檔")
        cfg = merge_config(d["config"])
        with self.lock:
            cfg["ui"] = dict(self.cfg.get("ui", {}))
        backup = self.settings_export(who, "匯入前自動備份")
        self.apply_config(cfg, quiet=True)
        if isinstance(d.get("orders"), dict):
            self.orders.import_data(d["orders"])
        if isinstance(d.get("factory"), dict):
            tmp = self.factory_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d["factory"], f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.factory_path)
        if isinstance(d.get("auth"), dict):
            self.auth.restore_factory(d["auth"], why="匯入設定")
        self.event("匯入設定：%s（v%s，%s）%s；匯入前的設定已備份為 %s" % (
            n, d.get("app_version", "?"), d.get("time", ""), "，" + who if who else "", backup), "設定")
        return {"name": n, "backup": backup, "app_version": d.get("app_version", "")}

    def settings_delete(self, name, who=""):
        n = os.path.basename(str(name or ""))
        fp = os.path.join(self.settings_dir(), n)
        if not n.endswith(".json") or not os.path.isfile(fp):
            raise OSError("找不到設定檔")
        os.remove(fp)
        self.event("刪除設定備份：%s%s" % (n, "（%s）" % who if who else ""), "設定")

    def factory_restore(self, who=""):
        """恢復出廠值：設定（含 IP、FTP 密碼）與帳號密碼還原；客戶與版號清單、紀錄不動"""
        try:
            with open(self.factory_path, "r", encoding="utf-8") as f:
                d = json.load(f)
            cfg, ad, src = d.get("config") or default_config(), d.get("auth"), "儲存的出廠值（%s）" % d.get("time", "")
        except (OSError, ValueError):
            cfg, ad, src = default_config(), None, "程式預設值（沒有儲存過出廠值）"
        cfg = merge_config(cfg)
        with self.lock:
            cfg["ui"] = dict(self.cfg.get("ui", {}))
        self.apply_config(cfg, quiet=True)
        self.auth.restore_factory(ad)
        self.event("恢復出廠值：使用%s%s" % (src, "（%s）" % who if who else ""), "設定")
        return src

    def clear_records(self, who=""):
        """清除全部即時數據紀錄：記錄資料夾、車速曲線、事件紀錄"""
        with self.lock:
            if self.collecting or self.rec_fp is not None:
                raise OSError("採集中不能清除，請先停止採集")
            self.chart_points = []
            self.chart_t0 = None
            self.chart_session += 1
            self.chart_active = False
        n = self.fm.clear_all("rec")
        with self.ev_lock:
            self.events.clear()
        self.event("清除全部即時數據紀錄（%d 個檔案、曲線、事件紀錄）%s" % (n, "：" + who if who else ""), "設定")
        return n

    def clear_aoi(self, who=""):
        n = self.aoi.clear_records()
        self.rejector.reset("")
        self.spc.on_batch("")
        self.speed_log.on_batch("")
        if who:
            self.event("清除全部 AOI 紀錄：%s" % who, "設定")
        return n

    def _reset_live(self):
        self.values = [None] * len(self.cc.tags)
        self.io_state = {k: None for k in self.cc.io}
        self.sig_state = {"trigger": None, "stop": None}
        self.prev = {"trigger": None, "stop": None}
        self.timer_state = {"set": None, "cur": None}
        self.chart_live = None

    # ---- 換版前自動備份：程式版本和上次開啟時不同，先把設定檔原樣複製一份
    UPGRADE_FILES = ("config.json", "auth.json", "orders.json", "factory.json", "aoi_state.json")

    def _upgrade_backup(self, cfg_path):
        base = os.path.dirname(os.path.abspath(cfg_path))
        mark = os.path.join(base, "last_version.txt")
        try:
            with open(mark, "r", encoding="utf-8") as f:
                old = f.read().strip()
        except OSError:
            old = ""
        if old == APP_VERSION:
            return None
        note = None
        if os.path.exists(cfg_path):
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            folder = os.path.join(base, "設定備份", "換版前_v%s_%s" % (old or "舊版", stamp))
            try:
                os.makedirs(folder, exist_ok=True)
                n = 0
                for fn in self.UPGRADE_FILES:
                    src = os.path.join(base, fn)
                    if os.path.exists(src):
                        shutil.copy2(src, os.path.join(folder, fn))
                        n += 1
                note = "程式版本 %s → v%s：已把原本的設定 %d 個檔案備份到「設定備份\\%s」" % (
                    ("v" + old) if old else "舊版", APP_VERSION, n, os.path.basename(folder))
            except OSError as e:
                note = "程式版本改成 v%s，但換版前備份失敗：%s" % (APP_VERSION, e)
        try:
            with open(mark, "w", encoding="utf-8") as f:
                f.write(APP_VERSION)
        except OSError:
            pass
        return note

    # ---- 設定
    def _load_config(self):
        if os.path.exists(self.cfg_path):
            try:
                with open(self.cfg_path, "r", encoding="utf-8-sig") as f:
                    raw = json.load(f)
                notes = []
                cfg = merge_config(raw, notes)
                ver = int((raw or {}).get("cfg_ver", 1) or 1)
                if ver < 5:
                    notes += migrate_v43(raw or {}, cfg)
                    notes += migrate_v442(cfg)
                if ver < CFG_VER:
                    cfg["cfg_ver"] = CFG_VER
                    self._migrated = "設定檔升級：" + ("；".join(notes) or "版本號更新")
                    try:
                        self._write_config(cfg)
                    except OSError:
                        pass
                return cfg
            except Exception as e:  # noqa
                self.event("讀取設定檔失敗：%s，改用預設值" % e)
                return default_config()
        cfg = default_config()
        try:
            self._write_config(cfg)
        except OSError:
            pass
        return cfg

    def _write_config(self, cfg):
        tmp = self.cfg_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.cfg_path)

    def get_config(self):
        with self.lock:
            return json.loads(json.dumps(self.cfg))

    def output_dir(self):
        folder = str(self.cfg["file"]["folder"]).strip()
        if not os.path.isabs(folder):
            folder = os.path.join(app_dir(), folder)
        return folder

    def apply_config(self, new_cfg, quiet=False):
        new_cfg = merge_config(new_cfg)
        cc = CompiledConfig(new_cfg)  # 錯誤丟 ConfigError
        with self.lock:
            old = self.cfg
            plc_changed = old.get("plcs") != new_cfg.get("plcs") or old["plc"] != new_cfg["plc"]
            sig_changed = False
            chart_changed = old["chart"] != new_cfg["chart"]
            self._write_config(new_cfg)
            self.cfg = new_cfg
            self.cc = cc
            self.config_error = None
            self.config_version += 1
            prev = self.prev
            self._reset_live()
            if not sig_changed:
                self.prev = prev
            if chart_changed:
                self.chart_point_cfg = dict(cc.chart)
                if self.cfg["chart"]["device"] != old["chart"]["device"]:
                    self.chart_points = []
                    self.chart_session += 1
            self._pool_apply()
            iv4_changed = old.get("iv4") != new_cfg.get("iv4")
            if old.get("aoi", {}).get("start_btn") != new_cfg["aoi"].get("start_btn"):
                self.run_prev = None
        if iv4_changed:
            self.iv4.reconnect = True
        self._ftp_apply()
        if not quiet:
            self.event("設定已儲存" + ("（PLC 連線參數變更，將重新連線）" if plc_changed and self.want_connected else ""))

    def set_ui_option(self, key, value):
        with self.lock:
            if self.cfg.get("ui", {}).get(key) == value:
                return
            self.cfg.setdefault("ui", {})[key] = value
            try:
                self._write_config(self.cfg)
            except OSError:
                pass

    # ---- FTP 伺服器
    def _ftp_apply(self):
        f = self.cfg.get("ftp", {})
        self.ftp_cfg.user = str(f.get("user", ""))
        self.ftp_cfg.password = str(f.get("password", ""))
        want = bool(f.get("enabled", True))
        port = int(f.get("port", 21))
        if self.ftp is not None and (not want or port != self.ftp_port):
            self.ftp.stop()
            self.ftp = None
            self.ftp_state = "停止"
            self.event("FTP 伺服器已停止")
        if want and self.ftp is None:
            srv = ftpserver.FtpServer(port, self.ftp_cfg, self.aoi.on_file, self.event)
            try:
                srv.start()
                self.ftp = srv
                self.ftp_port = port
                self.ftp_state = "接收中"
                self.event("FTP 伺服器啟動（Port %d，帳號 %s）" % (port, self.ftp_cfg.user))
            except OSError as e:
                self.ftp_state = "無法啟動"
                self.event("FTP 伺服器無法啟動（Port %d）：%s。請確認沒有其他 FTP 軟體佔用這個 Port" % (port, e))
        elif not want:
            self.ftp_state = "停止"

    def set_ftp_password(self, old, new):
        with self.lock:
            cur = str(self.cfg.get("ftp", {}).get("password", ""))
            if cur and str(old) != cur:
                raise ValueError("舊密碼不正確")
            new = str(new)
            if len(new) > 16:
                raise ValueError("FTP 密碼最多 16 個字（IV4 最多 16 字）")
            self.cfg.setdefault("ftp", {})["password"] = new
            self._write_config(self.cfg)
            self.ftp_cfg.password = new
        self.event("FTP 密碼已變更" if new else "FTP 密碼已清除")

    def current_values(self):
        """[(名稱, 軟元件, 顯示值)]：NG 分析記錄當下的數據"""
        with self.lock:
            out = []
            for t, v in zip(self.cc.tags, self.values):
                txt = format_value(t, v)
                if t["type"] == "bit" and txt != "":
                    txt = "ON" if txt == "1" else "OFF"
                out.append((t["name"], t["device"], txt))
            return out

    # ---- 事件
    def event(self, msg, cat="操作"):
        now = datetime.datetime.now()
        with self.ev_lock:
            self.event_seq += 1
            self.events.append({"seq": self.event_seq, "time": now.strftime("%Y-%m-%d %H:%M:%S"), "msg": msg, "cat": cat})
        if msg.startswith("AOI 照片超過容量上限，自動刪除") and getattr(self, "notifier", None):
            self.notifier.fire("aoi_delete", msg)
        if self.log:
            try:
                self.log.info(msg)
            except Exception:  # noqa
                pass

    # ---- 連線
    def set_connected(self, on, remember=True):
        with self.lock:
            self.want_connected = bool(on)
            self.manual_conn = bool(on and remember)
            self.state = "連線中" if on else "離線"
            if on:
                self.last_error = ""
            self._pool_apply()
        if remember:
            try:
                self.set_ui_option("plc_on", bool(on))
            except Exception:  # noqa
                pass
        self.event("機台連線：切換為連線" if on else "機台連線：切換為離線", "連線")

    def _pool_apply(self):
        """把 PLC 清單、批次讀取計畫套到每台 PLC 的執行緒"""
        self.pool.configure(active_plcs(self.cfg), self.cc.plan, int(self.cfg["plc"].get("poll_ms", 1000)),
                            int(self.cfg["plc"].get("timeout_ms", 1000)), self.want_connected, self.manual_conn)

    def plc_status(self):
        st = self.pool.status()
        used = [x for x in st if x["state"] != "不使用" and not (self.want_connected and x["state"] == "離線")]   # 沒勾自動連線的不算斷線
        bad = [x["name"] for x in used if x["state"] != "已連線"]
        return {"list": st, "ok": bool(used) and not bad, "bad": bad}

    def plc_retry(self):
        self.pool.retry_all()
        self.event("機台連線：立即重試", "連線")

    def _close_client(self):
        pass

    # ---- 寫 PLC（經由那台 PLC 的執行緒）
    def _write_bit(self, p, on):
        if p is None:
            raise ValueError("沒有設定軟元件")
        if p.get("readonly"):
            raise ValueError("%s 是只讀的，不能寫" % p["device"])
        if not self.pool.write(p["plc"], "bits", p["space"], p["addr"], [1 if on else 0]):
            raise ValueError("PLC「%s」沒有連線，無法寫入 %s" % (p.get("plc_name", p["plc"]), p["device"]))

    def _write_value(self, p, raw):
        if p is None:
            raise ValueError("沒有設定軟元件")
        regs = encode_value(p["type"], raw, p.get("wo", "low_first"))
        if not self.pool.write(p["plc"], "words", p["space"], p["addr"], regs):
            raise ValueError("PLC「%s」沒有連線，無法寫入 %s" % (p.get("plc_name", p["plc"]), p["device"]))

    # ---- 畫面的按鈕（v4.3：開始／停止採集只在軟體，不寫 PLC）
    def _queue(self, op):
        if not self.want_connected:
            self.event("機台離線中，無法寫入 PLC")
            return False
        self.ops.put(op)
        return True

    def press_toggle(self, key):
        """開始／停止採集：軟體採集，不寫 PLC"""
        with self.lock:
            if key == "start_btn":
                self._start_collect("按下開始採集")
            else:
                self._request_stop("按下停止採集")
        return True

    def press_aoi(self, key):
        """開始檢查／停止檢查：寫 ON。M1、M2 由 PLC 程式自己關（BeltSeat「整張拍完才停止」）"""
        return self._queue(("aoi_set", key))

    def _do_op(self, op):
        cc = self.cc
        kind = op[0]
        if kind == "aoi_set":
            p = cc.aoi[op[1]]
            self._write_bit(p, True)
            label = {"start_btn": "開始檢查", "stop_btn": "停止檢查"}.get(op[1], op[1])
            self.event("%s：%s ON" % (label, p["device"]))
            if op[1] == "start_btn":
                self.aoi.clear_display("開始檢查")
        elif kind == "rj_bit":
            p = cc.reject_out.get(op[1])
            if p is None:
                return
            self._write_bit(p, op[2])
            label = {"out_reject": "剔除這一捆", "out_alarm": "警報輸出", "out_stop": "停機要求"}[op[1]]
            self.event("%s：%s %s" % (label, p["device"], "ON" if op[2] else "OFF"), "AOI")
        elif kind == "pt_bit":      # 一般寫位元（機台異常復歸、拍照時機等）
            self._write_bit(op[1], op[2])
            if op[3]:
                self.event(op[3], op[4] if len(op) > 4 else "操作")
        elif kind == "pt_val":      # 一般寫數值
            self._write_value(op[1], op[2])
            if op[3]:
                self.event(op[3], op[4] if len(op) > 4 else "設定")
        elif kind == "speed_set":
            p = cc.speed_set
            if p is None:
                raise ValueError("沒有設定「設定車速軟元件」")
            self._write_value(p, op[2])
            self.event("設定車速寫入 %s = %s（%s）" % (p["device"], op[2], "%.*f" % (p["decimals"], op[1])), "設定")

    # ---- 主迴圈：每個取樣週期收各台 PLC 的最新資料、處理、記錄
    def _run(self):
        self.data = {}
        while self.running:
            t0 = time.monotonic()
            with self.lock:
                cc = self.cc
                poll_s = int(self.cfg["plc"].get("poll_ms", 1000)) / 1000.0
            if self.timed:
                due = [x for x in self.timed if x[0] <= t0]
                self.timed = [x for x in self.timed if x[0] > t0]
                for _, op in due:
                    self.ops.put(op)
            self.data = self.pool.data() if self.want_connected else {}
            while True:
                try:
                    op = self.ops.get_nowait()
                except queue.Empty:
                    break
                try:
                    with self.lock:
                        self._do_op(op)
                except ValueError as e:
                    self.event("寫入失敗：%s" % e)
            now = datetime.datetime.now()
            st = self.plc_status()
            with self.lock:
                if not self.want_connected:
                    self.state = "離線"
                elif st["ok"]:
                    self.state = "已連線"
                    self.last_error = ""
                else:
                    self.state = "連線失敗" if st["bad"] else "連線中"
                    self.last_error = ("斷線：" + "、".join(st["bad"])) if st["bad"] else ""
                if cc is self.cc:
                    try:
                        self._process(cc, self.data, now)
                    except Exception as ex:  # noqa  一次處理出錯不能讓採集整個停掉
                        self._process_failed(ex)
                dt = (time.monotonic() - t0) * 1000.0
                self.cycle_ms = dt
                self.cycle_avg = dt if self.poll_count == 0 else self.cycle_avg * 0.9 + dt * 0.1
                self.cycle_max = max(self.cycle_max, dt)
                self.poll_count += 1
                self.last_read_time = now
            rest = poll_s - (time.monotonic() - t0)
            end = time.monotonic() + max(0.0, rest)
            while self.running and time.monotonic() < end:
                if not self.ops.empty():
                    break
                time.sleep(min(0.05, max(0.0, end - time.monotonic())))

    def _process_failed(self, ex):
        msg = "%s：%s" % (type(ex).__name__, ex)
        last = getattr(self, "_proc_err", ("", 0.0))
        if msg != last[0] or time.monotonic() - last[1] > 60:      # 同一個錯誤一分鐘只記一次
            self._proc_err = (msg, time.monotonic())
            self.event("資料處理出錯，這一次略過，採集繼續：%s" % msg, "異常")

    def _process(self, cc, data, now):
        wo = cc.word_order
        vals = [decode_point(t, data) for t in cc.tags]
        self.values = vals
        self.io_state = {k: (None if decode_point(p, data) is None else bool(decode_point(p, data))) for k, p in cc.io.items()}
        self.chart_live = value_of(cc.chart, decode_point(cc.chart, data)) if cc.chart else None
        self.speed_set_val = value_of(cc.speed_set, decode_point(cc.speed_set, data)) if cc.speed_set else None
        if self.collecting:
            self._record(cc, vals, now)
        # AOI
        a = {k: bool(decode_point(p, data)) if decode_point(p, data) is not None else None for k, p in cc.aoi.items()}
        self.aoi_io = a
        # 資料夾跟著檢測啟動（M1）：OFF→ON 開新的；ON→OFF 等最後一張判定到齊再結束
        run = a.get("start_btn")
        if run is not None:
            if self.run_prev is False and run:
                self.end_at = None
                self.aoi.start_batch("檢測啟動 %s ON" % cc.aoi["start_btn"]["device"], now=now)
            elif self.run_prev and not run:
                self.end_at = time.monotonic() + STOP_DELAY_S
            self.run_prev = run
        # 機台異常（那台沒讀到就不動）
        if cc.alarm_src:
            self.malarm.feed(cc.alarm_src, data, now, {p["id"]: p["name"] for p in self.cfg.get("plcs", [])})
        auto_reason = self.malarm.stop_reason()[0]
        if self.feature("downtime"):
            self.downtime.feed(self.chart_live, self.collecting, now, self.orders.current(), auto_reason=auto_reason)
            # 班別停機時間（計畫停機另外算）
            dsn = self.downtime.cur
            if dsn is not None and self._last_proc is not None:
                dt = max(0.0, min(10.0, (now - self._last_proc).total_seconds()))
                self._count_stop(dsn, now, dt)
        self._last_proc = now
        # 糊箱機捆數
        ri = cc.reject_in
        if ri:
            g = {k: decode_point(ri.get(k), data) for k in ("size_dev", "in_dev", "total_dev", "eject_dev")}
            self.bundle_raw = {"bundle": g["total_dev"], "in": g["in_dev"], "size": g["size_dev"]}
            if self.feature("reject") and (g["in_dev"] is not None or g["total_dev"] is not None):
                self.rejector.on_glue(g["size_dev"], g["in_dev"], g["total_dev"], g["eject_dev"])
        # 拍照時機：學到的紙距；跟算出來的差 >5% 提醒一次
        lp = cc.timing.get("learned")
        if lp:
            lv = value_of(lp, decode_point(lp, data))
            if lv:
                self.timing_learned = lv
                ri2 = self.road_info()
                if ri2["pitch"] and ri2["src"] != "learned":
                    diff = abs(lv - ri2["pitch"]) / ri2["pitch"]
                    key = "%.0f/%.0f" % (lv, ri2["pitch"])
                    if diff > 0.05 and self._pitch_warned != key:
                        self._pitch_warned = key
                        self.event("AOI 量到的紙距 %.1f mm 跟算出來的 %.1f mm（紙幅＋紙間隙）差 %.0f%%，請確認版號的紙幅" %
                                   (lv, ri2["pitch"], diff * 100), "警告")
        self._flap_tick(cc, data)
        self.aoi.mapped = cc.shotlog is not None
        if cc.shotlog is not None:
            self._on_shotlog(cc, now)
        elif cc.sheet is not None:
            raw = decode_point(cc.sheet, data)
            self.sheet_raw = int(raw) if raw is not None else None
            if self.sheet_raw is not None:
                bits = 32 if cc.sheet["nregs"] == 2 else 16
                self.aoi.on_sheet_count(self.sheet_raw % (1 << bits), now, bits, since=self.last_read_time)
        if self.end_at is not None and time.monotonic() >= self.end_at:
            self.end_at = None
            self.aoi.end_batch("檢測停止 %s OFF" % cc.aoi["start_btn"]["device"], now=now)

    # ---- 記錄（軟體採集）
    def _start_collect(self, reason):
        """開始採集：清空上一次的曲線，從下一個取樣開始記錄、開新檔"""
        if self.rec_fp is not None:
            self._finish_file("開始新的採集前，先存檔上一個檔案")
        if self.collecting:
            return
        self.collecting = True
        self.stop_deadline = None
        self.chart_points = []
        self.chart_t0 = None
        self.chart_session += 1
        self.chart_active = True
        self.chart_point_cfg = dict(self.cc.chart)
        self.event("%s → 開始採集（每 %d ms 取樣一次）" % (reason, int(self.cfg["plc"].get("poll_ms", 1000))), "記錄")

    def _request_stop(self, reason):
        """停止採集：馬上存檔"""
        if not self.collecting:
            self.event("%s，但目前不在採集中" % reason, "記錄")
            return
        self._finish_file(reason)

    def _check_stop_timeout(self):
        pass

    def wheel(self):
        """算車速用的 (名稱, 一張紙多長 mm)。單機：用 AOI 光電自己量的紙距；還沒量到才先用印刷輪圓周"""
        if self.cc.solo and self.timing_learned:
            return "光電量的紙距", float(self.timing_learned)
        sp = self.cfg.get("speed", {})
        name = str(sp.get("wheel", ""))
        return name, self.cc.wheels.get(name)

    def pcs(self, line):
        _, circ = self.wheel()
        if line is None or not circ:
            return None
        return float(line) * 1000.0 / circ

    def _open_file(self, cc, now):
        folder = self.output_dir()
        os.makedirs(folder, exist_ok=True)
        od = self.orders.current()
        parts = [od["customer"], od["factory"], od["version"], self.cfg["file"]["prefix"]]
        parts = [sanitize_prefix(x) for x in parts if str(x or "").strip()]
        base = "_".join(parts + [now.strftime("%Y%m%d_%H%M%S")])
        name = base + ".csv"
        n = 2
        while os.path.exists(os.path.join(folder, name)):
            name = "%s_%d.csv" % (base, n)
            n += 1
        fp = open(os.path.join(folder, name), "w", encoding="utf-8-sig", newline="")
        w = csv.writer(fp)
        # 其他點位：線速度（曲線軟元件）已經是固定欄位，不重複
        line_key = (cc.chart["plc"], cc.chart["device"], cc.chart["type"])
        self.rec_tags = [t for t in cc.tags if (t["plc"], t["device"], t["type"]) != line_key]
        self.rec_order = od
        w.writerow(["時間", "客戶", "廠", "版號", "印刷輪", "設定車速(m/min)", "實際車速(Pcs/min)", "線速度(m/min)"] +
                   ["%s(%s)" % (t["name"], t["device"]) for t in self.rec_tags])
        fp.flush()
        self.rec_fp, self.rec_writer, self.rec_name, self.rec_rows = fp, w, name, 0
        self.event("建立新檔案：%s" % name, "記錄")

    def _count_stop(self, rec, now, dt):
        """停機秒數算進班別：從車速變 0 那一刻算（跟停機紀錄一樣），不是等判斷秒數過了才開始。
        原因是後來才選的，選了計畫停機就把前面的也算計畫停機"""
        c = self.stop_cnt
        if c[2] is not rec:
            c[0], c[1], c[2] = 0.0, 0.0, rec
            dt = float(rec["secs"])
            try:                      # 這一班還沒開始以前的不算
                since = datetime.datetime.strptime(self.shifts.st["since"], "%Y-%m-%d %H:%M:%S")
                dt = max(0.0, min(dt, (now - since).total_seconds()))
            except (TypeError, ValueError):
                pass
        if self.shifts.st["since"] != getattr(self, "_stop_shift", None):       # 停機中換班：前一班算的留在前一班
            self._stop_shift = self.shifts.st["since"]
            c[0] = c[1] = 0.0
        c[0] += dt
        planned = rec.get("reason") in ((self.cfg.get("oee") or {}).get("planned") or [])
        want = c[0] if planned else 0.0
        self.shifts.add(now, stop_s=dt, plan_stop_s=want - c[1])
        c[1] = want

    def _record(self, cc, vals, now):
        try:
            if self.rec_fp is None:
                self._open_file(cc, now)
            cur = {(t["plc"], t["device"], t["type"]): format_value(t, v) for t, v in zip(cc.tags, vals)}
            line = self.chart_live
            pcs = self.pcs(line)
            wname, _ = self.wheel()
            ss = self.speed_set_val
            row = [now.strftime("%Y-%m-%d %H:%M:%S"), self.rec_order["customer"], self.rec_order["factory"], self.rec_order["version"], wname,
                   "" if ss is None or cc.speed_set is None else "%.*f" % (cc.speed_set["decimals"], ss),
                   "" if pcs is None else "%.*f" % (cc.chart["decimals"], pcs),
                   "" if line is None else "%.*f" % (cc.chart["decimals"], line)]
            row += [cur.get((t["plc"], t["device"], t["type"]), "") for t in self.rec_tags]
            self.rec_writer.writerow(row)
            self.rec_fp.flush()
            try:
                os.fsync(self.rec_fp.fileno())
            except OSError:
                pass
            self.rec_rows += 1
            self.trigger_count += 1
            if line is not None:
                if self.chart_t0 is None:
                    self.chart_t0 = now
                self.chart_points.append(((now - self.chart_t0).total_seconds(), line))
        except OSError as e:
            self.event("寫入檔案失敗：%s（檔案是否被 Excel 開啟中？）" % e, "異常")

    def _finish_file(self, reason, cat="記錄"):
        """存檔並結束採集中狀態；曲線和速度陣列保留到下次開始"""
        was = self.collecting
        self.collecting = False
        self.stop_deadline = None
        self.chart_active = False
        if self.rec_fp is None:
            self.event("%s → 已停止採集（沒有記錄任何一筆，不產生檔案）" % reason if was else
                       "%s，但目前沒有記錄中的檔案" % reason, cat)
            return
        try:
            self.rec_fp.close()
        except OSError:
            pass
        self.last_saved = {"name": self.rec_name, "rows": self.rec_rows,
                           "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        self.event("%s → 已存檔 %s（共 %d 筆）" % (reason, self.rec_name, self.rec_rows), cat)
        self.rec_fp = self.rec_writer = self.rec_name = self.rec_tags = None
        self.rec_rows = 0

    def order_op(self, op, d):
        """客戶與版號（版號屬於客戶）：採集中不能切換、不能刪目前用的（記錄中的檔名、每一列的客戶版號不會變）"""
        ob = self.orders
        cid = str(d.get("cid", ""))
        with self.lock:
            busy = self.collecting or self.rec_fp is not None
        if op in ("select_customer", "select_version", "quick") and busy:
            raise orders_mod.OrderError("採集中不能切換客戶或版號，請先停止採集")
        fid = str(d.get("fid", ""))
        if op in ("select_factory",) and busy:
            raise orders_mod.OrderError("採集中不能切換客戶或版號，請先停止採集")
        if op == "select_customer":
            ob.select_customer(cid)
        elif op == "select_factory":
            ob.select_factory(fid)
        elif op == "select_version":
            ob.select_version(d.get("name", ""))
        elif op == "quick":
            if not str(d.get("customer", "")).strip():
                raise orders_mod.OrderError("請填客戶（版號屬於客戶的廠）")
            ob.quick(d.get("customer", ""), d.get("factory", ""), d.get("version", ""), d.get("vnote", ""), d.get("paper"))
        elif op == "add_customer":
            ob.add_customer(d.get("name", ""), d.get("note", ""))
        elif op == "edit_customer":
            ob.edit_customer(cid, d.get("name", ""), d.get("note", ""))
        elif op == "delete_customer":
            ob.delete_customer(cid)
        elif op == "add_factory":
            ob.add_factory(cid, d.get("name", ""))
        elif op == "edit_factory":
            ob.edit_factory(fid, d.get("name", ""))
        elif op == "delete_factory":
            if busy and ob.current()["fid"] == fid:
                raise orders_mod.OrderError("採集中不能刪除目前用的廠，請先停止採集")
            ob.delete_factory(fid)
        elif op == "add_version":
            ob.add_version(fid, d.get("name", ""), d.get("note", ""), d.get("paper"))
        elif op == "edit_version":
            ob.edit_version(fid, d.get("old", ""), d.get("name", ""), d.get("note", ""), d.get("paper"))
        elif op == "delete_version":
            if busy and ob.is_current_version(fid, d.get("name", "")):
                raise orders_mod.OrderError("採集中不能刪除目前用的版號，請先停止採集")
            ob.delete_version(fid, d.get("name", ""))
        else:
            raise orders_mod.OrderError("未知的操作")

    # ---- 配方
    def _busy(self):
        with self.lock:
            return self.collecting or self.rec_fp is not None

    def recipe_read_iv4(self):
        """從 IV4 讀目前程式能讀的設定，加上軟體這邊的設定車速、剔除與警報，當成配方草稿"""
        b = self.iv4.call(iv4_mod.backup_current, timeout=60.0)
        with self.lock:
            sp = self.speed_set_val
            rj = json.loads(json.dumps(self.cfg.get("reject", {})))
            tm = self._timing_values() if (self.cfg.get("timing") or {}).get("recipe", True) else {}
        return {"program": b["program"], "program_name": b.get("name", ""),
                "tools": [{"tool": t["tool"], "lower": t["lower"], "upper": t["upper"]} for t in b["tools"]],
                "ocr": dict(b.get("ocr") or {}), "speed_set": sp, "reject": rj, "timing": tm}

    def _timing_values(self):
        """設定頁目前的拍照時機數值（只有要寫進 PLC 的項目）"""
        items = (self.cfg.get("timing") or {}).get("items") or {}
        out = {}
        for key, _, _, rw, _, _, _ in TIMING_ITEMS:
            v = (items.get(key) or {}).get("value")
            if rw == "write" and key != "flap_len" and v not in (None, ""):
                out[key] = float(v)
        return out

    @staticmethod
    def _timing_label(k):
        for key, label, *_ in TIMING_ITEMS:
            if key == k:
                return "拍照時機：" + label
        return "拍照時機：" + k

    @staticmethod
    def _rj_text(r):
        if not r:
            return "（不改）"
        return "連續 NG %s 張、%s 張內 NG 率 %s%%" % (r.get("consec_ng", "-"),
                                                       r.get("rate_n", "-"), r.get("rate_pct", "-"))

    def recipe_diff(self, old, new):
        """兩份配方的差異（儲存前給人看）：[{item, old, new}]"""
        old = old or {"program": None, "tools": [], "ocr": {}, "speed_set": None, "reject": None}
        new = orders_mod.clean_recipe(new)
        out = []
        f = lambda v: "（不改）" if v is None else str(v)
        if old.get("program") != new["program"]:
            out.append({"item": "IV4 程式", "old": "（不改）" if old.get("program") is None else "P%03d" % old["program"],
                        "new": "（不改）" if new["program"] is None else "P%03d" % new["program"]})
        ot = {t["tool"]: t for t in old.get("tools") or []}
        nt = {t["tool"]: t for t in new["tools"]}
        for n in sorted(set(ot) | set(nt)):
            for k, lab in (("lower", "下限"), ("upper", "上限")):
                a, b = (ot.get(n) or {}).get(k), (nt.get(n) or {}).get(k)
                if a != b:
                    out.append({"item": "工具 %02d %s" % (n, lab), "old": f(a), "new": f(b)})
        oo, no = old.get("ocr") or {}, new["ocr"]
        for k in sorted(set(oo) | set(no)):
            if oo.get(k) != no.get(k):
                out.append({"item": "工具 %s 基準文字" % k, "old": f(oo.get(k)), "new": f(no.get(k))})
        if old.get("speed_set") != new["speed_set"]:
            out.append({"item": "設定車速", "old": f(old.get("speed_set")), "new": f(new["speed_set"])})
        if (old.get("reject") or None) != (new["reject"] or None):
            out.append({"item": "剔除與警報", "old": self._rj_text(old.get("reject")), "new": self._rj_text(new["reject"])})
        ot, nt2 = old.get("timing") or {}, new.get("timing") or {}
        for k in sorted(set(ot) | set(nt2)):
            if ot.get(k) != nt2.get(k):
                out.append({"item": self._timing_label(k), "old": f(ot.get(k)), "new": f(nt2.get(k))})
        return out

    def recipe_save(self, cid, ver, recipe, who=""):
        old = self.orders.get_recipe(cid, ver)
        diff = self.recipe_diff(old, recipe)
        r = self.orders.set_recipe(cid, ver, recipe, who, copied_from=(old or {}).get("copied_from", ""))
        self.event("儲存配方：%s（%s）%s" % (self.orders.label(cid, ver), "%d 項改變" % len(diff) if diff else "沒有改變",
                                       "，" + who if who else ""), "設定")
        return r, diff

    def recipe_copy(self, src_cid, src_ver, dst_cid, dst_ver, who="", overwrite=False):
        src = self.orders.get_recipe(src_cid, src_ver)
        if not src:
            raise orders_mod.OrderError("來源版號沒有配方")
        if src_cid == dst_cid and str(src_ver).strip().lower() == str(dst_ver).strip().lower():
            raise orders_mod.OrderError("來源和目標是同一個版號")
        if self.orders.get_recipe(dst_cid, dst_ver) and not overwrite:
            raise orders_mod.OrderError("目標版號已經有配方，要覆蓋請勾選「覆蓋」")
        frm = self.orders.label(src_cid, src_ver)
        r = self.orders.set_recipe(dst_cid, dst_ver, src, who, copied_from=frm)
        self.event("複製配方：%s → %s%s" % (frm, self.orders.label(dst_cid, dst_ver), "，" + who if who else ""), "設定")
        return r

    def recipe_plan(self, cid, ver):
        """套用前：配方和 IV4／軟體目前值的差異。程式不同時，界定值要切換後才讀得到"""
        r = self.orders.get_recipe(cid, ver)
        if not r:
            return {"has": False, "rows": []}
        rows = []
        cur_prog, cur = None, None
        try:
            cur = self.iv4.call(iv4_mod.backup_current, timeout=60.0)
            cur_prog = cur["program"]
        except Exception as e:  # noqa
            rows.append({"item": "IV4", "old": "讀不到（%s）" % e, "new": "套用時再試", "warn": True})
        same = r.get("program") is None or cur_prog == r.get("program")
        if r.get("program") is not None and not same:
            rows.append({"item": "IV4 程式", "old": "-" if cur_prog is None else "P%03d" % cur_prog, "new": "P%03d" % r["program"]})
        ct = {t["tool"]: t for t in (cur or {}).get("tools", [])} if same and cur else {}
        for t in r.get("tools") or []:
            for k, lab in (("lower", "下限"), ("upper", "上限")):
                if t.get(k) is None:
                    continue
                if not same or cur is None:
                    rows.append({"item": "工具 %02d %s" % (t["tool"], lab), "old": "切換程式後讀取", "new": str(t[k])})
                elif t["tool"] not in ct:
                    rows.append({"item": "工具 %02d %s" % (t["tool"], lab), "old": "IV4 上沒有這個工具", "new": str(t[k]), "warn": True})
                elif ct[t["tool"]].get(k) != t[k]:
                    rows.append({"item": "工具 %02d %s" % (t["tool"], lab), "old": str(ct[t["tool"]].get(k)), "new": str(t[k])})
        co = (cur or {}).get("ocr", {}) if same else {}
        for k, v in sorted((r.get("ocr") or {}).items()):
            if not same or cur is None:
                rows.append({"item": "工具 %s 基準文字" % k, "old": "切換程式後讀取", "new": v})
            elif co.get(k) != v:
                rows.append({"item": "工具 %s 基準文字" % k, "old": co.get(k, "（不是 OCR 工具）"), "new": v, "warn": k not in co})
        with self.lock:
            sp, spdev = self.speed_set_val, self.cc.speed_set
            rj = self.cfg.get("reject", {})
        if r.get("speed_set") is not None:
            if spdev is None:
                rows.append({"item": "設定車速", "old": "沒有設定車速軟元件", "new": str(r["speed_set"]), "warn": True})
            elif sp is None or abs(float(sp) - r["speed_set"]) > 1e-9:
                rows.append({"item": "設定車速", "old": "-" if sp is None else "%.*f" % (spdev["decimals"], sp), "new": str(r["speed_set"])})
        if r.get("reject") and r["reject"] != {k: rj.get(k) for k in r["reject"]}:
            rows.append({"item": "剔除與警報", "old": self._rj_text(rj), "new": self._rj_text(r["reject"])})
        if r.get("timing") and (self.cfg.get("timing") or {}).get("recipe", True):
            cur_t = self._timing_values()
            for k, v in sorted(r["timing"].items()):
                if k == "paper_len":      # v4.4.0 不用紙長了（舊配方可能還有）
                    continue
                if cur_t.get(k) is None or abs(cur_t[k] - v) > 1e-9:
                    rows.append({"item": self._timing_label(k), "old": "-" if cur_t.get(k) is None else str(cur_t[k]), "new": str(v)})
        return {"has": True, "rows": rows, "program": r.get("program")}

    def recipe_apply(self, cid, ver, who=""):
        """套用配方：只寫不一樣的值，寫完讀回核對；回傳 [{ok, item, msg}]"""
        if self._busy():
            raise orders_mod.OrderError("採集中不能套用配方，請先停止採集")
        r = self.orders.get_recipe(cid, ver)
        if not r:
            raise orders_mod.OrderError("這個版號沒有配方")
        res = []

        def job(c):
            out = []
            if r.get("program") is not None:
                now = iv4_mod._int(c.cmd("PR")[0])
                if now != r["program"]:
                    iv4_mod.switch_program(c, r["program"])
                    back = iv4_mod._int(c.cmd("PR")[0])
                    out.append({"ok": back == r["program"], "item": "IV4 程式",
                                "msg": "P%03d → P%03d" % (now, back) if back == r["program"] else "切換後讀回 P%03d，不是 P%03d" % (back, r["program"])})
                    if back != r["program"]:
                        return out
            for t in r.get("tools") or []:
                for upper, k, lab in ((False, "lower", "下限"), (True, "upper", "上限")):
                    want = t.get(k)
                    if want is None:
                        continue
                    item = "工具 %02d %s" % (t["tool"], lab)
                    try:
                        old = iv4_mod.read_threshold(c, t["tool"], upper)
                    except iv4_mod.Iv4Error:
                        out.append({"ok": False, "item": item, "msg": "IV4 上沒有這個工具"})
                        continue
                    if old == want:
                        continue
                    try:
                        iv4_mod.write_threshold(c, t["tool"], upper, want)
                        back = iv4_mod.read_threshold(c, t["tool"], upper)
                        out.append({"ok": back == want, "item": item,
                                    "msg": "%s → %s" % (old, back) if back == want else "寫入 %s，讀回 %s" % (want, back)})
                    except iv4_mod.Iv4Error as e:
                        out.append({"ok": False, "item": item, "msg": "寫入失敗：%s" % e})
            for k, v in sorted((r.get("ocr") or {}).items()):
                item = "工具 %s 基準文字" % k
                try:
                    old = iv4_mod.read_ocr_text(c, int(k))
                except iv4_mod.Iv4Error:
                    out.append({"ok": False, "item": item, "msg": "這個工具不是學習 OCR 工具"})
                    continue
                if old == v:
                    continue
                try:
                    iv4_mod.write_ocr_text(c, int(k), v)
                    back = iv4_mod.read_ocr_text(c, int(k))
                    out.append({"ok": back == v, "item": item, "msg": "%s → %s" % (old or "（空白）", back) if back == v else "寫入 %s，讀回 %s" % (v, back)})
                except iv4_mod.Iv4Error as e:
                    out.append({"ok": False, "item": item, "msg": "寫入失敗：%s" % e})
            return out

        if r.get("program") is not None or r.get("tools") or r.get("ocr"):
            try:
                res += self.iv4.call(job, timeout=120.0)
            except Exception as e:  # noqa
                res.append({"ok": False, "item": "IV4", "msg": str(e)})
        if r.get("speed_set") is not None:
            with self.lock:
                p = self.cc.speed_set
                sp = self.speed_set_val
            if p is None:
                res.append({"ok": False, "item": "設定車速", "msg": "沒有設定「設定車速軟元件」"})
            elif sp is None or abs(float(sp) - r["speed_set"]) > 1e-9:
                raw = timer_raw(p, r["speed_set"])
                try:
                    encode_value(p["type"], raw, self.cc.word_order)
                    ok = self._queue(("speed_set", r["speed_set"], raw))
                    res.append({"ok": ok, "item": "設定車速", "msg": ("%s → %s（PLC 下次讀取時核對）" % ("-" if sp is None else sp, r["speed_set"])) if ok else "尚未連線到 PLC"})
                except ValueError as e:
                    res.append({"ok": False, "item": "設定車速", "msg": str(e)})
        if r.get("reject"):
            with self.lock:
                cur = dict(self.cfg.get("reject", {}))
            if r["reject"] != {k: cur.get(k) for k in r["reject"]}:
                new = json.loads(json.dumps(self.cfg))
                new["reject"] = dict(cur, **r["reject"])
                try:
                    self.apply_config(new, quiet=True)
                    res.append({"ok": True, "item": "剔除與警報", "msg": "%s → %s" % (self._rj_text(cur), self._rj_text(new["reject"]))})
                except Exception as e:  # noqa
                    res.append({"ok": False, "item": "剔除與警報", "msg": str(e)})
        if r.get("timing") and (self.cfg.get("timing") or {}).get("recipe", True):
            cur_t = self._timing_values()
            chg = {k: v for k, v in r["timing"].items() if k in cur_t and (cur_t[k] is None or abs(cur_t[k] - v) > 1e-9)}
            if chg:
                new = json.loads(json.dumps(self.cfg))
                its = new.setdefault("timing", default_timing()).setdefault("items", {})
                for k, v in chg.items():
                    if k in its:
                        its[k]["value"] = v
                try:
                    self.apply_config(new, quiet=True)
                    for w in self.timing_write(who):
                        res.append({"ok": w["ok"], "item": "拍照時機：" + w["item"],
                                    "msg": ("寫入 PLC %s" % w["value"]) if w["ok"] else w.get("error", "寫入失敗")})
                except Exception as e:  # noqa
                    res.append({"ok": False, "item": "拍照時機", "msg": str(e)})
        bad = [x for x in res if not x["ok"]]
        self.event("套用配方：%s，%d 項改變%s%s" % (self.orders.label(cid, ver), len(res) - len(bad),
                                             "，%d 項失敗（%s）" % (len(bad), "、".join(x["item"] for x in bad)) if bad else "",
                                             "，" + who if who else ""), "異常" if bad else "設定")
        return res

    def manual_finish(self):
        with self.lock:
            self._finish_file("手動存檔")


    def shutdown(self):
        self.running = False
        with self.lock:
            if self.rec_fp is not None:
                self._finish_file("程式關閉")
        try:
            self.downtime.close()
        except Exception as e:  # noqa
            self.event("停機紀錄存檔失敗：%s" % e, "異常")
        self.pool.shutdown()
        try:
            self.aoi.shutdown()
            self.iv4.shutdown()
            if self.ftp is not None:
                self.ftp.stop()
            self.sheet_log.flush()
            self.bundle_log.flush()
        except Exception:  # noqa
            pass

    # ---- 給畫面的快照
    def snapshot(self, since_event=0):
        with self.lock:
            cc = self.cc
            pts = self.chart_points
            cur = pts[-1][1] if pts else None
            last = pts[-2][1] if len(pts) >= 2 else None
            return {
                "want_connected": self.want_connected, "state": self.state, "last_error": self.last_error,
                "connected": self.state == "已連線",
                "plc": dict(self.cfg["plc"]), "plcs": self.plc_status(),
                "io": dict(self.io_state),
                "values": [format_value(t, v) for t, v in zip(cc.tags, self.values)],
                "config_version": self.config_version,
                "chart": {"session": self.chart_session, "points": list(pts), "active": self.chart_active,
                          "t0": self.chart_t0.strftime("%Y-%m-%d %H:%M:%S") if self.chart_t0 else None,
                          "live": self.chart_live, "cur": cur, "last": last,
                          "cfg": dict(self.chart_point_cfg)},
                "cycle_ms": round(self.cycle_ms, 1), "cycle_avg": round(self.cycle_avg, 1),
                "cycle_max": round(self.cycle_max, 1), "poll_count": self.poll_count,
                "recording": {"name": self.rec_name, "rows": self.rec_rows, "collecting": self.collecting,
                              "stopping": self.stop_deadline is not None,
                              "customer": self.rec_order["customer"] if self.rec_fp else "",
                              "factory": self.rec_order["factory"] if self.rec_fp else "",
                              "version": self.rec_order["version"] if self.rec_fp else ""},
                "speed": {"set": self.speed_set_val,
                          "set_dec": cc.speed_set["decimals"] if cc.speed_set else None,
                          "set_dev": cc.speed_set["device"] if cc.speed_set else "",
                          "wheel": self.wheel()[0], "circ": self.wheel()[1],
                          "pcs_live": self.pcs(self.chart_live),
                          "pcs_mode": bool(self.cfg.get("ui", {}).get("speed_pcs", True))},
                "order": dict(self.orders.current(), rev=self.orders.version),
                "last_saved": self.last_saved, "trigger_count": self.trigger_count,
                "events": self._events_since(since_event),
                "aoi_io": dict(self.aoi_io), "sheet_raw": self.sheet_raw,
                "aoi_plc": (cc.aoi.get("start_btn") or {}).get("plc", ""),
                "config_error": self.config_error,
                "extras": self._extras_snapshot(),
            }

    def _extras_snapshot(self):
        f = {k: self.feature(k) for k in auth_mod.FEATURE_KEYS}
        out = {"features": f, "run_mode": self.cfg.get("run_mode"), "skipped": list(self.cc.skipped), "bundle_raw": dict(self.bundle_raw)}
        out["shift"] = self.shifts.snapshot()
        out["oee_std"] = float((self.cfg.get("oee") or {}).get("std_speed", 360))
        out["oee_planned"] = list((self.cfg.get("oee") or {}).get("planned") or [])
        out["day_reset"] = (self.cfg.get("shift") or {}).get("day_reset", "00:00")
        ma = self.malarm.snapshot()
        out["malarm"] = {"count": len(ma["active"]), "active": ma["active"][:20], "reset": ma["reset"]}
        out["flap"] = self.flap.snapshot()
        out["ptime"] = max(self.ptimes) if self.ptimes else None
        out["road"] = self.road_info()
        if f["reject"] or f.get("position"):
            out["reject"] = self.rejector.snapshot(road=out["road"])
        if f["downtime"]:
            out["downtime"] = self.downtime.snapshot()
        if f["notify"]:
            out["notify"] = self.notifier.snapshot()
        out["last_report"] = os.path.basename(self.last_report) if self.last_report else ""
        return out

    def _events_since(self, since):
        with self.ev_lock:
            return [e for e in self.events if e["seq"] > since]

    def tag_meta(self):
        with self.lock:
            return {"config_version": self.config_version,
                    "tags": [{"device": t["device"], "key": plcnet.join_dev(t["plc"], t["device"]), "name": t["name"], "type": t["type"]} for t in self.cc.tags]}

    def tag_rows(self):
        with self.lock:
            return [(t["device"], t["name"]) for t in self.cc.tags]

    def list_files(self):
        folder = self.output_dir()
        out = []
        if os.path.isdir(folder):
            for n in os.listdir(folder):
                p = os.path.join(folder, n)
                if n.lower().endswith(".csv") and os.path.isfile(p):
                    st = os.stat(p)
                    out.append({"name": n, "size": st.st_size, "mtime": st.st_mtime,
                                "mtime_text": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                                "recording": n == self.rec_name})
        out.sort(key=lambda x: x["mtime"], reverse=True)
        return out

    def safe_file_path(self, name):
        name = os.path.basename(str(name))
        if not name.lower().endswith(".csv"):
            return None
        p = os.path.join(self.output_dir(), name)
        return p if os.path.isfile(p) else None

    def read_file(self, name, max_rows=2000):
        p = self.safe_file_path(name)
        if not p:
            return None
        with self.lock:
            with open(p, "rb") as f:
                raw = f.read()
        rows = list(csv.reader(io.StringIO(decode_text(raw))))
        header = rows[0] if rows else []
        body = rows[1:]
        return {"name": os.path.basename(p), "header": header, "rows": body[-max_rows:], "total": len(body),
                "truncated": len(body) > max_rows}

    def copy_file_to(self, name, dest):
        p = self.safe_file_path(name)
        if not p:
            raise OSError("找不到檔案 %s" % name)
        with self.lock:
            with open(p, "rb") as f:
                data = f.read()
        with open(dest, "wb") as f:
            f.write(data)


def decode_text(raw):
    for enc in ("utf-8-sig", "cp950", "big5hkscs"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


TYPE_ALIASES = {
    "float32": "float32", "float": "float32", "real": "float32", "單精度浮點數": "float32", "單精度實數": "float32", "浮點數": "float32",
    "int16": "int16", "16位元整數": "int16", "整數": "int16", "word": "int16",
    "uint16": "uint16", "16位元無號整數": "uint16",
    "int32": "int32", "32位元整數": "int32", "dword": "int32",
    "uint32": "uint32", "32位元無號整數": "uint32",
    "bit": "bit", "位元": "bit", "位元 on/off": "bit", "on/off": "bit",
}


TAG_COLS = ["對象", "軟元件", "名稱", "格式", "小數位數"]
TAG_COL_ALIASES = {"對象": "對象", "來源plc": "對象", "plc": "對象", "軟元件": "軟元件", "device": "軟元件",
                   "名稱": "名稱", "中文名稱": "名稱", "格式": "格式", "小數位數": "小數位數"}


def _tag_target(p):
    """點位表「對象」欄顯示的字：AOI、glue、print…（PLC 代號；名稱只差大小寫就用名稱）"""
    return p["name"] if str(p.get("name", "")).lower() == str(p["id"]).lower() else p["id"]


def parse_tags_csv(raw, plcs=None):
    """欄位照標題找，順序可以自己換；沒有「對象」欄的舊檔（glue:D62 寫法）也能讀"""
    plcs = plcs or plcnet.default_plcs()
    ids = {}
    for p in plcs:
        ids.setdefault(str(p.get("name", "")).strip().lower(), p["id"])
    for p in plcs:
        ids[str(p["id"]).lower()] = p["id"]
    text = decode_text(raw)
    rows = list(csv.reader(io.StringIO(text)))
    tags, errors = [], []
    cols = None
    for i, r in enumerate(rows):
        r = [c.strip() for c in r]
        if not any(r):
            continue
        if cols is None:
            head = [TAG_COL_ALIASES.get(c.lower()) for c in r]
            if "軟元件" in head:
                cols = {h: k for k, h in reversed(list(enumerate(head))) if h}
                continue
            first = r[0].lower()     # 沒有標題：第一格是 PLC 代號就當新格式，不然當舊格式
            cols = {h: k for k, h in enumerate(TAG_COLS if first in ids and len(r) > 1 else TAG_COLS[1:])}

        def cell(h):
            k = cols.get(h)
            return r[k] if k is not None and k < len(r) else ""
        old_pid, dev = plcnet.split_dev(cell("軟元件"))
        target = cell("對象") or old_pid or ""
        if not dev:
            errors.append("第 %d 列：沒有軟元件" % (i + 1))
            continue
        pid = ids.get(target.lower()) if target else None
        if target and pid is None:
            errors.append("第 %d 列：找不到對象「%s」（可以填：%s）" % (i + 1, target, "、".join(_tag_target(p) for p in plcs)))
            continue
        typ_txt = cell("格式").lower()
        typ = TYPE_ALIASES.get(typ_txt)
        if typ is None:
            if typ_txt:
                errors.append("第 %d 列：看不懂格式「%s」" % (i + 1, cell("格式")))
                continue
            typ = "float32"
        try:
            dec = int(cell("小數位數")) if cell("小數位數") != "" else (0 if typ == "bit" else 2)
        except ValueError:
            errors.append("第 %d 列：小數位數不是數字" % (i + 1))
            continue
        dev = dev.upper()
        tags.append({"device": dev if pid is None or pid == plcs[0]["id"] else plcnet.join_dev(pid, dev),
                     "name": cell("名稱"), "type": typ, "decimals": dec})
    return tags, errors


def tags_to_csv(tags, plcs=None):
    plcs = plcs or plcnet.default_plcs()
    show = {p["id"]: _tag_target(p) for p in plcs}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(TAG_COLS)
    for t in tags:
        pid, dev = plcnet.split_dev(t["device"])
        pid = pid or plcs[0]["id"]
        w.writerow([show.get(pid, pid), dev, t["name"], t["type"], t.get("decimals", 2)])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")
