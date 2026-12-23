import struct
import sys,os,time,tempfile,threading,glob
sys.path.insert(0,os.environ.get("DAQ4","/home/claude/daq4"))
import core, sim_plc
ok=0
def check(c,msg):
    global ok
    if not c: print("FAIL",msg); sys.exit(1)
    ok+=1; print("  OK",msg)
def wait(fn,t=8):
    end=time.time()+t
    while time.time()<end:
        if fn(): return True
        time.sleep(0.1)
    return False
sim_plc.start("127.0.0.1",15200,15201,15202)
stop=threading.Event()
threading.Thread(target=sim_plc.demo_loop,kwargs={"stop":stop,"sheet_s":0.1},daemon=True).start()
d=tempfile.mkdtemp()
e=core.Engine(os.path.join(d,"config.json"))
cfg=e.get_config()
cfg["plc"]["poll_ms"]=200
cfg["plcs"][0].update(ip="127.0.0.1",port=15200); cfg["plcs"][1].update(ip="127.0.0.1",port=15201)
cfg["aoi"]["folder"]=os.path.join(d,"aoi")
cfg["file"]["folder"]=os.path.join(d,"rec")
cfg["backup"]["time"]="99:99"; cfg["run_mode"]="link"
e.apply_config(cfg)
e.set_connected(True)
check(wait(lambda: e.state=="已連線"),"連上模擬的 AOI、糊箱機")
check(wait(lambda: e.snapshot()["values"][0] not in ("",None)),"讀到線速度 %s"%e.snapshot()["values"])
e.press_aoi("start_btn")
check(wait(lambda: e.aoi.batch is not None),"開始檢查 → 建立 AOI 資料夾")
check(wait(lambda: (e.snapshot()["extras"].get("reject") or {}).get("in") not in (None,0),12),"讀到糊箱機捆內張數")
r=e.snapshot()["extras"]
check(r["road"]["paper"] is None or r["road"]["sheets"] is not None,"路上幾張紙 %s"%r["road"])
sim_plc.AOI.set("M",2014,1)
check(wait(lambda: e.malarm.count()>=1),"機台異常出現 %s"%[x["text"] for x in e.malarm.snapshot()["active"]])
res=e.machine_reset("測試")
check(res and res[0]["ok"],"異常復歸點動 M3")
check(wait(lambda: sim_plc.AOI.get("M",3)==0 and e.malarm.count()==0,5),"復歸後 M3 自動 OFF、異常解除")
r=e.switch_shift(e.shifts.expected(),who="t"); check(r["ok"],"換班")
b=e.backup_now(); check(b["ok"] and os.path.exists(os.path.join(e.backup_dir(),b["name"])),"立即備份")
cfg=e.get_config(); cfg["timing"]["auto"]=False; cfg["timing"]["items"]["pitch"]["value"]=80.0; e.apply_config(cfg)
out=e.timing_write("t")
check(all(x["ok"] for x in out) and wait(lambda: struct.unpack("<f",struct.pack("<HH",sim_plc.AOI.get("D",402)&0xFFFF,sim_plc.AOI.get("D",403)&0xFFFF))[0]==80.0,3),"拍照時機寫到 D402＝80.0（浮點數）")
check(wait(lambda: e.timing_read()["learned"]==953.2),"讀學到的紙距 953.2")
e.press_toggle("start_btn"); time.sleep(1); e.press_toggle("stop_btn")
check(len(glob.glob(os.path.join(d,"rec","*.csv")))==1,"軟體採集存檔")
stop.set(); e.shutdown()
print("全部通過：%d 項"%ok)
