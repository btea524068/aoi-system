import sys,os,time
sys.path.insert(0,os.environ.get("DAQ4","/home/claude/daq4"))
import plcnet, sim_mc
ok=0
def check(c,msg):
    global ok
    if not c: print("FAIL",msg); sys.exit(1)
    ok+=1; print("  OK",msg)
def roundtrip(client, mem, label):
    mem.write("D",100,[1234,5678],record=False)
    check(client.read("D",100,2)==[1234,5678], label+" 讀字")
    client.write_words("D",200,[7,0x8001])
    check(mem.read("D",200,2)==[7,0x8001], label+" 寫字")
    mem.write("M",10,[1,0,1],record=False)
    check(client.read("M",10,3)==[1,0,1], label+" 讀位元")
    client.write_bits("M",20,[1,1,0,1])
    check(mem.read("M",20,4)==[1,1,0,1], label+" 寫位元")
# TCP
for proto,port in (("slmp",15000),("mc1e",15001)):
    mem=sim_mc.Memory("fx5"); sim_mc.start_server(mem,proto,port,"127.0.0.1")
    c,link=plcnet.make_client({"proto":proto,"model":"fx5","ip":"127.0.0.1","port":port},1.0); link.open()
    roundtrip(c,mem,proto)
    mem.write("X",0o17,[1],record=False)
    p=plcnet.PlcBook([{"id":"a","name":"A","model":"fx5","proto":proto,"ip":"127.0.0.1","port":port}]).point("X17","bit")
    check(p["addr"]==15 and c.read("X",15,1)==[1], proto+" X17 八進位")
mem=sim_mc.Memory(); sim_mc.start_server(mem,"mbtcp",15002,"127.0.0.1")
c,link=plcnet.make_client({"proto":"mbtcp","model":"modbus","ip":"127.0.0.1","port":15002,"station":1},1.0); link.open()
mem.write("holding",150,[42],record=False); check(c.read("holding",150,1)==[42],"MODBUS/TCP 讀")
c.write_bits("coil",3,[1]); check(mem.read("coil",3,1)==[1],"MODBUS/TCP 寫線圈")
# serial
for proto,frame,sm in (("mc4c",4,True),("mc4c",1,True),("mc4c",5,True),("mc4c",5,False),("mc1c",4,True),("mc1c",1,False),("mbrtu",0,False)):
    mem=sim_mc.Memory("fx5")
    plcnet.SERIAL_FACTORY=sim_mc.FakeSerial(mem,proto,frame,sm)
    c,link=plcnet.make_client({"proto":proto,"model":"fx5","com":"COM3","station":1,"frame":frame,"sum":sm},0.5); link.open()
    lab="%s 格式%s 和校驗%s"%(proto,frame,"有" if sm else "無")
    if proto=="mbrtu":
        mem.write("holding",5,[99,98],record=False); check(c.read("holding",5,2)==[99,98],lab+" 讀")
        c.write_words("holding",9,[1,2]); check(mem.read("holding",9,2)==[1,2],lab+" 寫")
    else:
        roundtrip(c,mem,lab)
    # DLE 跳脫
    if frame==5:
        mem.write("D",16,[0x1010],record=False); check(c.read("D",16,1)==[0x1010],lab+" 資料含 DLE")
        c.write_words("D",0x10,[0x1003]); check(mem.read("D",16,1)==[0x1003],lab+" 寫含 DLE ETX")
# 格式 5 加強測試（阿量現有客戶用這個）
for rid in (True, False):
    mem=sim_mc.Memory("fx5"); fs=sim_mc.FakeSerial(mem,"mc4c",5,True); fs.f5_no_rid=not rid
    plcnet.SERIAL_FACTORY=fs
    c,link=plcnet.make_client({"proto":"mc4c","model":"fx5","com":"COM3","station":16,"frame":5,"sum":True},0.5); link.open()
    lab="格式5 %s FFFFH 回應碼"%("有" if rid else "沒有")
    mem.write("D",300,list(range(0x1000,0x1000+8)),record=False)
    check(c.read("D",300,8)==list(range(0x1000,0x1000+8)),lab+" 站號 16（0x10）讀 8 字")
    vals=[0x10]*16; c.write_words("D",500,vals); check(mem.read("D",500,16)==vals,lab+" 寫 16 個 0x10")
    bits=[1,0]*20; c.write_bits("M",0o20 if False else 16,bits); check(mem.read("M",16,40)==bits,lab+" 寫 40 個位元")
