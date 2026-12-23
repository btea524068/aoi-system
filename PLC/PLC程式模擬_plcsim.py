# -*- coding: utf-8 -*-
"""直接執行「要貼進 GX Works3 的那份 ST 檔」，加上計長輪、光電 X5、DHSCS/DHSCR 的行為。
手冊行為：比較值與執行條件在那次掃描的 END 才生效（應用篇 PDF 288）；最多同時 32 個（PDF 289）；
用 DHCMOV 改計數值時不做比較（PDF 286）；DI～EI 之間的中斷等 EI 才執行（指令篇 PDF 432）。
用法：python PLC程式模擬_plcsim.py（不用參數，讀同一個資料夾的 1～5）"""
import re, sys, random, math

INT = {"字[有符号]": 16, "双字[有符号]": 32}
def load(path):
    """path＝PLC 資料夾：一個程式一個檔"""
    import glob, os
    rd = lambda pat: open(glob.glob(os.path.join(path, pat))[0], encoding="utf-8-sig").read()
    return {"標籤表": rd("1_*.txt") + "\n" + rd("2_*.txt"), "BeltSeat": rd("3_*.txt"), "AoiFilmingTrg": rd("4_*.txt"), "EncOrigin": rd("5_*.txt")}

class ST:
    """ST 文字 → Python；用到沒宣告的標籤、不認得的指令會直接報錯"""
    FN = {"DHCMOV": 4, "RFS": 3, "BMOV": 4, "DHSCS": 4, "DHSCR": 4, "EI": 1, "DI": 1}
    CONV = {"REAL_TO_DINT", "DINT_TO_REAL", "DINT_TO_INT"}
    def __init__(s, types): s.types = types
    def expr(s, e):
        e = re.sub(r"\bK(-?\d+)\b", r"\1", e); e = e.replace("<>", " != ")
        e = re.sub(r"(?<![<>!:=])=(?!=)", " == ", e)
        out = []
        for tk in re.findall(r"\d+\.\d+|\d+|[A-Za-z_][\w.]*|==|!=|<=|>=|\S|\s", e):
            u = tk.upper()
            if u in ("AND", "OR", "NOT"): out.append(" " + u.lower() + " ")
            elif u in ("TRUE", "FALSE"): out.append(u.capitalize())
            elif u in s.CONV: out.append("F." + u)
            elif re.match(r"[A-Za-z_]", tk):
                if tk not in s.types and not tk.startswith("fb"): raise SystemExit("沒宣告的標籤：" + tk)
                out.append('g["%s"]' % tk)
            elif tk == "/": out.append("|D|")
            else: out.append(tk)
        r = "".join(out)
        return r.replace("|D|", "/F.d/") if "|D|" in r else r
    def comp(s, name, text):
        text = re.sub(r"//[^\n]*", "", text)
        stm = []; buf = ""
        for tk in re.split(r"(;|\bTHEN\b|\bELSE\b)", text):
            if tk == ";": stm.append(buf.strip()); buf = ""
            elif tk == "THEN": stm.append(buf.strip() + " THEN"); buf = ""
            elif tk == "ELSE": assert not buf.strip(), buf; stm.append("ELSE")
            else: buf += tk
        assert not buf.strip(), "結尾少分號：" + buf
        py = ["def %s(g,F):" % name, " yield"]; ind = 1; s.n = 0
        for x in stm:
            x = " ".join(x.split()); p = " " * ind
            if m := re.fullmatch(r"IF ?(.*) THEN", x): py.append(p + "if %s:" % s.expr(m[1]).strip()); ind += 1; py.append(" " * ind + "pass")
            elif m := re.fullmatch(r"ELSIF ?(.*) THEN", x): py.append(" " * (ind - 1) + "elif %s:" % s.expr(m[1]).strip()); py.append(p + "pass")
            elif x == "ELSE": py.append(" " * (ind - 1) + "else:"); py.append(p + "pass")
            elif x == "END_IF": ind -= 1
            elif m := re.fullmatch(r"fbBeltNowSeat\(\)", x): py.append(p + "F.belt()")
            elif m := re.fullmatch(r"(fb\w+)\(CLK:= ?(\w+)\)", x): py.append(p + 'F.rtrig("%s",g["%s"])' % (m[1], m[2]))
            elif m := re.fullmatch(r"bEno := ([A-Z]+)\((.*)\)", x):
                a = [y.strip() for y in m[2].split(",")]
                if m[1] not in s.FN or len(a) != s.FN[m[1]]: raise SystemExit("指令或參數數量不對：" + x)
                last = a[-1] if m[1] != "RFS" else a[1]
                args = [s.expr(y) if not re.fullmatch(r"S?D\d+", y) else '"%s"' % y for y in a]
                if m[1] in ("DHCMOV",): args[3] = '"%s"' % a[3]
                if m[1] in ("DHSCS", "DHSCR"):
                    assert a[3] == "opAOICamraTrg" and a[2] == "K1"; args[3] = '"Y0"'
                py.append(p + "F.%s(%s)" % (m[1], ",".join(args)))
            elif m := re.fullmatch(r"(\w+) ?:= ?(.*)", x):
                if m[1] not in s.types: raise SystemExit("沒宣告的標籤：" + m[1])
                py.append(p + 'g["%s"]=F.put("%s",%s)' % (m[1], m[1], s.expr(m[2])))
            else: raise SystemExit("看不懂的寫法：" + x)
            py.append(" " * ind + "yield")
        assert ind == 1, "IF／END_IF 不成對"
        d = {}; exec("\n".join(py), d); return d[name]

