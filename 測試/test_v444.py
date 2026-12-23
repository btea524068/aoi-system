# v4.4.4：單機／連線兩種模式、每張紙紀錄、每捆紀錄（點位數值一起存）
import os,sys,json,time,tempfile,threading,csv,glob,copy
D=os.environ.get("DAQ4","/home/claude/daq4"); sys.path.insert(0,D)
import core, reclog, reject, sim_plc, sim_iv4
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
rows=lambda p: list(csv.reader(open(p,encoding="utf-8-sig",newline="")))
J=lambda x: json.loads(json.dumps(x))
d=tempfile.mkdtemp(); ev=[]
# ---- 升級
check(core.default_config()["run_mode"]=="solo","全新安裝：單機")
old=core.default_config(); old.pop("run_mode"); old["cfg_ver"]=7; old["reject_dev"]["source"]="soft"; old["reject_dev"]["in_dev"]="glue:D777"
n=core.merge_config(J(old)); check(n["run_mode"]=="link" and "source" not in n["reject_dev"] and n["reject_dev"]["in_dev"]=="glue:D777","升級：有用糊箱機 → 連線，位址留著")
for p in old["plcs"][1:]: p["enabled"]=False
check(core.merge_config(J(old))["run_mode"]=="solo","升級：只用 AOI 一台 → 單機")
n["run_mode"]="xx"
try: core.CompiledConfig(n); x=False
except core.ConfigError: x=True
check(x,"模式亂填 → 不能存")
# ---- 單機編譯
c=core.default_config(); c["tags"].append({"device":"glue:D50","name":"糊箱機溫度","type":"int16","decimals":0}); c["speed"]["set_device"]="glue:D60"
cc=core.CompiledConfig(core.merge_config(J(c)))
check(set(cc.plan)=={"aoi"} and not cc.reject_in and cc.speed_set is None and len(cc.tags)==3 and any("糊箱機溫度" in x for x in cc.skipped),"單機：只讀 AOI；別台的點跳過並列出來 %s"%cc.skipped)
c["run_mode"]="link"; cc=core.CompiledConfig(core.merge_config(J(c))); check("glue" in cc.plan and len(cc.tags)==4 and cc.reject_in and not cc.skipped,"切回連線：全部恢復")
c["run_mode"]="solo"; c["timing"]["log_dev"]="glue:D1100"; cc=core.CompiledConfig(core.merge_config(J(c))); check(any(x.startswith("⚠") for x in cc.skipped),"單機必要的點設在別台 → 有 ⚠")
c["run_mode"]="link"; c["timing"]["log_dev"]="aoi:D1100"
for k in ("in_dev","total_dev","size_dev","eject_dev"): c["reject_dev"][k]=""
check(not core.CompiledConfig(core.merge_config(J(c))).reject_in,"連線但沒有糊箱機（全空白）也能存")
# ---- 紀錄檔
L=reclog.RowLog("測試",["a","b"],lambda m,c="": ev.append(m)); f=os.path.join(d,"x"); os.makedirs(f)
L.add(f,[1,"中,文"],[("溫度","D1","5")]); L.add(f,[2,2],[("溫度","D1","6")]); L.flush(); L.add(f,[3,3],[("溫度","D1","7")]); L.flush()
p=os.path.join(f,"測試.csv"); check(rows(p)==[["a","b","溫度(D1)"],["1","中,文","5"],["2","2","6"],["3","3","7"]],"接著寫、逗號不會錯欄")
L.add(f,[4,4],[("壓力","D2","8")]); L.flush(); check(rows(os.path.join(f,"測試_2.csv"))==[["a","b","壓力(D2)"],["4","4","8"]],"改了點位 → 換新檔")
L2=reclog.RowLog("測試",["a","b"],print); L2.add(f,[5,5],[("溫度","D1","9")]); L2.flush(); check(len(rows(p))==5,"重開軟體接著寫同一個檔")
import builtins; oo=builtins.open
def lock(q,m="r",*a,**k):
    if "a" in m and str(q).endswith("測試.csv"): raise PermissionError("Excel 開著")
    return oo(q,m,*a,**k)
