# -*- coding: utf-8 -*-
"""
v4.3 模擬 PLC（沒有實機時測試用）：
  AOI（FX5U）   SLMP／MC 3E，埠 5000（127.0.0.1）
  糊箱機（R04EN） SLMP／MC 3E，埠 5001
  印刷機（MODBUS/TCP），埠 5020（預設「不使用」，要測再打開）
    python sim_plc.py                 自動模擬
    python sim_plc.py --aoi           同時模擬 IV4（8500 埠＋FTP 上傳照片）
軟體設定：連線頁 AOI 的 IP 改 127.0.0.1、埠 5000；糊箱機 127.0.0.1、埠 5001。
模擬內容（對應 v4.4.2 預設軟元件）：
  AOI   D0 線速度（浮點數，約 285 m/min × D420 校正係數）、M4 異常燈
        M1 檢測啟動（軟體寫 ON）、M2 檢測停止（寫 ON → PLC 自己把 M1、M2 關掉）
        檢測中每 0.5 秒一張紙：D1100 起的每張紙紀錄（跟 BeltSeat 一樣，最新的在最前面）
        M400～ AOI 異常、M2000～ 印刷機異常（人機轉傳）；M3 復歸（約 40 秒隨機發生一次）
        D400～D416 拍照時機（軟體寫入，浮點數）、D418 學到的紙距（浮點數 953.2 mm）
  糊箱機 D400 每捆張數 50、D402 目前張數、D404 總捆數、M410 強制排出、D500 異常碼、M100 復歸
"""
import argparse
import math
import random
import struct
import threading
import time

import sim_mc

AOI = sim_mc.Memory("fx5")
GLUE = sim_mc.Memory("iqr")
PRINT = sim_mc.Memory("modbus")
FLAP = {}          # 模擬糊面長度：FLAP["mm"]


def start(host="0.0.0.0", aoi_port=5000, glue_port=5001, print_port=5020):
    return [sim_mc.start_server(AOI, "slmp", aoi_port, host), sim_mc.start_server(GLUE, "slmp", glue_port, host),
            sim_mc.start_server(PRINT, "mbtcp", print_port, host)]


