# v4.4.2：線速度校正係數、拿掉沒用到的功能、開始／停止檢查寫 ON、資料夾跟檢測啟動、漏觸發從每張紙紀錄讀
import os,sys,json,time,tempfile,threading,struct,subprocess,urllib.request
D=os.environ.get("DAQ4","/home/claude/daq4"); sys.path.insert(0,D)
import core, sim_plc, sim_iv4
ok=0
def check(c,m):
    global ok
    if not c: print("FAIL",m); os._exit(1)
    ok+=1; print("  OK",m)
def wait(fn,t=10):
    end=time.time()+t
    while time.time()<end:
        if fn(): return True
        time.sleep(0.05)
    return False
A=sim_plc.AOI
fl=lambda a: struct.unpack("<f",struct.pack("<HH",A.get("D",a),A.get("D",a+1)))[0]
def bad(cfg,word):
    try: core.CompiledConfig(core.merge_config(cfg)); return False
    except core.ConfigError as e: return any(word in x for x in e.errors)
# ---- 升級
old=core.default_config(); old["cfg_ver"]=5; old.pop("lsgain")
old["aoi"].update(start_btn="M50",stop_btn="aoi:M777",start_sig="M40",end_sig="M41",lamp_ng1="M54",lamp_busy="M53",lamp_run="M57",sheet_count="D200",sheet_type="uint16",sheet_reset="M58",miss_dev="aoi:D1104",lamp_alarm="M52")
old["io"]={"alarm_lamp":"M320","plc_lamp":"SM413"}; old["timing"]["log_dev"]=""; old["iv4"]["auto_result"]=False
n=core.merge_config(json.loads(json.dumps(old)))
check(not any(k in n["aoi"] for k in core.DROPPED_AOI) and list(n["io"])==["alarm_lamp"],"升級：沒用到的功能拿掉")
check((n["aoi"]["start_btn"],n["aoi"]["stop_btn"],n["aoi"]["lamp_alarm"],n["io"]["alarm_lamp"])==("M50","aoi:M777","M52","M320"),"升級：填過的位址都沒有動")
check(n["timing"]["log_dev"]=="aoi:D1100" and n["iv4"]["auto_result"] and n["lsgain"]["dev"]=="aoi:D420","每張紙紀錄空白 → 補 D1100；係數預設 D420")
old["timing"]["log_dev"]="aoi:D5000"; check(core.merge_config(json.loads(json.dumps(old)))["timing"]["log_dev"]=="aoi:D5000","每張紙紀錄自己填過的不動")
core.CompiledConfig(n); core.CompiledConfig(core.default_config()); check(True,"升級後、全新安裝的設定都能用")
c=core.default_config()
c["lsgain"].update(min=2,max=1); check(bad(c,"上限"),"下限比上限大 → 不能存")
c["lsgain"].update(min=0,max=1); check(bad(c,"下限要大於 0"),"下限 0 → 不能存")
c["lsgain"].update(min=0.9,max=1.1,value=1.5); check(bad(c,"超出上下限"),"係數超出上下限 → 不能存")
c["lsgain"].update(value=1.0,dev="aoi:X0"); check(bad(c,"線速度校正"),"軟元件種類不對 → 不能存")
c=core.default_config(); c["timing"]["log_dev"]=""; check(bad(c,"每張紙紀錄"),"每張紙紀錄空白 → 不能存")
# ---- 整套跑
sim_plc.start("127.0.0.1",15700,15701,15702); sim_iv4.start(18700,"127.0.0.1")
d=tempfile.mkdtemp(); cfg=core.default_config()
cfg["plc"]["poll_ms"]=200; cfg["plcs"][0].update(ip="127.0.0.1",port=15700); cfg["plcs"][1].update(ip="127.0.0.1",port=15701)
cfg["ftp"]["port"]=12700; cfg["iv4"].update(ip="127.0.0.1",port=18700); cfg["aoi"]["folder"]=os.path.join(d,"img"); cfg["file"]["folder"]=os.path.join(d,"rec")
json.dump(cfg,open(os.path.join(d,"config.json"),"w"))
sender=sim_iv4.PhotoSender("127.0.0.1",12700,"iv4","iv4")
threading.Thread(target=sim_plc.demo_loop,args=(sender,0.15,6,0.02),daemon=True).start()
e=core.Engine(os.path.join(d,"config.json"))
check(wait(lambda: e.state=="已連線" and e.iv4.auto_on),"PLC、IV4 連線，IV4 自動傳送開啟")
check(wait(lambda: e.lsgain_read()["plc"]==1.0 and (e.chart_live or 0)>200),"讀到 PLC 目前係數 1.0、線速度")
v0=e.chart_live
check(e.lsgain_write("0.95","測試")==0.95 and wait(lambda: abs(fl(420)-0.95)<1e-6),"係數 0.95 寫到 D420")
check(wait(lambda: abs((e.chart_live or 0)/v0-0.95)<0.03),"線速度跟著變 %.1f → %.1f"%(v0,e.chart_live or 0))
for v in (0.49,2.01,0,-1,"","abc","nan"):
    try: e.lsgain_write(v); r=False
    except ValueError: r=True
    check(r and abs(fl(420)-0.95)<1e-6,"係數 %r 擋下來，PLC 沒被改"%v)