builtins.open=lock; L2.ev=lambda m,c="": ev.append(m); L2.add(f,[6,6],[("溫度","D1","1")]); L2.flush(); L2.flush(); builtins.open=oo
check(sum("寫不進去" in x for x in ev)==1 and len(rows(p))==5,"Excel 開著：只提醒一次"); L2.flush(); check(rows(p)[-1][0]=="6" and len(rows(p))==6,"關掉後補寫，沒有少、沒有重複")
# ---- 整套
sim_plc.start("127.0.0.1",15900,15901,15902); sim_iv4.start(18900,"127.0.0.1")
threading.Thread(target=sim_plc.demo_loop,args=(sim_iv4.PhotoSender("127.0.0.1",12900,"iv4","iv4"),0.1,6,0.02),daemon=True).start()
cfg=core.default_config(); cfg["plc"]["poll_ms"]=200
for i in range(2): cfg["plcs"][i].update(ip="127.0.0.1",port=15900+i)
cfg["ftp"]["port"]=12900; cfg["iv4"].update(ip="127.0.0.1",port=18900); cfg["aoi"]["folder"]=os.path.join(d,"img"); cfg["file"]["folder"]=os.path.join(d,"rec")
cfg["tags"].append({"device":"glue:D402","name":"糊箱機目前張數","type":"uint16","decimals":0})
cp=os.path.join(d,"config.json"); json.dump(cfg,open(cp,"w")); e=core.Engine(cp); A=sim_plc.AOI
check(wait(lambda: e.state=="已連線" and e.iv4.auto_on),"單機：連線"); st={x["id"]:x["state"] for x in e.plc_status()["list"]}
check(st["aoi"]=="已連線" and st["glue"]=="不使用" and "glue" not in e.data,"單機：糊箱機真的沒連 %s"%st)
check(wait(lambda: e.wheel()[0]=="光電量的紙距" and e.chart_live) and abs(e.pcs(e.chart_live)-e.chart_live*1000/953.2)<1,"車速：線速度 ÷ 光電量的紙距＝%.0f 張/分"%e.pcs(e.chart_live))
time.sleep(1); e.press_aoi("start_btn"); wait(lambda: A.get("D",1100)>=40,20); A.set("D",1104,2); time.sleep(.5); e.press_aoi("stop_btn"); wait(lambda: A.get("M",1)==0); time.sleep(8)
b=e.aoi.batch; r=rows(os.path.join(b["path"],"每張紙紀錄.csv")); tot=A.get("D",1100)+2; bc=e.aoi.batch_counts
n={k:sum(x[3]==k for x in r[1:]) for k in ("OK","NG","未檢查","漏觸發")}
print("   原因",[(x[1],x[3],x[4],x[5]) for x in r[1:] if x[3]=="未檢查" or x[5]],"PLC 張數",tot,"畫面",bc)
check(len(r)-1==tot and (n["OK"],n["NG"],n["未檢查"],n["漏觸發"])==(bc["ok"],bc["ng"],bc.get("seq",0),2),"每張紙紀錄 %d 列＝光電張數，判定跟畫面一樣 %s"%(len(r)-1,n))
check(r[0][8:]==["目前線速度(D0)","目前皮帶位置(D10)","糊合面長(D300)"] and all(len(x)==len(r[0]) for x in r) and all(abs(float(x[10])-350)<2 for x in r[1:]),"點位數值一起存：%s"%r[-1])
check(not glob.glob(os.path.join(b["path"],"每捆*")) and e.rejector.snapshot()["bundle"]["count"]==0,"單機：沒有捆數紀錄")
# 切到連線
c=e.get_config(); c["run_mode"]="link"; e.apply_config(c); check(wait(lambda: "glue" in e.data),"切連線：馬上連糊箱機")
check(wait(lambda: e.rejector.g_in is not None and e.rejector.g_total is not None),"讀到糊箱機張數、總捆數"); G=sim_plc.GLUE
G.set("D",400,20); e.press_aoi("start_btn"); check(wait(lambda: e.rejector.stats["bundles"]>=2,40),"捆數照糊箱機算：完成 %d 捆"%e.rejector.stats["bundles"])
time.sleep(1.5); b=e.aoi.batch; q=rows(os.path.join(b["path"],"每捆紀錄.csv")); check(q[0][-1]=="糊箱機目前張數(D402)" and len(q)>=3 and len(q[1])==len(q[0]),"每捆紀錄：%s"%q[1])
r=rows(os.path.join(b["path"],"每張紙紀錄.csv")); check(r[0][-1]=="糊箱機目前張數(D402)" and r[-1][-1]!="","新增的別台數值也存進每張紙：%s"%r[-1])
c=e.get_config(); c["run_mode"]="solo"; e.apply_config(c); check(wait(lambda: "glue" not in e.data),"切回單機：糊箱機斷開"); time.sleep(3)
check(e.state=="已連線" and os.path.exists(os.path.join(b["path"],"每張紙紀錄_2.csv")),"跑到一半切模式：換新檔，繼續存")
check(e.get_config()["plcs"][1]["enabled"] and e.get_config()["reject_dev"]["in_dev"]=="glue:D402","糊箱機設定都還在")
bad=[x["msg"] for x in e.events if any(w in x["msg"] for w in ("出錯","錯誤","失敗")) and "Edge" not in x["msg"]]; check(not bad,"沒有錯誤事件 %s"%bad[:3])
print("全部通過：%d 項"%ok); os._exit(0)
