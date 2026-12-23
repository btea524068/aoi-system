# v4.4.0：真的執行 PLC 的 ST 檔 → D1100 紀錄 → 軟體 sheetmap 對位（400 張/分），加上舊設定搬移
import sys,os,glob
H=os.path.dirname(os.path.abspath(__file__)); D=os.environ.get("DAQ4",os.path.join(H,"..","程式碼","daq4"))
sys.path[:0]=[D,os.path.join(H,"..","PLC")]
import importlib, core, sheetmap
S=importlib.import_module("PLC程式模擬_plcsim"); F=os.path.join(H,"..","PLC")
ok=0
def check(c,m):
    global ok
    if not c: print("FAIL",m); sys.exit(1)
    ok+=1; print("  OK",m)
def link(lat=20.0,drop=(),**kw):
    """每 500 ms 讀一次 PLC；每次 Y0 之後 lat ms 收到 IV4 判定（編號從 7000 開始）"""
    P=S.run(F,**kw); clk=[0.0]; ev=[]; m=sheetmap.ShotMapper(ev.append,clock=lambda: clk[0]/1000); out=[]; j=0
    m.on_result({"no":6999,"judge":"OK","tools":{}})
    snaps=P.snap+[(P.snap[-1][0]+500*(i+1),P.D[1100:1236]) for i in range(16)]
    m.on_plc([0]*sheetmap.WORDS,6999); m.on_plc([0]*sheetmap.WORDS,6999)     # 開機靜止時先對位
    for t,b in snaps:
        while j<len(P.stime) and P.stime[j]+lat<=t:
            if j not in drop: m.on_result({"no":7000+j,"judge":"OK","tools":{"01":"OK"},"j":j})
            j+=1
        clk[0]=t; out+=m.on_plc(b,m.snap())
    return P,out,ev
P,out,ev=link(sheets=100,gset=350.0)
check(len(out)==100 and all(x["why"] is None for x in out),"400張/分 100張：每張都對到，沒有未檢查 %s"%ev)
seq=[r["j"] for x in out for r in x["results"]]
check(seq==list(range(len(P.shots))),"每一張照片都歸到正確的紙（%d 張照片）"%len(seq))
P,out,ev=link(sheets=60,flap=900.0,gset=900.0)
check(len(out)==60 and all(x["why"] is None and len(x["results"])==13 for x in out),"糊面 900（下一張先到光電）也對得上")
nz=[(k*953.0-70+k%7,15.0+(k*7)%45) for k in range(3,36)]
P,out,ev=link(sheets=40,gset=350.0,blobs=nz)
check(len(out)==40 and all(x["why"] is None and x["flags"]==0 for x in out),"每張前面有紙屑也對得上 %s"%[(x["no"],x["why"]) for x in out if x["why"]][:3])
P,out,ev=link(sheets=40,gset=350.0,flaps={10:300.0,20:400.0})
f={i:x["flags"] for i,x in enumerate(out) if x["flags"]}
check(len(out)==40 and f.get(10)==2 and f.get(20,0)&1 and [r["j"] for x in out for r in x["results"] if r]==list(range(len(P.shots))),"糊面變短／變長：旗標對、照片沒有錯位 %s"%f)
P,out,ev=link(drop=(63,),sheets=40,gset=350.0)
bad=[i for i,x in enumerate(out) if x["why"]]
check(bad==[10],"IV4 少傳一筆判定 → 只有那一張未檢查 %s"%bad)
c=core.default_config(); it=c["timing"]["items"]
for k,d in core.OLD_TIMING_DEV.items(): it[k]={"dev":"aoi:"+d,"type":"int16","dec":1,"value":12.0}
it["paper_len"]={"dev":"aoi:D3012","type":"int16","dec":1,"value":830}; it["trig_w"]["dev"]="aoi:D600"; c["timing"]["log_dev"]="aoi:D1000"; c["aoi"]["miss_dev"]="aoi:D1004"
n=core.merge_config(c); it=n["timing"]["items"]
check(it["cam_dist"]["dev"]=="aoi:D400" and it["cam_dist"]["type"]=="float32" and it["cam_dist"]["value"]==12.0,"舊的 D3000 自動換成 D400 浮點數，數值保留")
check(it["trig_w"]["dev"]=="aoi:D600" and it["trig_w"]["type"]=="int16","自己改過的位址不動")
check("paper_len" not in it and n["timing"]["log_dev"]=="aoi:D1100","紙長拿掉、紀錄區換到 D1100")
print("全部通過：%d 項"%ok)
