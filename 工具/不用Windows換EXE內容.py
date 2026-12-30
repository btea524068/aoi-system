# -*- coding: utf-8 -*-
"""保留 v4.4.7 EXE（Windows 做的）的執行環境，只換我們自己的程式和畫面檔"""
import sys, struct, zlib, marshal, os, subprocess, datetime, ast, io, zipfile
R="/home/claude/aoi-system"; CK=struct.Struct('!8sIIII64s'); TE=struct.Struct('!IIIIBc')
def parse(b):
    c=b.rfind(b'MEI\014\013\012\013\016'); mg,ln,to,tl,pv,lib=CK.unpack(b[c:c+CK.size]); st=c+CK.size-ln; p=st+to; e=p+tl; L=[]
    while p<e:
        n,off,cl,ul,fl,tc=TE.unpack(b[p:p+TE.size]); L.append([b[p+TE.size:p+n],b[st+off:st+off+cl],ul,fl,tc]); p+=n
    return b[:st],L,(mg,pv,lib),b[c+CK.size:]
def build(pre,L,ck,tail):
    o=b''; t=b''
    for nm,d,ul,fl,tc in L: t+=TE.pack(TE.size+len(nm),len(o),len(d),ul,fl,tc)+nm; o+=d
    return pre+o+t+CK.pack(ck[0],len(o)+len(t)+CK.size,len(o),len(t),ck[1],ck[2])+tail
def pyz(d):
    to=struct.unpack('!i',d[8:12])[0]; return d[:8],d[12:17],marshal.loads(d[to:]),d
def repyz(h,ex,toc,d,new):
    o=h+b'\0'*4+ex; T=[]
    for n,(k,p,l) in toc:
        x=new.get(n); x=d[p:p+l] if x is None else x; T.append((n,(k,len(o),len(x)))); o+=x
    return o[:8]+struct.pack('!i',len(o))+o[12:]+marshal.dumps(T)
def src(rev,f): return subprocess.check_output(["git","-C",R,"show",rev+":程式碼/daq4/"+f])
def code(rev,f): return marshal.dumps(compile(src(rev,f),f,"exec",dont_inherit=True,optimize=0))
old=open("old.exe","rb").read(); pre,L,ck,tail=parse(old)
assert build(pre,L,ck,tail)==old; print("原樣重包：跟 v4.4.7 EXE 每個位元組都一樣")
z=next(x for x in L if x[4]==b'z'); h,ex,toc,d=pyz(z[1]); r=repyz(h,ex,toc,d,{}); t=struct.unpack('!i',d[8:12])[0]
print(t,len(d),struct.unpack('!i',r[8:12])[0],len(r),r[:t]==d[:t],marshal.loads(r[t:])==toc,next((i for i in range(min(len(r),len(d))) if r[i]!=d[i]),None))
assert r[:t]==d[:t] and marshal.loads(r[t:])==toc; print("程式庫原樣重包：內容一樣（只有目錄的編碼寫法不同）")
ours=[n for n,_ in toc if n+".py" in subprocess.check_output(["git","-C",R,"-c","core.quotepath=false","ls-tree","-r","--name-only","b40ae50"]).decode().replace("程式碼/daq4/","").split("\n")]; pos=dict(toc)
norm=lambda c:(c.co_code,c.co_names,c.co_varnames,tuple(norm(k) if hasattr(k,"co_code") else repr(k) for k in c.co_consts))
def get(n): _,p,l=pos[n]; return marshal.loads(zlib.decompress(d[p:p+l]))
bad=[n for n in ours if norm(get(n))!=norm(marshal.loads(code("b40ae50",n+".py")))]; print("EXE 裡 %d 個程式跟 v4.4.7 原始碼編譯結果比對，不同："%len(ours),bad); assert not bad
m=next(x for x in L if x[0].rstrip(b'\0')==b'main'); assert norm(marshal.loads(zlib.decompress(m[1])))==norm(marshal.loads(code("b40ae50","main.py")))
# 新程式用到的模組，執行環境裡都要有
have={n for n,_ in toc}|set(sys.builtin_module_names)|{x[0].rstrip(b'\0').decode().split('\\')[-1].split('.')[0] for x in L}; b=next(x for x in L if x[0].startswith(b'base_library.zip')); have|={n.split('/')[0].split('.')[0] for n in zipfile.ZipFile(io.BytesIO(zlib.decompress(b[1]) if b[3] else b[1])).namelist()}
imp=set()
for n in ours+["main"]:
    for a in ast.walk(ast.parse(src("HEAD",n+".py"))):
        if isinstance(a,ast.Import): imp|={x.name for x in a.names}
        elif isinstance(a,ast.ImportFrom) and not a.level: imp.add(a.module)
print("找不到的模組：",sorted(i for i in imp if i not in have and i.split('.')[0] not in have))
st=datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
new={n:zlib.compress(code("HEAD",n+".py"),6) for n in ours if n!="build_info"}; new["build_info"]=zlib.compress(marshal.dumps(compile("BUILD_DATE = %r\n"%st,"build_info.py","exec")),6)
for x in L:
    n=x[0].rstrip(b'\0').decode()
    if x[4]==b'z': x[1]=repyz(h,ex,toc,d,new); x[2]=len(x[1])
    elif n=="main": r=code("HEAD","main.py"); x[1]=zlib.compress(r,9) if x[3] else r; x[2]=len(r)
    elif n.startswith("ui\\") or n=="app.ico": r=src("HEAD",n.replace("\\","/")); x[1]=zlib.compress(r,9) if x[3] else r; x[2]=len(r)
o=bytearray(build(pre,L,ck,tail)); pe=struct.unpack_from('<I',o,0x3c)[0]; cs=pe+88; oldcs=struct.unpack_from('<I',old,cs)[0]
def csum(b):
    b=bytearray(b); struct.pack_into('<I',b,cs,0); n=len(b); b+=b'\0'*(n%2); import array; s=sum(array.array('H',bytes(b)))
    while s>>16: s=(s&0xffff)+(s>>16)
    return s+n
assert csum(old)==oldcs; struct.pack_into('<I',o,cs,csum(o)); print("PE 檢查碼算法跟原本一致，已更新")
assert not tail or print("尾端資料",len(tail)) is None
f="AOI生產優化系統_v4.4.8.exe"; open(f,"wb").write(o)
# 回讀核對
_,L2,_,_=parse(bytes(o)); z=next(x for x in L2 if x[4]==b'z'); h,ex,toc,d=pyz(z[1]); pos=dict(toc)
assert all(norm(get(n))==norm(marshal.loads(code("HEAD",n+".py"))) for n in ours if n!="build_info"); print("v4.4.8 EXE 回讀：%d 個程式都是新版；大小 %.1f MB"%(len(ours),len(o)/1e6))
