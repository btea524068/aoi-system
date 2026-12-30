# v4.3.1：PLC 每張紙紀錄＋IV4 結果編號對位（400 張/分）
import sys,os,time,tempfile,datetime
sys.path.insert(0,os.environ.get("DAQ4","/home/claude/daq4"))
import aoi, iv4, sheetmap
ok=0
def check(c,msg):
    global ok
    if not c: print("FAIL",msg); sys.exit(1)
    ok+=1; print("  OK",msg)
# ---- 解析（手冊 9-161／9-162）
r=iv4.parse_result("RT,00007,OK,00,OK,0000099,01,OK,0000050")
check(r["no"]==7 and r["tools"]=={"00":"OK","01":"OK"},"標準格式含位置補正 00")
det="RT,00008,NG,10000000,00013,006,"+"01,OK,0000080".ljust(32)+","+"02,--,0000000".ljust(32)
r=iv4.parse_result(det)
check(r and r["no"]==8 and r["ptime"]==13 and r["prog"]==6 and r["tools"]=={"01":"OK","02":"--"},"詳細格式：處理時間、無法判定 -- %s"%r)
check(iv4.parse_result("PR,006") is None and iv4.parse_result("garbage") is None,"不是判定結果 → None")
# ---- 對位
clk=[100.0]; ev=[]
m=sheetmap.ShotMapper(ev.append,clock=lambda: clk[0])
blk=[0]*sheetmap.WORDS
state={"wr":0,"T":0,"rno":5000}   # IV4 結果編號從 5000 開始（K＝5000）
def plc_sheet(no,shots,flags=0):
    h=sheetmap.HEAD; blk[h+4:]=blk[h:-4]      # 舊的往後移（PLC 的 BMOV）
    blk[h:h+4]=[no,state["T"],shots,flags]; state["T"]+=shots; state["wr"]+=1
def iv4_judge(tools,drop=False,miss=False):
    if miss: return            # IV4 漏觸發：沒判定、編號不加
    no=state["rno"]; state["rno"]+=1
    if not drop: m.on_result({"no":no,"judge":"NG" if "NG" in tools.values() else "OK","tools":tools})
def read():
    blk[0]=state["wr"]%32768; blk[1]=state["T"]%32768
    clk[0]+=0.5
    return m.on_plc(list(blk),m.snap())
read(); read()     # 機台靜止：記下起點
FRONT={"02":"OK","03":"OK","01":"NG","04":"NG","05":"NG"}   # 前角照片：糊面、後角工具一定 NG
GLUE={"01":"OK","02":"NG","03":"NG","04":"NG","05":"NG"}
BACK={"04":"OK","05":"OK","01":"NG","02":"NG","03":"NG"}
def good_sheet(no,glue=3):
    plc_sheet(no,glue+2); iv4_judge(FRONT); [iv4_judge(GLUE) for _ in range(glue)]; iv4_judge(BACK)
for n in range(1,4): good_sheet(n)
out=read()
check(m.k==5000,"開程式後第一筆判定就對位（靜止時的 PLC 觸發數）K=%s"%m.k)
out+=read()
check(len(out)==3 and all(x["why"] is None and len(x["results"])==5 for x in out),"3 張紙各 5 張判定都對到 %s"%[x["why"] for x in out])
# 一秒內 7 張（400 張/分）
for n in range(4,11): good_sheet(n)
out=read()
check(len(out)==7 and [x["no"] for x in out]==list(range(4,11)),"一次讀到 7 張紙，一張一張分開")
# IV4 判定傳送掉一筆（結果編號跳號）
plc_sheet(11,5); iv4_judge(FRONT); iv4_judge(GLUE,drop=True); iv4_judge(GLUE); iv4_judge(GLUE); iv4_judge(BACK)
good_sheet(12)
out=read()
check(out[0]["no"]==11 and "沒收到 1 張" in (out[0]["why"] or "") and out[1]["why"] is None,"掉一筆判定 → 那張未檢查、下一張照常 %s"%[x["why"] for x in out])
# IV4 漏觸發（STR 觸發錯誤 +1）
m.on_stats({"trig_err":0})
plc_sheet(13,5); iv4_judge(FRONT); iv4_judge(GLUE,miss=True); iv4_judge(GLUE); iv4_judge(GLUE); iv4_judge(BACK)
m.on_stats({"trig_err":1})
good_sheet(14)
out=read()
check(out and out[0]["no"]==13 and out[0]["why"],"漏觸發 → 那張未檢查 %s"%[(x["no"],x["why"]) for x in out])
good_sheet(15); good_sheet(16)
out=read()
check([x["why"] for x in out]==[None,None] and m.k==4999,"漏觸發後重新對準，後面照常 K=%s"%m.k)
# PLC 排了但觸發沒到 IV4（IV4 不知道）→ 持續 d<K → 重新對位
plc_sheet(17,5); iv4_judge(FRONT,miss=True); [iv4_judge(GLUE) for _ in range(3)]; iv4_judge(BACK)
def timed(no):      # 照 400 張/分的時間：照片間隔 12 ms，紙跟紙空 95 ms
    plc_sheet(no,5)
    for t in (FRONT,GLUE,GLUE,GLUE,BACK): clk[0]+=.012; iv4_judge(t)
    clk[0]+=.095