class Div:  # DINT 除法：往 0 捨去；有小數就用實數除法
    def __rtruediv__(s, a): return Num(a)
class Num:
    def __init__(s, a): s.a = a
    def __truediv__(s, b):
        if isinstance(s.a, float) or isinstance(b, float): return s.a / b
        q = abs(s.a) // abs(b); return q if (s.a >= 0) == (b >= 0) else -q

class PLC:
    d = Div()
    def __init__(s, path, seed=1):
        sec = load(path); s.types = {}; s.dev = {}
        for l in sec["標籤表"].splitlines():
            c = l.lstrip("/").split("\t")
            if len(c) >= 4: s.types[c[0].strip()] = c[1].strip(); s.dev[c[0].strip()] = c[2].strip()
        s.types.pop("名稱", None); s.dev.pop("名稱", None)
        for n, t in dict(EabSenAndCamera="单精度实数", EabCameraSize="单精度实数", EabNowLs="单精度实数", EabGlueLen="单精度实数",
                         dCntNow="双字[有符号]", dMinPitchPulse="双字[有符号]", bNewSheet="位", bWaitFirst="位", mAOIStartBtn="位",
                         mAOIStopBtn="位", mLenOriginBtn="位", opAOICamraTrg="位", inPapperInSen="位", SM400="位", bEno="位").items(): s.types[n] = t
        s.g = {n: (0.0 if "实数" in t else False if t == "位" else 0) for n, t in s.types.items()}
        s.g["SM400"] = True
        st = ST(s.types)
        s.belt_p = st.comp("belt_p", sec["BeltSeat"]); s.film_p = st.comp("film_p", sec["AoiFilmingTrg"]); s.enc_p = st.comp("enc_p", sec["EncOrigin"])
        s.D = [0] * 2000; s.cnt = 12345; s.ei = False; s.pend = False; s.cmp_new = []; s.cmp = {}; s.x5 = False; s.shots = []; s.y0 = False
        s.old = {}; s.err = []; s.maxcmp = 0; s.stime = []; s.snap = []
    # ---- 指令
    def put(s, n, v):
        t = s.types[n]
        if t in INT:
            assert isinstance(v, int) and not isinstance(v, bool), (n, v)
            b = INT[t]; v = (v + (1 << b - 1)) % (1 << b) - (1 << b - 1)
        elif t == "单精度实数": assert isinstance(v, float), (n, v)
        else: assert isinstance(v, bool), (n, v)
        if n == "opAOICamraTrg": s.y0 = v
        return v
    def REAL_TO_DINT(s, v): assert isinstance(v, float); return int(math.floor(abs(v) + .5)) * (1 if v >= 0 else -1)
    def DINT_TO_REAL(s, v): return float(v)
    def DINT_TO_INT(s, v): assert -32768 <= v <= 32767, v; return v
    def belt(s): pass
    def rtrig(s, n, c): s.g[n + ".Q"] = c and not s.old.get(n, False); s.old[n] = c
    def EI(s, en): s.ei = True
    def DI(s, en): s.ei = False
    def RFS(s, en, a, n): s.g["inPapperInSen"] = s.x5
    def DHCMOV(s, en, a, n, d):
        v = s.cnt if a == "SD4500" else a
        if d == "SD4500": s.cnt = v
        else: s.g[d] = v
    def sync(s, w):
        for n, dv in s.dev.items():
            if s.types[n] == "字[有符号]" and re.fullmatch(r"D1[1-2]\d\d", dv):
                i = int(dv[1:])
                if w: s.D[i] = s.g[n]
                else: s.g[n] = s.D[i]
    def BMOV(s, en, a, n, d):
        s.sync(True); i, j = int(a[1:]), int(d[1:]); s.D[j:j + n] = s.D[i:i + n]; s.sync(False)
    def DHSCS(s, en, v, ch, y): en and s.cmp_new.append((v, True))
    def DHSCR(s, en, v, ch, y): en and s.cmp_new.append((v, False))

