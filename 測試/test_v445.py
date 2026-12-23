# v4.4.5：三菱可選 MODBUS/TCP、SLMP UDP，連不上時說清楚原因
# python test_v445.py          單元測試
# python test_v445.py mbtcp    test_v444 整套改走 MODBUS/TCP（slmpu＝改走 SLMP UDP）
import os,sys,socket,struct,threading,time
D=os.environ.get("DAQ4","/home/claude/daq4"); sys.path.insert(0,D)
import plcnet, sim_mc, core, sim_plc
# FX5U 出廠分配，照《FX5 用戶手冊(MODBUS通訊篇)》PDF 55 另外打一份，不用程式裡那張
FX5={"input":[(0,0x400,"X")],"coil":[(0,0x400,"Y"),(0x2000,7680,"M"),(0x5000,2048,"SM"),(0x5800,7680,"L"),(0x7800,256,"B"),(0x9800,128,"F")],
     "holding":[(0,8000,"D"),(0x5000,10000,"SD"),(0x7800,512,"W")]}
class Bad(Exception): pass
class View:
    """把三菱記憶體用 MODBUS 位址讀寫；沒分配的位址回例外 2，跟實機一樣"""
    def __init__(s,mem): s.m=mem; s.requests=0; s.bad=0
    def _at(s,t,a,n):
        for st,c,d in FX5.get(t,[]):
            if st<=a and a+n<=st+c: return d,a-st
        s.bad+=1; raise Bad()
    def read(s,t,a,n): d,x=s._at(t,a,n); return s.m.read(d,x,n)
    def write(s,t,a,v): d,x=s._at(t,a,len(v)); s.m.write(d,x,v)
_h=sim_mc.handle_modbus_pdu
def h(mem,pdu):
    try: return _h(mem,pdu)
    except Bad: return bytes([pdu[0]|0x80,2])
sim_mc.handle_modbus_pdu=h
def udp(mem,port,drop=None):
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(("127.0.0.1",port))
    def run():
        while True:
            q,a=s.recvfrom(4096)
            if drop and drop.pop(q[11:13],None): continue
            s.sendto(sim_mc.handle_3e(mem,q),a)
    threading.Thread(target=run,daemon=True).start()
if len(sys.argv)>1:
    pr=sys.argv[1]; views=[]
    def start(host,a,g,p):
        for m,port in ((sim_plc.AOI,a),(sim_plc.GLUE,g)):
            if pr=="mbtcp": v=View(m); views.append(v); sim_mc.start_server(v,"mbtcp",port,host)
            else: udp(m,port)
    sim_plc.start=start; dc=core.default_config
    def dcf():
        c=dc()
        for x in c["plcs"][:2]: x["proto"]=pr
        return c
    core.default_config=dcf
    ex=os._exit
    def fin(c):
        print("%s：讀到沒分配的位址 %d 次"%(pr,sum(v.bad for v in views)),flush=True); ex(c or (1 if any(v.bad for v in views) else 0))
    os._exit=fin
    exec(compile(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"test_v444.py"),encoding="utf-8").read(),"test_v444","exec"))
ok=0
def check(c,m):
    global ok
    if not c: print("FAIL",m); os._exit(1)
    ok+=1; print("  OK",m)
dm=core.DeviceMap(core.DEFAULT_DEVICE_MAP); P=lambda **k: dict({"id":"a","name":"AOI","model":"fx5","proto":"mbtcp","ip":"127.0.0.1"},**k)
bk=plcnet.PlcBook([P(port=1)],dm); check(not bk.check(),"三菱 FX5U 可以選 MODBUS/TCP"); check(not plcnet.PlcBook([P(port=1,model="iqr")],dm).check(),"R04EN 也可以")
for t,ty,sp,ad in (("D400","float32","holding",400),("M400","bit","coil",0x2190),("X17","bit","input",15),("Y10","bit","coil",8),("SM400","bit","coil",0x5190),("SD4538","int16","holding",0x5000+4538),("B1F","bit","coil",0x781F),("40101","int16","holding",100)):
    p=bk.point(t,ty); check((p["space"],p["addr"],p["device"])==(sp,ad,t),"%s → %s %04X"%(t,sp,ad))
check(plcnet.PlcBook([P(port=1,model="iqr")],dm).point("X1F","bit")["addr"]==31,"iQ-R 的 X 是 16 進位")
def err(f):
    try: f()
    except plcnet.DevError as e: return str(e)
check("分配表沒有 R" in (err(lambda: bk.point("R0","int16")) or ""),"R 沒分配 → 說清楚"); check("超出" in (err(lambda: bk.point("M7680","bit")) or ""),"M7680 超出分配"); check(err(lambda: bk.point("X0","bit",write=True)),"X 不能寫"); check(err(lambda: bk.point("D0","bit")),"D 填在位元格 → 擋")
m=sim_mc.Memory("fx5"); sim_mc.start_server(View(m),"mbtcp",16100,"127.0.0.1"); m.set("D",400,1234); m.set("X",15,1)
c,l=plcnet.make_client(P(port=16100),1); l.open(); check(c.read("holding",400,1)==[1234] and c.read("input",15,1)==[1],"讀 D400、X17")
c.write_bits("coil",0x2001,[1]); c.write_words("holding",402,[1,2]); check(m.get("M",1)==1 and m.read("D",402,2)==[1,2],"寫 M1、D402")
u=sim_mc.Memory("fx5"); u.set("D",10,77); drop={}; udp(u,16101,drop); c,l=plcnet.make_client(P(port=16101,proto="slmpu"),.4); l.open()
check(c.read("D",10,1)==[77] and len(c.read("D",0,960))==960,"SLMP UDP 讀 1 個字、960 個字"); drop[b"\x01\x04"]=1; check(c.read("D",10,1)==[77],"UDP 掉一個封包 → 自動再問一次"); c.write_words("D",20,[5]); check(u.get("D",20)==5,"UDP 寫")
# 連不上的說明
r=plcnet.test_connect(P(port=16109,proto="slmp"),.5)[1]; check("沒有開埠 16109" in r,r)
s=socket.socket(); s.bind(("127.0.0.1",0)); s.listen(5); QP=s.getsockname()[1]; mode=["close"]
def srv():
    keep=[]
    while True:
        k,_=s.accept()
        if mode[0]=="close": k.recv(100); k.close()
        elif mode[0]=="full": k.close()
        elif mode[0]=="rst": k.setsockopt(socket.SOL_SOCKET,socket.SO_LINGER,struct.pack("ii",1,0)); k.close()
        else: keep.append(k)
threading.Thread(target=srv,daemon=True).start()
for md,w in (("close","收到資料後才切斷"),("full","一接上就切斷"),("rst","一接上就切斷"),("mute","沒有回應")):
    mode[0]=md; r=plcnet.test_connect(P(port=QP,proto="slmp"),.5); check(not r[0] and w in r[1],r[1])
print("全部通過：%d 項"%ok); os._exit(0)
