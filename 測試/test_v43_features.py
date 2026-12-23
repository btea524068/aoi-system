import sys,os,time,json,tempfile,datetime
sys.path.insert(0,os.environ.get("DAQ4","/home/claude/daq4"))
import core, shifts, machalarm, reject, plcnet, aoi, iv4
ok=0
def check(c,msg):
    global ok
    if not c: print("FAIL",msg); sys.exit(1)
    ok+=1; print("  OK",msg)
d=tempfile.mkdtemp(); ev=[]
E=lambda m,c="": ev.append(m)
# ---- 班別
cfg={}
sh=shifts.Shifts(lambda: cfg, d, E)
t=datetime.datetime(2026,12,19,9,0,0)
check(sh.expected(t)=="早班","09:00 應該是早班")
check(sh.expected(datetime.datetime(2026,12,19,23,0))=="中班" and sh.expected(datetime.datetime(2026,12,19,3,0))=="夜班","跨午夜的中班、夜班")
r=sh.switch("中班",now=t); check(r.get("mismatch")=="早班","選錯班跳提示、不換")
r=sh.switch("中班",force=True,now=t); check(r["ok"] and sh.st["cur"]=="中班","仍用這一班")
sh.switch("早班",now=t)
sh.add(t,sheets=100,ok=95,ng=3,unchecked=2)
sh.add(t,stop_s=600,plan_stop_s=300)
t2=t+datetime.timedelta(hours=1)
s=sh.snapshot(t2)
check(s["c"]["sheets"]==100 and s["day_c"]["sheets"]==100,"本班、當日都計數")
o=s["oee"]
check(o["avail"]==round((3600-600)/(3600-300)*100,1) and o["quality"]==95.0,"OEE 稼動率、良率 %s"%o)
sh.tick(datetime.datetime(2026,12,19,16,5)); check(any("該換班" in m for m in ev),"16:05 還是早班 → 提醒一次")
n=sum("該換班" in m for m in ev); sh.tick(datetime.datetime(2026,12,19,16,6)); check(sum("該換班" in m for m in ev)==n,"不重複提醒")
sh.switch("中班",now=datetime.datetime(2026,12,19,16,7))
check(sh.st["c"]["sheets"]==0 and sh.st["hist"][0]["sheets"]==100,"換班從那一刻切開，上一班存歷史")
check(os.path.exists(os.path.join(d,"班別統計","2026-12.csv")),"班別統計 CSV")
sh.add(datetime.datetime(2026,12,20,0,1),sheets=1)
check(sh.st["day_c"]["sheets"]==1 and any("當日總計歸零" in m for m in ev),"00:00 當日總計歸零")
# ---- 機台異常
bk=plcnet.PlcBook(core.default_config()["plcs"])
ac=machalarm.default_alarm()
ac["list"]=[{"plc":"aoi","key":"M2014","code":"E-014","text":"第 2 色墨水不足","action":"補墨","level":"停機","reason":"缺墨"},
            {"plc":"glue","key":"27","code":"027","text":"膠槽溫度偏低","action":"","level":"警告","reason":""}]