def run(path, spm=400.0, sheets=100, flap=350.0, flaps=None, pitch=953.0, blobs=None, scan=4.0, delay_ms=2.6, comp=2.6, cam=300.0,
        step=75.0, gset=0.0, tol=20.0, minon=5.0, speed=None, seed=1, stop_at=None, sens_ms=0.0):
    """speed(紙號 float)→張/分；blobs=[(從第0張紙邊起的 mm, 長度)]；delay_ms＝光電＋IV4 固定延遲（照片實際位置＝Y0＋延遲×車速）"""
    rnd = random.Random(seed); P = PLC(path); g = P.g
    g.update(EabSenAndCamera=cam, EabCameraSize=step, EabCompMs=comp, EabGlueMinOn=minon, EabGlueTol=tol, EabTrgWidth=2.0, EabGlueSet=gset)
    L = [(flaps or {}).get(k, flap(k) if callable(flap) else flap) for k in range(sheets)]
    ed = sorted([(k * pitch, k * pitch + L[k]) for k in range(sheets)] + [(a, a + n) for a, n in blobs or []])
    mg = []
    for a, b in ed:
        if mg and a <= mg[-1][1]: mg[-1][1] = max(b, mg[-1][1])
        else: mg.append([a, b])
    edges = [(e, on) for a, b in mg for e, on in ((a, True), (b, False))]
    pos = -400.0; frac = 0.0; ei = 0; t = 0.0; ls_t = 0.0; ls_p = pos; trace = []
    def i5():
        for _ in P.enc_p(g, P): pass
    def v_at():
        k = pos / pitch; sp = speed(k) if speed else spm; return sp * pitch / 60000.0
    def adv(dt):
        nonlocal pos, frac, ei, t, ls_t, ls_p
        v = v_at(); t += dt; end = pos + v * dt
        while True:   # 依序處理：計數、X5 邊緣
            nc = pos + (1.0 - frac) / 4.0; ne = edges[ei][0] if ei < len(edges) else 1e18
            nx = min(nc, ne)
            if nx > end: break
            frac += (nx - pos) * 4.0; pos = nx
            if ne <= nc:
                P.x5 = edges[ei][1]; ei += 1; P.pend = True
                if P.ei: P.pend = False; i5()
            else:
                frac = 0.0; P.cnt += 1
                a = P.cmp.get(P.cnt)
                if a is not None:
                    if a and not P.y0: P.shots.append((pos, v)); P.stime.append(t)
                    P.y0 = a; g["opAOICamraTrg"] = a
        frac += (end - pos) * 4.0; pos = end
        if P.ei and P.pend: P.pend = False; i5()
        if t - ls_t >= 1000.0: g["EabNowLs"] = (pos - ls_p) / (t - ls_t) * 60.0; ls_t = t; ls_p = pos
    g["EabNowLs"] = v_at() * 60.0; started = False; recs = []; last = 0
    while pos < sheets * pitch + 1500:
        ts = scan * rnd.uniform(0.7, 1.3); P.cmp_new = []
        g["inPapperInSen"] = P.x5
        for prog in (P.belt_p, P.film_p):
            for _ in prog(g, P): adv(ts / 230.0)
        adv(ts * 0.1)
        if len(P.cmp_new) > 32: P.err.append("超過32個比較")
        P.maxcmp = max(P.maxcmp, len(P.cmp_new))
        P.cmp = {}
        for v, on in P.cmp_new:
            if P.cmp.get(v, on) != on: P.err.append("比較值重複 %d" % v)
            P.cmp[v] = on
        if not started and pos > -350: g["mAOIStartBtn"] = True; started = True
        if stop_at is not None and pos > stop_at * pitch: g["mAOIStopBtn"] = True; stop_at = None
        P.sync(True)
        if not P.snap or t - P.snap[-1][0] >= 500: P.snap.append((t, P.D[1100:1236]))
        n = (P.D[1100] - last) % 32768
        for i in range(n - 1, -1, -1): recs.append(tuple(P.D[1108 + 4 * i:1112 + 4 * i]))
        last = P.D[1100]
    P.recs = recs
    # 逐張核對：照片離紙邊的位置（扣掉相機距離），應該＝0, step, 2step…, 糊面尾端
    P.sheet = []; j = 0; P.bad = []
    ph = [p + delay_ms * v - cam for p, v in P.shots]
    for k in range(sheets):
        a = k * pitch - 30; b = k * pitch + max(L[k], 0) + 30; P.sheet.append([round(x - k * pitch, 1) for x in ph if a <= x <= b])
    P.extra = len(ph) - sum(map(len, P.sheet)); P.L = L; P.step = step; P.trg = P.D[1101]
    return P