def demo_loop(sender=None, sheet_s=0.5, photos=3, ng_rate=0.03, stop=None):
    a, g = AOI, GLUE
    t0 = time.time()
    speed = 285.0
    inspecting = False
    next_sheet = 0.0
    road = []          # 從 AOI 到糊箱機計數光電路上的紙（約 6 張）
    g.set("D", 400, 50)
    g.set("D", 404, 1)
    a.set_float("D", 418, 953.2)
    a.set_float("D", 420, 1.0)
    a.set_float("D", 412, 20.0)
    trg = 0
    FLAP.setdefault("mm", 350.0)
    next_alarm = time.time() + 40
    alarm_on = None
    while not (stop and stop.is_set()):
        now = time.time()
        t = now - t0
        speed += random.uniform(-2.0, 2.0) + (285 - speed) * 0.05
        gain = struct.unpack("<f", struct.pack("<HH", a.get("D", 420), a.get("D", 421)))[0]
        a.set_float("D", 0, speed * gain)
        a.set_float("D", 100, speed)
        for i in range(1, 6):
            a.set_float("D", 100 + i * 2, 180 + i * 10 + 3 * math.sin(t / 7 + i))
        if a.get("M", 1) and not inspecting:
            inspecting = True
            next_sheet = now + 1.0
        if a.get("M", 2):
            inspecting = False
            a.set("M", 1, 0)
            a.set("M", 2, 0)
        if inspecting and now >= next_sheet:
            next_sheet = now + sheet_s
            ngs = [random.random() < ng_rate for _ in range(photos)]
            no = (a.get("D", 1108) + 1) % 32768
            old = [a.get("D", 1108 + i) for i in range(124)]
            ln = FLAP["mm"] + random.uniform(-1, 1)
            ref, tol = (struct.unpack("<f", struct.pack("<HH", a.get("D", x), a.get("D", x + 1)))[0] for x in (416, 412))
            fg = 0 if ref <= 0 else (1 if ln > ref + tol else (2 if ln < ref - tol else 0))
            a.set_float("D", 300, ln)
            a.write("D", 1108, [no, trg, photos, fg] + old, record=False)
            trg = (trg + photos) % 32768
            a.set("D", 1101, trg)
            a.set("D", 1100, (a.get("D", 1100) + 1) % 32768)
            road.append(1)
            if sender is not None:
                for k, ng in enumerate(ngs):
                    sender.result(ng, "02" if k == 0 else ("04" if k == photos - 1 else "01"))
                threading.Thread(target=_send_sheet, args=(sender, ngs), daemon=True).start()
        # 糊箱機：路上超過 6 張就數一張進捆
        while len(road) > 6:
            road.pop(0)
            n = g.get("D", 402) + 1
            if n >= g.get("D", 400) or random.random() < 0.003:   # 滿捆或偶爾強制排出
                g.set("M", 410, n < g.get("D", 400))
                g.set("D", 402, 0)
                g.set("D", 404, g.get("D", 404) + 1)
                pulse_g = now + 0.5
                threading.Timer(0.5, lambda: g.set("M", 410, 0)).start()
            else:
                g.set("D", 402, n)
        # 機台異常（約 40 秒一次），復歸點 M3（AOI）／M100（糊箱機）ON 就清掉
        if alarm_on is None and now >= next_alarm:
            alarm_on = random.choice([("aoi", 2014), ("aoi", 2031), ("aoi", 402), ("glue", 27), ("glue", 13)])
            if alarm_on[0] == "aoi":
                a.set("M", alarm_on[1], 1)
                a.set("M", 4, 1)
            else:
                g.set("D", 500, alarm_on[1])
        if a.get("M", 3) or a.get("M", 110):
            for k in (402, 2014, 2031):
                a.set("M", k, 0)
            a.set("M", 4, 0)
            if alarm_on and alarm_on[0] == "aoi":
                alarm_on = None
                next_alarm = now + random.uniform(30, 50)
        if g.get("M", 100) or (alarm_on and alarm_on[0] == "glue" and random.random() < 0.002):
            g.set("D", 500, 0)
            if alarm_on and alarm_on[0] == "glue":
                alarm_on = None
                next_alarm = now + random.uniform(30, 50)
        time.sleep(0.02)


def _send_sheet(sender, ngs):
    for ng in ngs:
        if sender.auto() and not ng:
            continue          # 開了自動傳送：FTP 只傳 NG
        sender.send(ng)
        time.sleep(0.05)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aoi-port", type=int, default=5000)
    ap.add_argument("--glue-port", type=int, default=5001)
    ap.add_argument("--print-port", type=int, default=5020)
    ap.add_argument("--no-demo", action="store_true")
    ap.add_argument("--aoi", action="store_true", help="同時模擬 IV4（無協議 Port 8500 + FTP 上傳照片）")
    ap.add_argument("--iv4-port", type=int, default=8500)
    ap.add_argument("--ftp-host", default="127.0.0.1")
    ap.add_argument("--ftp-port", type=int, default=21)
    ap.add_argument("--ftp-user", default="iv4")
    ap.add_argument("--ftp-pass", default="iv4")
    ap.add_argument("--active", action="store_true", help="FTP 用主動模式（預設被動模式）")
    a = ap.parse_args()
    start(aoi_port=a.aoi_port, glue_port=a.glue_port, print_port=a.print_port)
    sender = None
    if a.aoi:
        import sim_iv4
        sim_iv4.start(a.iv4_port)
        sender = sim_iv4.PhotoSender(a.ftp_host, a.ftp_port, a.ftp_user, a.ftp_pass, passive=not a.active)
        print("IV4 模擬器已啟動，無協議 Port %d；照片上傳到 FTP %s:%d" % (a.iv4_port, a.ftp_host, a.ftp_port))
    print("模擬 PLC 已啟動：AOI（FX5U，SLMP）埠 %d、糊箱機（R04EN，SLMP）埠 %d、印刷機（MODBUS/TCP）埠 %d"
          % (a.aoi_port, a.glue_port, a.print_port))
    print("軟體「設定｜連線」：AOI 和糊箱機的 IP 改 127.0.0.1、埠號照上面，按「機台連線」")
    if not a.no_demo:
        demo_loop(sender)
    else:
        while True:
            time.sleep(1)
