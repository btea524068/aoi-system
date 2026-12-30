import sys,os,time,json,tempfile,glob
sys.path.insert(0,os.environ.get("DAQ4","/home/claude/daq4"))
import core, sim_mc, plcnet
ok=0
def check(c,msg):
    global ok
    if not c: print("FAIL",msg); sys.exit(1)
    ok+=1; print("  OK",msg)
def wait(fn,t=5):
    end=time.time()+t
    while time.time()<end:
        if fn(): return True
        time.sleep(0.05)
    return False
d=tempfile.mkdtemp()
ma=sim_mc.Memory("fx5"); sa=sim_mc.start_server(ma,"slmp",15100,"127.0.0.1")
mg=sim_mc.Memory("iqr"); sg=sim_mc.start_server(mg,"slmp",15101,"127.0.0.1")
ma.set_float("D",100,123.4)
mg.write("D",400,[17],record=False)
# 舊 v4.2 設定檔升級
old=core.default_config()
old={"cfg_ver":4,"plc":{"ip":"127.0.0.1","port":502,"unit_id":1,"poll_ms":100,"timeout_ms":1000,"word_order":"low_first"},
     "signals":{"trigger":"M100","stop":"SM1312"},"timer":{"set_device":"D500"},"collect":{"btn_mode":"set"},
     "tags":[{"device":"D100","name":"車速","type":"float32","decimals":1}],
     "io":{"plc_lamp":"SM413","alarm_lamp":"M320","start_btn":"M300","reset_btn":"M302"},
     "file":{"prefix":"記錄","folder":os.path.join(d,"rec")}}
json.dump(old,open(os.path.join(d,"config.json"),"w"))
e=core.Engine(os.path.join(d,"config.json"))
check(e.cfg["cfg_ver"]==core.CFG_VER and len(e.cfg["plcs"])==3 and e.cfg["plcs"][0]["ip"]=="127.0.0.1","v4.2 設定檔升級成 PLC 清單（AOI IP 沿用）")
check(e.cfg["plc"]["poll_ms"]==1000 and "signals" not in e.cfg and "timer" not in e.cfg,"取樣週期 100 → 1000 ms，觸發方式拿掉")
check(set(e.cfg["io"])=={"alarm_lamp"},"指示燈只留異常")
check(any("設定檔升級" in x["msg"] for x in e.events),"事件紀錄寫升級")
cfg=e.get_config()
cfg["plc"]["poll_ms"]=200
cfg["plcs"][0]["port"]=15100
cfg["plcs"][1]["ip"]="127.0.0.1"; cfg["plcs"][1]["port"]=15101
cfg["tags"]=[{"device":"D100","name":"車速","type":"float32","decimals":1},{"device":"glue:D400","name":"捆","type":"uint16","decimals":0}]
e.apply_config(cfg)
e.set_connected(True)
check(wait(lambda: e.state=="已連線"),"兩台都連上 → 已連線")
check(wait(lambda: e.snapshot()["values"]==["123.4","17"]),"從兩台 PLC 讀值 %s"%e.snapshot()["values"])
st=e.plc_status()
check(st["ok"] and [x["state"] for x in st["list"]]==["已連線","已連線","不使用"],"印刷機不使用不連線")
e.press_toggle("start_btn")
time.sleep(1.1)
e.press_toggle("stop_btn")
f=glob.glob(os.path.join(d,"rec","*.csv"))
rows=open(f[0],encoding="utf-8-sig").read().strip().split("\n")
check(len(f)==1 and 4<=len(rows)-1<=7,"軟體採集 1 秒（200ms）記了 %d 筆"%(len(rows)-1))
check("捆(D400)" in rows[0] and rows[1].endswith(",17"),"CSV 有糊箱機欄位")
# AOI 開始檢查：寫 ON
check(e.press_aoi("start_btn"),"按開始檢查")
check(wait(lambda: ma.get("M",1)==1),"寫到 AOI 的 M1")
# 糊箱機斷線
sg.shutdown(); sg.server_close()
for t in list(sg.__dict__.get("_threads",[]) or []): pass
# 關掉已建立的連線：讓模擬器回應錯誤，用把 worker 的 link 關掉模擬
w=e.pool.workers["glue"]; w.link.close()
check(wait(lambda: e.state=="連線失敗",4),"糊箱機斷線 → 機台連線變紅")
st=e.plc_status()
check(st["bad"]==["糊箱機"] and st["list"][1]["retry_s"] is not None,"寫出哪台斷線、下次重試秒數 %s"%st["list"][1]["retry_s"])
check(wait(lambda: e.snapshot()["values"][1]=="",2),"斷線那台的值變空白、另一台照常 %s"%e.snapshot()["values"])
wait(lambda: any("斷線" in x["msg"] and "糊箱機" in x["msg"] for x in e.events),3)
n1=sum(1 for x in e.events if "斷線" in x["msg"] and "糊箱機" in x["msg"])
time.sleep(6)
n2=sum(1 for x in e.events if "斷線" in x["msg"] and "糊箱機" in x["msg"])
check(n1==1 and n2==1,"斷線只記一筆（重試時不重複） %s"%[x["msg"] for x in e.events if "糊箱機" in x["msg"]])
sg2=sim_mc.start_server(mg,"slmp",15101,"127.0.0.1")
e.plc_retry()
check(wait(lambda: e.state=="已連線",4),"立即重試 → 重新連上")
check(any("重新連上" in x["msg"] for x in e.events),"事件紀錄寫重新連上")
# 軟元件格式不合不能存
cfg=e.get_config(); cfg["tags"].append({"device":"X18","name":"x","type":"bit"})
try: e.apply_config(cfg); bad=False
except core.ConfigError as ex: bad=any("8 進位" in x for x in ex.errors)
check(bad,"FX5U X18 不能儲存")
cfg=e.get_config(); cfg["plcs"][1]["proto"]="mbtcp"; cfg["plcs"][1]["model"]="modbus"
try: e.apply_config(cfg); bad=False
except core.ConfigError as ex: bad=any("D400" in x for x in ex.errors)
check(bad,"糊箱機改 MODBUS → 用到它的 D400 標錯")
e.shutdown()
print("全部通過：%d 項"%ok)
