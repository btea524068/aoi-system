# v4.4.3：捆數自己數（不靠糊箱機、印刷機），只連 AOI 一台 PLC
import os,sys,json,time,tempfile,threading
D=os.environ.get("DAQ4","/home/claude/daq4"); sys.path.insert(0,D)
import core, reject, sheetmap, sim_plc, sim_iv4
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
d=tempfile.mkdtemp(); ev=[]
m=sheetmap.ShotMapper(); B=lambda w: [w,w*2]+[0]*(sheetmap.WORDS-2); m.on_plc(B(0),None); m.on_plc(B(50),None); check(m.dropped==18,"一次漏讀 50 張 → 32 張有紀錄、18 張補進漏觸發")
# ---- 只連 AOI：糊箱機、印刷機都不使用
sim_plc.start("127.0.0.1",15800,15801,15802); sim_iv4.start(18800,"127.0.0.1")
cfg=core.default_config(); cfg["plc"]["poll_ms"]=200; cfg["plcs"][0].update(ip="127.0.0.1",port=15800); cfg["plcs"][1]["enabled"]=False; cfg["plcs"][2]["enabled"]=False
cfg["ftp"]["port"]=12800; cfg["iv4"].update(ip="127.0.0.1",port=18800); cfg["aoi"]["folder"]=os.path.join(d,"img"); cfg["file"]["folder"]=os.path.join(d,"rec"); cfg["reject"].update(bundle_size=10,consec_ng=0)
cp=os.path.join(d,"config.json"); json.dump(cfg,open(cp,"w"))
threading.Thread(target=sim_plc.demo_loop,args=(sim_iv4.PhotoSender("127.0.0.1",12800,"iv4","iv4"),0.1,6,0.02),daemon=True).start()
e=core.Engine(cp); A=sim_plc.AOI
check(wait(lambda: e.state=="已連線" and e.iv4.auto_on),"只有 AOI 一台：已連線，沒有斷線警告")
time.sleep(1.5); e.press_aoi("start_btn"); check(wait(lambda: A.get("D",1100)>=45,20),"光電過了 45 張以上")
A.set("D",1104,3); time.sleep(.5); e.press_aoi("stop_btn"); wait(lambda: A.get("M",1)==0); time.sleep(6)
plc=A.get("D",1100)+3; bc=e.aoi.batch_counts; s=e.rejector.snapshot(); sc=e.shifts.st["day_c"]
check(bc["ok"]+bc["ng"]+bc.get("seq",0)+bc["miss"]==plc,"總張數＝光電張數 %d（含 3 張漏觸發）%s"%(plc,bc))
check(s["bundle"]["count"]==0 and s["stats"]["bundles"]==0 and not s["linked"],"單機：不算捆數")
check(not any("出錯" in x["msg"] or "錯誤" in x["msg"] or "斷線" in x["msg"] for x in e.events),"事件紀錄沒有錯誤")
# ---- 拍照時機自動計算
import flap
T=core.default_config()["timing"]
for h,s,f,p in ((230,"long",92.9,61.9),(330,"long",132.3,88.2),(50,"long",22.0,14.6),(3000,"long",1184.0,789.3),(230,"short",69.2,46.1)):
    T.update(cam_h=h,cam_side=s); core.auto_timing(T); check(T["fov"]==f and T["items"]["pitch"]["value"]==p and T["items"]["trig_w"]["value"]==2.0,"高 %d %s → 視野 %.1f、間距 %.1f"%(h,s,T["fov"],p))