reasons=core.default_config()["downtime"]["reasons"]
errs,srcs,rsts=machalarm.check_cfg(ac,bk,reasons)
check(not errs and len(srcs)==3 and len(rsts)==1,"異常來源、復歸編譯 %s"%errs)
ma=machalarm.MachineAlarms(lambda: ac,d,E,get_ctx=lambda:{"shift":"中班"})
data={"aoi":{"M":{2014:1}},"glue":{"D":{500:27}}}
ma.feed(srcs,data,plc_names={"aoi":"AOI","glue":"糊箱機"})
a=ma.snapshot()["active"]
check(len(a)==2 and a[0]["text"]=="第 2 色墨水不足" and a[1]["dev"]=="D500＝27","位元區塊＋異常碼都抓到")
check(ma.stop_reason()[0]=="缺墨","停機等級的異常帶出停機原因")
ma.feed(srcs,{"aoi":{"M":{2015:1}}},plc_names={})
a=ma.snapshot()["active"]
check(any("未定義（M2015）" in x["text"] for x in a) and any(x["dev"]=="D500＝27" for x in a),"沒在清單的記未定義；糊箱機沒讀到就不動它")
ma.feed(srcs,{"aoi":{"M":{}},"glue":{"D":{500:0}}})
check(ma.count()==0 and len(ma.snapshot()["history"])==3,"解除後移到歷史")
csvtxt=machalarm.list_to_csv(ac["list"],{"aoi":"AOI","glue":"糊箱機"})
items,errs=machalarm.parse_list(csvtxt.encode("utf-8"),"a.csv",{"AOI":"aoi","糊箱機":"glue"},reasons)
check(len(items)==2 and not errs,"異常清單 CSV 匯出再匯入")
# xlsx
import zipfile,io
b=io.BytesIO(); z=zipfile.ZipFile(b,"w")
z.writestr("xl/sharedStrings.xml",'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>機台</t></si><si><t>AOI</t></si><si><t>M1002</t></si><si><t>IV4 逾時</t></si><si><t>停機</t></si></sst>')
z.writestr("xl/worksheets/sheet1.xml",'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c></row><row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2" t="s"><v>2</v></c><c r="C2"><v>2</v></c><c r="D2" t="s"><v>3</v></c><c r="F2" t="s"><v>4</v></c></row></sheetData></worksheet>')
z.close()
items,errs=machalarm.parse_list(b.getvalue(),"a.xlsx",{"AOI":"aoi"},reasons)
check(items==[{"plc":"aoi","key":"M1002","code":"2","text":"IV4 逾時","action":"","level":"停機","reason":""}],"Excel 匯入 %s %s"%(items,errs))
# ---- 捆數（糊箱機）
wr=[]
rc={"bundle_size":50,"consec_ng":0,"rate_n":500,"rate_pct":100,"action":"reject"}
rt=reject.RejectTracker(lambda: rc,lambda:{"source":"glue"},E,writer=lambda k,on,p=None: wr.append((k,on)) or True)
rt.on_glue(50,0,36,0)
for i in range(1,9): rt.on_sheet(i, i==3)      # AOI 判了 8 張，第 3 張 NG
rt.on_glue(50,2,36,0)   # 糊箱機數到 2 張（路上還有 6 張）
check(rt.snapshot()["pipe"]==6,"路上 6 張")
rt.on_glue(50,5,36,0)
b=rt.snapshot()["bundle"]
check(b["count"]==5 and b["ng_at"]==[{"at":3,"seq":3,"pos":""}],"第 36 捆第 3 張有問題")
rt.on_glue(50,0,37,0)   # 張數歸零 → 結束
h=rt.snapshot()["recent"][0]
check(h["no"]==36 and h["end"]=="強制排出" and h["result"]=="已剔除" and ("reject",True) in wr,"張數變小 → 結束一捆、不滿捆＝強制排出、整捆剔除")
rt.on_glue(50,3,37,0); rt.on_glue(50,0,0,0)
check(any("總捆數歸零" in m for m in ev) and rt.snapshot()["stats"]["bundles"]==0,"總捆數歸零 → 另開新批")
check(abs(reject.road_sheets(5600,830,123.2)-5.87)<0.01,"路上幾張紙公式")
# ---- 位置 → 工具
root={"tools":{"enabled":True,"unchecked":"alarm","rows":[{"name":"前角","order":"first","tools":["02","03"]},{"name":"糊面","order":"middle","tools":["01"]},{"name":"後角","order":"last","tools":["04","05"]}]},"aoi":{}}
am=aoi.AoiManager(lambda: root["aoi"],d,E,lambda: [],get_root=lambda: root)
fin=[]; am.on_sheet_final=fin.append
am.start_batch("t")
now=datetime.datetime.now()
am.on_sheet_count(0,now); am.on_sheet_count(1,now)
for k,tl in enumerate([{"01":"NG","02":"OK","03":"OK"},{"01":"OK","04":"NG"},{"04":"OK","05":"OK","01":"NG"}]):
    am.on_result("NG",tools=tl,now=now+datetime.timedelta(milliseconds=10*(k+1)))
am.on_sheet_count(2,now+datetime.timedelta(seconds=1))
am.on_result("OK",tools={},now=now+datetime.timedelta(seconds=1,milliseconds=10))
am.on_result("OK",tools={},now=now+datetime.timedelta(seconds=1,milliseconds=20))
am.end_batch("t")
time.sleep(3.5)
time.sleep(0.5)
pf=list(am.pending_final)+[x for x in fin]
f1=[x for x in pf if x["seq"]==1]; f2=[x for x in pf if x["seq"]==2]
check(f1 and not f1[0]["ng"],"前角照片的糊面 NG、後角照片的糊面 NG 都不算 → 第 1 張 OK %s"%f1)
check(f2 and f2[0]["unchecked"],"只收到 2 張照片 → 未檢查 %s"%f2)
r=iv4.parse_result("RT,01234,NG,01,OK,0000080,02,NG,0021500")   # 手冊 9-161 頁的範例
check(r["no"]==1234 and r["judge"]=="NG" and r["tools"]=={"01":"OK","02":"NG"} and r["values"]==["80","21500"],"IV4 標準格式解析 %s"%r)
print("全部通過：%d 項"%ok)