for i in range(14):
    timed(100+i); m.on_plc([state["wr"],state["T"]]+blk[2:],m.snap())
check(m.k==4998,"觸發沒到 IV4 → 看空檔位置，10 張內重新對位 K=%s"%m.k)
check(any("1 次沒到 IV4" in e for e in ev),"事件紀錄有寫")
# 對位中途開始（機台已在跑）
m2=sheetmap.ShotMapper(ev.append,clock=lambda: clk[0])
check(m2.k is None,"新開始還沒對位")
# ---- AoiManager 判定
d=tempfile.mkdtemp(); E=lambda *a: None
root={"tools":{"enabled":True,"unchecked":"alarm","rows":[{"name":"前角","order":"first","tools":["02","03"]},{"name":"糊面","order":"middle","tools":["01"]},{"name":"後角","order":"last","tools":["04","05"]}]},"aoi":{"ftp_ng_only":True}}
am=aoi.AoiManager(lambda: root["aoi"],d,E,lambda: [],get_root=lambda: root)
am.mapped=True
fin=[]; am.on_sheet_final=fin.append
am.start_batch("t")
# IV4 綜合判定＝「任一位置的工具全 OK」（IV4 設定說明第 X 步），好的照片不會傳 FTP
G=lambda t,ks: all(t.get(k)=="OK" for k in ks)
R=lambda t: {"judge":"OK" if (G(t,["02","03"]) or G(t,["01"]) or G(t,["04","05"])) else "NG","tools":t}
s=am.on_mapped({"no":1,"flags":0,"results":[R(FRONT),R(GLUE),R(GLUE),R(BACK)],"why":None})
check(not s.ng and not s.seq_err,"前角／糊面／後角各看自己的工具 → OK")
bad=dict(FRONT,**{"02":"NG"})
s=am.on_mapped({"no":2,"flags":0,"results":[R(bad),R(GLUE),R(BACK)],"why":None})
check(s.ng and s.ng_pos==["前角"],"前角切壞（02 NG）→ NG、位置前角")
s=am.on_mapped({"no":3,"flags":1,"results":[R(FRONT),R(GLUE),R(BACK)],"why":None})
check(s.ng and "糊面長度" in s.ng_pos and "糊面比設定長" in s.plc_ng,"PLC 糊面太長 → NG 就算 IV4 都 OK")
s=am.on_mapped({"no":4,"flags":0,"results":[R(dict(FRONT,**{"03":"--"})),R(GLUE),R(BACK)],"why":None})
check(s.seq_err and "無法判定" in s.seq_err and s.counted=="SEQ","工具 -- 無法判定 → 未檢查，不算 OK")
s=am.on_mapped({"no":5,"flags":0,"results":[],"why":None})
check(s.seq_err and s.counted=="SEQ","沒拍到照片 → 未檢查")
s=am.on_mapped({"no":6,"flags":0,"results":[R(FRONT),None,R(BACK)],"why":"IV4 判定沒收到 1 張"})
check(s.counted=="SEQ","少一張判定 → 未檢查")
c=am.batch_counts
check(c.get("ok")==1 and c.get("ng")==2 and c.get("seq")==3,"本批數量 OK1 NG2 未檢查3 %s"%c)
# NG 照片：先到先放著，紙對好再歸
check(len(am.photo_slots["NG"])==2,"只有前角切壞、前角無法判定的照片在等 NG 照片 %d"%len(am.photo_slots["NG"]))
am.photo_slots["NG"].clear()
am.on_file("/IV4/a_NG.jpg",b"\xff\xd8x")
check(len(am.photo_hold["NG"])==1,"照片先到 → 先放著")
s=am.on_mapped({"no":7,"flags":0,"results":[R(bad),R(GLUE),R(BACK)],"why":None})
check(len(s.photos)==1 and not am.photo_hold["NG"],"紙對好 → NG 照片歸到這張紙")
s=am.on_mapped({"no":8,"flags":0,"results":[R(bad),R(GLUE),R(BACK)],"why":None})
am.on_file("/IV4/b_NG.jpg",b"\xff\xd8y")
check(len(s.photos)==1,"照片後到 → 直接歸到等照片的那張")
am.shutdown()
print("全部通過：%d 項"%ok)