check(json.load(open(os.path.join(d,"config.json")))["lsgain"]["value"]==0.95,"寫入成功後存進設定")
c=e.get_config(); c["lsgain"].update(dev="aoi:D600",max=3.0); e.apply_config(c); time.sleep(.5); e.lsgain_write(2.5)
check(wait(lambda: fl(600)==2.5) and abs(fl(420)-0.95)<1e-6,"軟元件、上限改了 → 寫到新的 D600")
time.sleep(2.0)
e.press_aoi("start_btn"); check(wait(lambda: A.get("M",1)==1 and e.aoi.batch and e.aoi.batch["end"] is None),"開始檢查：M1 ON，開新資料夾")
b=e.aoi.batch["name"]; e.press_aoi("start_btn"); time.sleep(.6)
check(A.get("M",1)==1 and e.aoi.batch["name"]==b,"再按一次開始：維持 ON，不會變成停止")
check(wait(lambda: e.aoi.batch_counts["ok"]>=25,20),"每張紙照 D1100 紀錄計數 %s"%e.aoi.batch_counts)
check(wait(lambda: e.aoi.batch_counts["ng"]>=2,30) and e.poll_count>0 and not any("資料處理出錯" in x["msg"] for x in e.events),"有 NG 的紙，採集不會停")
import glob,csv
p=os.path.join(e.aoi.batch["path"],core.aoi_mod.NG_CSV); rows=list(csv.reader(open(p,encoding="utf-8-sig")))
check(rows[0][-3:]==["目前線速度(D0)","目前皮帶位置(D10)","糊合面長(D300)"] and all(len(x)==len(rows[0]) for x in rows) and float(rows[1][-3])>100,"NG 分析檔記到當下的點位數值 %s"%rows[1][-3:])
A.set("D",1104,2); check(wait(lambda: e.aoi.batch_counts.get("miss")==2),"漏觸發從每張紙紀錄讀到 2")
n0=A.get("D",1100); e.press_aoi("stop_btn"); check(wait(lambda: A.get("M",1)==0 and A.get("M",2)==0),"停止檢查：寫 M2，PLC 自己把 M1、M2 關掉")
time.sleep(1); check(e.aoi.batch["end"] is None,"停止後先等最後一張判定")
check(wait(lambda: e.aoi.batch["end"] is not None,8),"5 秒後結束資料夾")
time.sleep(1); bc=e.aoi.batch_counts; tot=bc["ok"]+bc["ng"]+bc.get("seq",0)
check(e.aoi.batch["name"]==b and tot==A.get("D",1100),"最後一張也算在同一個資料夾：PLC %d 張＝軟體 %s"%(A.get("D",1100),bc))
e.running=False
print("全部通過：%d 項"%ok); os._exit(0)
