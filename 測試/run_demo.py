import sys, os, json, time, threading, tempfile
D = os.environ.get("DAQ4", "/home/claude/daq4")
sys.path.insert(0, D); os.chdir(D)
import core, server, sim_plc, sim_iv4
work = sys.argv[1]; os.makedirs(work, exist_ok=True)
PLC, FTP, IV = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
sim_plc.start("127.0.0.1", PLC, PLC + 1, PLC + 2); sim_iv4.start(IV, "127.0.0.1")
sender = sim_iv4.PhotoSender("127.0.0.1", FTP, "iv4", "iv4", passive=True)
threading.Thread(target=sim_plc.demo_loop, args=(sender, 1.5, 3, float(os.environ.get("NGR", "0.06"))), daemon=True).start()
cp = os.path.join(work, "config.json")
if not os.path.exists(cp):
    cfg = core.default_config()
    cfg["run_mode"] = os.environ.get("MODE", "link")
    cfg["plc"].update(poll_ms=500)
    cfg["plcs"][0].update(ip="127.0.0.1", port=PLC)
    cfg["plcs"][1].update(ip="127.0.0.1", port=PLC + 1)
    cfg["file"]["folder"] = os.path.join(work, "rec")
    cfg["ftp"].update(port=FTP); cfg["iv4"].update(ip="127.0.0.1", port=IV)
    cfg["aoi"]["folder"] = os.path.join(work, "img")
    cfg["tags"] = [{"device": "D100", "name": "上皮帶線速度", "type": "float32", "decimals": 2},
                   {"device": "D102", "name": "下皮帶線速度", "type": "float32", "decimals": 2},
                   {"device": "D104", "name": "溫度1", "type": "float32", "decimals": 2},
                   {"device": "D106", "name": "溫度2", "type": "float32", "decimals": 2},
                   {"device": "D108", "name": "溫度3", "type": "float32", "decimals": 2},
                   {"device": "D110", "name": "模溫", "type": "float32", "decimals": 2},
                   {"device": "D112", "name": "油壓", "type": "float32", "decimals": 2},
                   {"device": "D114", "name": "射出速度", "type": "float32", "decimals": 2},
                   {"device": "D116", "name": "保壓壓力", "type": "float32", "decimals": 2},
                   {"device": "D1108", "name": "紙號", "type": "uint16", "decimals": 0},
                   {"device": "M1", "name": "啟動", "type": "bit", "decimals": 0},
                   {"device": "X0", "name": "安全門", "type": "bit", "decimals": 0}]
    cfg["chart"].update(device="D0", name="上皮帶線速度", decimals=1)
    json.dump(cfg, open(cp, "w", encoding="utf-8"), ensure_ascii=False)
if os.environ.get("SIM_ONLY"):  # 只開模擬 PLC／IV4 和寫設定檔，畫面由 EXE 自己開
    print("SIM READY", flush=True)
    while True:
        time.sleep(1)
E = core.Engine(cp)
httpd, port, app = server.start_server(E, os.path.join(D, "ui"))
print(json.dumps({"port": port, "token": app.local_token}), flush=True)
app.quit_cb = lambda: (E.shutdown(), os._exit(0))
while True:
    time.sleep(1)
