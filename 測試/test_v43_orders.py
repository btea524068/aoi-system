import sys,os,json,tempfile
sys.path.insert(0,os.environ.get("DAQ4","/home/claude/daq4"))
import orders
custs=lambda o: o.snapshot()["customers"]
facs=lambda o,c: next(x for x in o.snapshot()["customers"] if x["id"]==c)["factories"]
ok=0
def check(c,msg):
    global ok
    if not c: print("FAIL",msg); sys.exit(1)
    ok+=1; print("  OK",msg)
d=tempfile.mkdtemp(); p=os.path.join(d,"orders.json")
old={"customers":[
 {"id":"c1","name":"正隆紙業","factory":"苗栗廠","note":"","created":"2026-12-01","versions":[{"name":"A1","note":"","created":"2026-12-01","recipe":{"program":3}}],"photo_name":{"mode":"custom","prefix":"正隆"}},
 {"id":"c2","name":"正隆紙業","factory":"桃園廠","note":"x","created":"2026-12-02","versions":[{"name":"A1","note":"","created":"2026-12-02"},{"name":"B2","note":"","created":"2026-12-02"}]},
 {"id":"c3","name":"大成紙器","factory":"","note":"","created":"2026-12-03","versions":[]}],
 "current":{"cid":"c2","version":"B2"},"next_id":4}
json.dump(old,open(p,"w"),ensure_ascii=False)
ev=[]
ob=orders.OrderBook(p,lambda m,c="": ev.append(m))
cs=custs(ob)
check(len(cs)==2 and cs[0]["name"]=="正隆紙業" and len(cs[0]["factories"])==2 and sum(f["versions"] for f in cs[0]["factories"])==3,"同名客戶合併：正隆紙業 2 廠 3 版號")
check(facs(ob, cs[1]["id"])[0]["name"]==orders.NO_FACTORY,"沒填廠 →（不分廠）")
cur=ob.current()
check(cur["customer"]=="正隆紙業" and cur["factory"]=="桃園廠" and cur["version"]=="B2","目前選用跟著升級 %s"%cur)
fs=facs(ob, cs[0]["id"]); fm=[f for f in fs if f["name"]=="苗栗廠"][0]
check(ob.get_recipe(fm["id"],"A1")["program"]==3,"配方跟著廠＋版號")
check(fm["photo_name"].get("prefix")=="正隆","照片檔名綁到廠")
check(os.path.exists(p+".v42.bak") and any("升級" in m for m in ev),"原檔另存 .v42.bak、寫事件")
ob2=orders.OrderBook(p)
check(ob2.current()==cur,"重開後一樣")
fid=cur["fid"]
for i in range(45): ob.add_version(fid,"V%02d"%i,"",paper=800+i)
r=ob.versions(fid)
check(r["total"]==47 and len(r["items"])==30 and r["items"][0]["name"]=="V44","預設新→舊、先給 30 個")
r2=ob.versions(fid,offset=30)
check(len(r2["items"])==17,"往下捲再載入其餘 17 個")
check(ob.versions(fid,sort="az")["items"][0]["name"]=="A1","版號 A→Z")
check(ob.versions(fid,sort="old")["items"][0]["name"]=="B2","舊→新")
check(ob.versions(fid,q="v1")["total"]==10,"打字搜尋版號")
ob.select_version("V03"); check(ob.current()["paper"]==803.0,"選用版號帶出紙幅")
try: ob.add_version(fid,"v03"); dup=False
except orders.OrderError: dup=True
check(dup,"同一廠版號不能重複（大小寫一樣）")
check(ob.add_version(fm["id"],"B2")=="B2","不同廠可以有一樣版號")
try: ob.add_version(fid,"Z",paper=20); bad=False
except orders.OrderError: bad=True
check(bad,"紙幅超出範圍擋下")
ob.select_customer(cs[1]["id"]); c=ob.current()
check(c["fid"]!="" and c["version"]=="","客戶只有一個廠 → 自動選那個廠")
try: ob.select_factory(fid); bad=False
except orders.OrderError: bad=True
check(bad,"廠不屬於目前客戶不能選")
f=ob.quick("新客戶","一廠","X1",paper=500)
c=ob.current(); check(c["customer"]=="新客戶" and c["factory"]=="一廠" and c["paper"]==500,"新增對話框一次存三層")
try: ob.delete_factory(c["fid"]); bad=False
except orders.OrderError: bad=True
check(bad,"選用中的廠不能刪")
print("全部通過：%d 項"%ok)
