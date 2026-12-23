# v4.4.7：PLC 紙張紀錄和 IV4 結果編號要同一次讀到的。軟體剛拿走數值、PLC 又讀完一次時，不能拿新的編號配舊的紀錄
import sys,os,time,json,tempfile
D=os.environ.get("DAQ4","/home/claude/daq4"); sys.path.insert(0,D)
import core, sim_plc, sim_iv4, threading
ok=0
def check(c,m):
    global ok
    if not c: print("FAIL",m,flush=True); os._exit(1)
    ok+=1; print("  OK",m,flush=True)
d=tempfile.mkdtemp(); sim_plc.start("127.0.0.1",16300,16301,16302); sim_iv4.start(19300,"127.0.0.1")
threading.Thread(target=sim_plc.demo_loop,args=(sim_iv4.PhotoSender("127.0.0.1",13300,"iv4","iv4"),0.15,3,0.1),daemon=True).start()   # 400 張/分
cfg=core.default_config(); cfg["plc"]["poll_ms"]=200
for i in range(2): cfg["plcs"][i].update(ip="127.0.0.1",port=16300+i)
cfg["ftp"]["port"]=13300; cfg["iv4"].update(ip="127.0.0.1",port=19300); cfg["aoi"]["folder"]=os.path.join(d,"img"); cfg["file"]["folder"]=os.path.join(d,"rec")
cp=os.path.join(d,"config.json"); json.dump(cfg,open(cp,"w")); e=core.Engine(cp); ev=[]; o=e.event
e.event=lambda m,*a: (ev.append(m),o(m,*a))[1]
pd=e.pool.data
def slow():      # 拿到數值後慢 0.25 秒：PLC 一定又讀完一次
    r=pd(); time.sleep(.25); return r
e.pool.data=slow
t=time.time()
while not (e.state=="已連線" and e.iv4.auto_on) and time.time()-t<15: time.sleep(.1)
e.press_aoi("start_btn"); time.sleep(22); K=e.mapper.k
check(K==7001,"結果編號差是對的 K=%s（要 7001）"%K)
check(not [m for m in ev if "重新對位" in m or "未檢查：" in m],"22 秒、400 張/分：沒有誤報漏觸發 %s"%[m for m in ev if "未檢查" in m or "對位" in m][:4])
c=e.aoi.batch_counts; check(c["ok"]+c["ng"]>80 and not c.get("seq"),"張數 %s"%c)
print("全部通過：%d 項"%ok); os._exit(0)