bad=[]; most=0
for fov in (69.2,92.9,132.3):
    for i in range(300,9000,7):
        L0=i/10.0
        for known in (True,False):
            p=core.auto_pitch(fov,10.0,L0 if known else None); st=int(p*4+.5); ln=int(L0*4+.5)      # 跟 BeltSeat 一樣的算法（1 mm＝4 計數）
            n=max(0,int((ln-st//2)/st)) if ln>st//2 else 0; gap=(ln-n*st)/4.0
            if n<=14 and (gap>fov or (n and p>fov)): bad.append((fov,L0,known,p,gap))
check(not bad,"糊面 30～900、3 種視野：每一段都蓋得住，沒有漏拍的地方 %s"%bad[:3])
check(core.auto_pitch(92.9,10,350)==70.0,"視野 92.9、糊面 350 → 間距 70（6 張）")
c=core.default_config(); c["timing"]["cam_h"]=20
try: core.CompiledConfig(core.merge_config(c)); x=False
except core.ConfigError as ex: x=any("高度" in y for y in ex.errors)
check(x,"高度 20 → 不能存")
old=core.default_config(); old["cfg_ver"]=6
for k in ("auto","cam_h","cam_side"): old["timing"].pop(k)
old["timing"]["items"]["flap_len"]["value"]=350; old["timing"]["items"]["cam_dist"].update(dev="aoi:D9000",value=310)
n=core.merge_config(json.loads(json.dumps(old)))["timing"]; check(n["auto"] and n["items"]["flap_len"]["value"] is None and n["items"]["cam_dist"]["value"]==310 and n["items"]["cam_dist"]["dev"]=="aoi:D9000" and "flap_now" in n["items"],"升級：改自動計算，距離和位址不動")
n["auto"]=False; n["items"]["pitch"]["value"]=70; q=core.merge_config({"cfg_ver":7,"timing":json.loads(json.dumps(n))})["timing"]; check(q["items"]["pitch"]["value"]==70,"自動計算關掉 → 自己填的間距不會被改")
# 用真的 ST 檔跑一遍自動算的間距（400 張/分）
import importlib; H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,os.path.join(H,"..","PLC")); S=importlib.import_module("PLC程式模擬_plcsim")
for ln in (120.0,350.0,620.0,900.0):
    for known in (True,False):
        st=core.auto_pitch(92.9,10,ln if known else None); P=S.run(os.path.join(H,"..","PLC"),sheets=12,flap=ln,gset=ln if known else 0.0,step=st)
        g=max(b-a for x in P.sheet[3:-1] for a,b in zip(x,x[1:])); check(not P.err and g<=92.9,"ST 模擬 糊面 %d、間距 %.1f：每張 %d 拍，最大間隔 %.1f mm"%(ln,st,len(P.sheet[5]),g))
# ---- 糊面長度自己學
fp=os.path.join(d,"f.json"); L=flap.FlapLearner(fp,lambda m,c="": ev.append(m)); k=[0]
def go(*v,key="A",tol=20):
    r=None
    for x in v: k[0]+=1; r=L.feed(x,k[0],key,tol) or r
    return r
L.feed(999,0,"A",20); go(350,351); check(L.want()==0,"還在學 → 寫 0，PLC 先不判")
go(500,349,350); check(L.want()==0,"中間混一張 500 → 還不算學好"); go(350.4,350.2,349.8); check(abs(L.want()-350)<1,"連續 5 張一樣 → 基準 %.1f"%L.want())
go(300); check(abs(L.want()-350)<1,"一張變短：基準不動"); L.feed(300,k[0],"A",20); check(L.now==300 and len(L.buf)==5,"沒有新的紙不重複取")
w=go(420,421,420,420,421); check(w and "重新學" in w and abs(L.want()-350)<1,"連續 5 張都變 → 提醒，不會自己改：%s"%w)
check(go(420,420) is None,"只提醒一次"); L2=flap.FlapLearner(fp,print); check(abs(L2.want()-350)<1,"重開軟體基準還在")
L.relearn("測試"); go(420,421,420,420,421); check(abs(L.want()-420)<1.1,"按重新學 → 420"); go(300,key="B"); check(L.want()==0,"換版號 → 重學")
# 整套：模擬 PLC 的 D300 → 學 → 寫 D416
import struct
fl=lambda a: struct.unpack("<f",struct.pack("<HH",A.get("D",a),A.get("D",a+1)))[0]
e.press_aoi("start_btn"); check(wait(lambda: abs(fl(416)-350)<2,15),"光電量 350 → 自動寫到 D416＝%.1f"%fl(416)); check(wait(lambda: abs(fl(402)-70)<.5),"拍攝間距跟著算 → D402＝%.1f"%fl(402))
n0=e.aoi.batch_counts["ng"]; sim_plc.FLAP["mm"]=420; check(wait(lambda: e.aoi.batch_counts["ng"]>=n0+5,15) and wait(lambda: e.flap.warned,10),"糊面變 420 → 判 NG，並提醒")
check(any("糊面長度變了" in x["msg"] for x in e.events) and e.rejector.alarm,"事件紀錄有提醒、警報亮")
e.flap_relearn("測試"); check(wait(lambda: abs(fl(416)-420)<2,15),"重新學 → D416＝%.1f"%fl(416)); time.sleep(2); n1=e.aoi.batch_counts["ng"]; time.sleep(3)
check(e.aoi.batch_counts["ng"]-n1<8,"之後恢復正常（只剩隨機 NG）")
check(e.ptimes and max(e.ptimes)==13,"IV4 處理時間自動收到 13 ms")
ev2=[x["msg"] for x in e.events if "出錯" in x["msg"] or "寫入失敗" in x["msg"]]; check(not ev2,"沒有錯誤事件 %s"%ev2[:2])
print("全部通過：%d 項"%ok); os._exit(0)
