# -*- coding: utf-8 -*-
"""RS-485 MC 協定測試（不用打包整套程式）：讀 D、M，寫 D，把送出／收到的封包用 16 進位印出來。
用法：雙擊同資料夾的「RS485測試.bat」，照提示輸入；或
  python mc_test.py COM3 19200 8-E-1 5 1 0   ← 串列埠 鮑率 資料格式 報文格式(5/4/1) 和校驗(1有/0無) 站號
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
for cand in (os.path.join(HERE, "..", "程式碼", "daq4"), os.path.join(HERE, "daq4")):
    if os.path.isfile(os.path.join(cand, "plcnet.py")):
        sys.path.insert(0, os.path.abspath(cand)); break
import plcnet

def ask(q, d):
    v = input("%s [%s]：" % (q, d)).strip()
    return v or d

def main():
    a = sys.argv[1:]
    if len(a) >= 6:
        com, baud, dfmt, frame, sm, st = a[:6]
    else:
        print("=== MC 協定 RS-485 測試（FX5U 內建 RS-485 埠）===")
        print("GX Works3：模組參數 → 485 序列埠 → 協定格式「MC 協定」，傳文格式、站號、傳送速度、資料長度、同位元、停止位元、和校驗要跟下面一樣，寫入後 PLC 重新上電。\n")
        com = ask("串列埠（裝置管理員看 USB-485 是 COM 幾）", "COM3")
        baud = ask("鮑率 9600/19200/38400/57600/115200", "19200")
        dfmt = ask("資料格式 8-N-1/8-E-1/8-O-1/8-N-2（格式 5 一定要 8 位元）", "8-E-1")
        frame = ask("報文格式 5=二進位 4=ASCII+CRLF 1=ASCII", "5")
        sm = ask("和校驗 1=有 0=無", "1")
        st = ask("站號", "0")
    plc = {"id": "t", "name": "測試", "model": "fx5", "proto": "mc4c", "com": com, "baud": int(baud), "dfmt": dfmt,
           "frame": int(frame), "sum": sm == "1", "station": int(st)}
    errs = plcnet.PlcBook([plc]).check()
    if errs:
        print("設定錯誤：", "；".join(errs)); return
    c, link = plcnet.make_client(plc, 2.0)
    s0, r0 = link.send, link.recv_until
    def send(b):
        print("  送出 →", b.hex(" ").upper()); return s0(b)
    def recv_until(done, maxlen=4096):
        try:
            r = r0(done, maxlen)
        except Exception as e:
            print("  收到 ← （沒有回應／逾時：%s）" % e); raise
        print("  收到 ←", r.hex(" ").upper()); return r
    link.send, link.recv_until = send, recv_until
    try:
        link.open()
    except Exception as e:
        print("打不開 %s：%s（串列埠號碼對嗎？有沒有被別的程式佔用？）" % (com, e)); return
    print("\n1) 讀 D0～D9")
    try:
        print("  結果：", c.read("D", 0, 10))
    except Exception as e:
        print("  失敗：", e)
    print("\n2) 讀 M0～M15")
    try:
        print("  結果：", c.read("M", 0, 16))
    except Exception as e:
        print("  失敗：", e)
    if ask("\n3) 要不要寫 D100＝1234 再讀回來？（會改 PLC 的 D100）y/n", "n").lower() == "y":
        try:
            old = c.read("D", 100, 1)[0]
            c.write_words("D", 100, [1234]); back = c.read("D", 100, 1)[0]
            print("  原本 %d → 寫 1234 → 讀回 %d %s" % (old, back, "成功" if back == 1234 else "不一致"))
            c.write_words("D", 100, [old]); print("  已改回原本的值 %d" % old)
        except Exception as e:
            print("  失敗：", e)
    n, bad, t0 = 0, 0, time.time()
    print("\n4) 連續讀 D0～D9 共 50 次（看穩不穩）")
    for _ in range(50):
        link.send, link.recv_until = s0, r0
        try:
            c.read("D", 0, 10); n += 1
        except Exception:
            bad += 1
    dt = time.time() - t0
    print("  成功 %d、失敗 %d，平均每次 %.0f ms" % (n, bad, dt / 50 * 1000))
    link.close()
    print("\n把這個視窗的內容拍給祥展自動化就可以判斷問題在哪。")

if __name__ == "__main__":
    try:
        main()
    finally:
        if os.name == "nt":
            input("\n按 Enter 關閉")