# 和校驗錯 → PLC 回錯誤碼 → 程式要報錯不能當成資料
mem=sim_mc.Memory("fx5"); fs=sim_mc.FakeSerial(mem,"mc4c",5,True); plcnet.SERIAL_FACTORY=fs
c,link=plcnet.make_client({"proto":"mc4c","model":"fx5","com":"COM3","station":1,"frame":5,"sum":True},0.5); link.open()
orig=plcnet._sum2; plcnet._sum2=lambda b: b"00"
try:
    c.read("D",0,1); check(False,"格式5 和校驗錯要報錯")
except (plcnet.PlcError,plcnet.CommError) as e:
    check(True,"格式5 和校驗錯 → 報錯：%s"%e)
plcnet._sum2=orig
# 對照 FX5 MELSEC 通信協議篇的範例封包（逐 byte）
class _L:
    def __init__(self, resp=b""): self.sent=b""; self.resp=resp
    def flush(self): pass
    def send(self, b): self.sent=b
    def recv_until(self, done, maxlen=4096):
        assert done(self.resp); return self.resp
ex = bytes.fromhex("1002120 0F80500FFFF03000001040100400000 9C05001003 4637".replace(" ",""))
L1=_L(); c=plcnet.Mc4cClient(L1,"fx5",station=5,frame=5,use_sum=True)
try: c.read("X",0x40,5)
except Exception: pass
check(L1.sent==ex, "格式5 請求封包跟手冊範例一樣（PDF 第23頁，和校驗 F7）")
def resp(body):  # 依手冊 PDF 第19、21頁組回應：字節數＝幀識別～DLE 前、不含附加 10H；和校驗同範圍
    import struct as _s
    content = bytes([0xF8,5,0,0xFF,0xFF,0x03,0,0]) + body
    ln = _s.pack("<H", len(content)); raw = ln + content
    return bytes([0x10,0x02]) + raw.replace(b"\x10", b"\x10\x10") + bytes([0x10,0x03]) + plcnet._sum2(raw)
L2=_L(resp(bytes.fromhex("FFFF0000")+bytes.fromhex("00010011"))); c=plcnet.Mc4cClient(L2,"fx5",station=5,frame=5,use_sum=True)
check(c.read("M",100,8)==[0,0,0,1,0,0,1,1], "格式5 位元讀取 M100～M107 回應 00 01 00 11（手冊 PDF 第52頁）")
L3=_L(resp(bytes.fromhex("FFFF0000")+bytes.fromhex("1010"))); c=plcnet.Mc4cClient(L3,"fx5",station=5,frame=5,use_sum=True)
check(c.read("D",0,1)==[0x1010], "格式5 回應資料含 10H（附加代碼，手冊 PDF 第21頁例 001010H）")
L4=_L(resp(bytes.fromhex("FFFF")+bytes.fromhex("4371"))); c=plcnet.Mc4cClient(L4,"fx5",station=5,frame=5,use_sum=True)
try: c.read("D",0,1); check(False,"錯誤碼要報錯")
except plcnet.PlcError as e: check("7143" in str(e), "格式5 異常回應 FFFFH＋出錯代碼 7143H 會報錯：%s" % e)
# 軟元件檢查
bk=plcnet.PlcBook([{"id":"aoi","name":"AOI","model":"fx5","proto":"slmp"},{"id":"glue","name":"糊箱機","model":"iqr","proto":"slmp"},
  {"id":"print","name":"印刷機","model":"modbus","proto":"mbtcp","station":1}])
def bad(t,typ,w=False):
    try: bk.point(t,typ,write=w); return None
    except plcnet.DevError as e: return str(e)
check(bad("X18","bit") and "8 進位" in bad("X18","bit"),"FX5U X18 不合")
check(bad("glue:X1F","bit") is None,"iQ-R X1F 十六進位可以")
check(bad("D100","bit") is not None,"位元格子填字不合")
check(bad("M100","int16") is not None,"字格子填位元不合")
check(bad("X0","bit",True) is not None,"寫入格子不能用 X")
check(bad("print:D150","int16") is not None,"MODBUS 不能用 D150")
check(bad("print:40151","int16") is None and bk.point("print:40151","int16")["addr"]==150,"MODBUS 40151 → 150")
check(bad("print:30001","int16",True) is not None,"3xxxx 只讀不能寫")
check(bad("ZR10","int16") is not None,"FX5U 沒有 ZR")
check(bad("glue:ZR10","int16") is None,"iQ-R ZR 可以")
check(bad("nope:D1","int16") is not None,"找不到 PLC")
pl=bk.plan([bk.point("D100","int16"),bk.point("D101","int32"),bk.point("glue:D400","uint16"),bk.point("M5","bit"),bk.point("D900","int16")])
check(pl["aoi"]==[("D",100,3),("D",900,1),("M",5,1)] and pl["glue"]==[("D",400,1)],"批次讀取分組 %s"%pl)
print("全部通過：%d 項"%ok)