def want(L, step): 
    n = min(14, max(0, int((L * 4 - step * 2) // (step * 4)))); return [step * i for i in range(n + 1)] + [L]
def chk(name, P, skip=(), quiet=False, tol=2.0, flags=None):
    bad = []; mx = 0.0
    for k, s in enumerate(P.sheet):
        w = want(P.L[k], P.step)
        if k in skip: continue
        if len(s) != len(w): bad.append((k, "張數", len(s), len(w))); continue
        e = max(abs(x - y) for x, y in zip(s, w)); mx = max(mx, e)
        if e > tol: bad.append((k, "位置差", round(e, 1)))
    T = sum(r[2] for r in P.recs)
    trig_ok = all((P.recs[i][1] + P.recs[i][2]) % 32768 == P.recs[i + 1][1] for i in range(len(P.recs) - 1))
    ok = not bad and not P.err and P.extra == 0 and T == len(P.shots) and trig_ok
    if flags is not None: got = {i: r[3] for i, r in enumerate(P.recs) if r[3]}; ok = ok and got == flags
    print("%s %-34s 紀錄%4d 拍%5d(紀錄合計%5d) 最大位置差%5.1fmm 多拍%d 紙屑%d 比較%d個 %s %s" % ("通過" if ok else "失敗", name, len(P.recs), len(P.shots), T, mx, P.extra, P.D[1103], P.maxcmp, bad[:3], P.err[:2]))
    if flags is not None and not ok: print("     旗標", {i: r[3] for i, r in enumerate(P.recs) if r[3]}, "預期", flags)
    return ok

if __name__ == "__main__":
    import os; f = os.path.dirname(os.path.abspath(__file__)); R = []
    P = run(f); R.append(chk("400張/分 糊面350", P, skip=(0,))); print("     第50張離紙邊 mm：", P.sheet[50], "第1張（還不知道長度）：", P.sheet[0], "旗標", P.recs[0][3])
    R.append(chk("400張/分 有設糊面350", run(f, gset=350.0), flags={}))
    for s in (30, 100, 250): R.append(chk("%d張/分" % s, run(f, spm=float(s), sheets=30, gset=350.0), flags={}))
    R.append(chk("慢→快→慢（60↔400，約20張內變速）", run(f, sheets=120, gset=350.0, speed=lambda k: 60 + 340 * min(1, max(0, (k - 10) / 20)) - 340 * min(1, max(0, (k - 70) / 20))), tol=6.0, flags={}))
    R.append(chk("中途停車再起動", run(f, sheets=40, gset=350.0, speed=lambda k: 400 if k < 15 or k > 18 else max(2.0, 400 * abs(k - 16.5) / 1.5)), tol=17, flags={}))
    for L in (60, 120, 640, 655, 700, 800, 900): R.append(chk("糊面 %d" % L, run(f, sheets=60, flap=float(L), gset=float(L)), flags={}))
    R.append(chk("糊面 900 掃描 8ms", run(f, sheets=60, flap=900.0, gset=900.0, scan=6.0), flags={}))
    R.append(chk("第10張長50、第20張短50", run(f, sheets=40, gset=350.0, flaps={10: 400.0, 20: 300.0}), flags=None, skip=(10, 11, 20, 21)))
    R.append(chk("糊面長度 ±8 亂跳", run(f, sheets=80, gset=412.0, flap=lambda k: 412.0 + (k * 37 % 17) - 8), skip=range(80)))
    d = [(k * 953.0 - 70 + k % 7, 15.0 + (k * 7) % 45) for k in range(3, 36)]
    R.append(chk("每張前面都有紙屑15～60", run(f, sheets=40, gset=350.0, blobs=d), flags={}))
    R.append(chk("糊面800 每張前面有紙屑", run(f, sheets=40, flap=800.0, gset=800.0, blobs=d), flags={}))
    R.append(chk("紙屑 150張/分", run(f, sheets=40, spm=150.0, gset=350.0, blobs=d), flags={}))
    R.append(chk("同一張紙後面再亮一下", run(f, sheets=40, gset=350.0, blobs=[(k * 953.0 + 500, 12.0) for k in range(2, 38, 3)]), flags={}))
    R.append(chk("只有紙屑沒有紙（最後面）", run(f, sheets=20, gset=350.0, blobs=[(20 * 953.0 + 300, 40.0)]), flags={}))
    P = run(f, sheets=30, flap=120.0, gset=600.0); print("設定600但實際120：紀錄%d 旗標%s 紙屑%d（要判太短，不能沒聲音）" % (len(P.recs), set(r[3] for r in P.recs), P.D[1103])); R.append(len(P.recs) >= 24 and set(r[3] for r in P.recs) == {2})
    P = run(f, sheets=30, gset=350.0, stop_at=15.4); print("按停止：拍完第16張後角才停，紀錄%d 拍%d" % (len(P.recs), len(P.shots))); R.append(len(P.recs) == 16 and sum(r[2] for r in P.recs) == len(P.shots))
    print("補償前後（第一張位置隨車速，沒補償）：", [run(f, spm=float(s), sheets=8, gset=350.0, comp=0.0).sheet[5][0] for s in (60, 200, 400)], "有補償：", [run(f, spm=float(s), sheets=8, gset=350.0).sheet[5][0] for s in (60, 200, 400)])
    print("==> %d／%d 通過" % (sum(map(bool, R)), len(R))); sys.exit(0 if all(R) else 1)
