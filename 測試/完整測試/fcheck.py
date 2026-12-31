# -*- coding: utf-8 -*-
"""最後核對：① 清單每一項都有證據而且全過 ② 所有 API、按鈕欄位、設定項目、函式都真的跑過。有漏就回傳 1"""
import sys, os, re, json, glob, ast, collections
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from flist import ITEMS
OUT = sys.argv[1]; D = os.environ.get("DAQ4") or os.path.abspath(os.path.join(HERE, "..", "..", "程式碼", "daq4")); bad = 0
ev = collections.defaultdict(list)
for f in sorted(glob.glob(OUT + "/證據_*.jsonl")):
    for l in open(f, encoding="utf-8"):
        if "\0" in l: print("  證據檔被截斷", f); bad += 1; continue
        d = json.loads(l); d["src"] = os.path.basename(f)[3:-6]; ev[d["id"]].append(d)
no = [i for i in ITEMS if not ev[i]]; ng = [i for i in ITEMS if any(not d["ok"] for d in ev[i])]; tot = sum(map(len, ev.values()))
print("① 清單 %d 項：有證據 %d 項、證據 %d 筆、不過 %d 筆" % (len(ITEMS), len(ITEMS) - len(no), tot, sum(not d["ok"] for v in ev.values() for d in v)))
for i in no: print("  沒有證據", i, ITEMS[i])
for i in ng: print("  不過", i, ITEMS[i], [d["what"] for d in ev[i] if not d["ok"]])
bad += len(no) + len(ng)
F, AP = set(), set()
for f in glob.glob(OUT + "/涵蓋_*.json"): j = json.load(open(f, encoding="utf-8")); F |= set(j["funcs"]); AP |= set(j["apis"])
NOTE = json.load(open(os.path.join(HERE, "不測的說明.json"), encoding="utf-8"))
def rep(t, allx, hit):
    global bad
    miss = [x for x in allx if x not in hit]; why = [x for x in miss if x in NOTE]; un = [x for x in miss if x not in NOTE]; bad += len(un)
    print("%s 共 %d 個：跑過 %d、有說明 %d、漏 %d" % (t, len(allx), len(allx) - len(miss), len(why), len(un)))
    for x in un: print("  漏", x)
# API
src = open(D + "/server.py", encoding="utf-8").read(); gi, pi = src.index("def _get("), src.index("def _post("); A = []
for m in re.finditer(r'path (?:==|in) (\([^)]*\)|"[^"]+")', src): A += [("GET " if m.start() < pi else "POST ") + x for x in re.findall(r'"(/[^"]*)"', m.group(1))]
rep("② API", sorted(set(A)), AP)
# 函式
fs = []
for f in sorted(glob.glob(D + "/*.py")):
    b = os.path.basename(f)
    if b.startswith(("sim_", "test_")): continue
    def walk(n, q):
        for c in ast.iter_child_nodes(n):
            if isinstance(c, ast.ClassDef): walk(c, q + [c.name])
            elif isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)): fs.append(b + ":" + ".".join(q + [c.name])); walk(c, q + [c.name, "<locals>"])
            else: walk(c, q)
    walk(ast.parse(open(f, encoding="utf-8").read()), [])
rep("③ Python 函式", fs, F)
# 畫面元件
HS = [json.load(open(f, encoding="utf-8")) for f in sorted(glob.glob(OUT + "/ui_hits*.json"))]; H = HS[0]; [H["hits"].update(h["hits"]) for h in HS[1:]]; H["err"] = [x for h in HS for x in h["err"]]; hit = {k.split("|", 1)[1] for k in H["hits"]}; html = open(D + "/ui/index.html", encoding="utf-8").read(); el = []
for m in re.finditer(r"<(button|input|select|a|textarea)\b([^>]*)>", html):
    at = dict(re.findall(r'([\w-]+)(?:="([^"]*)")?', m.group(2)))
    if at.get("id"): el.append("#" + at["id"]); continue
    k = [x for x in at if x.startswith("data-") and x not in ("data-pw", "data-devok", "data-lock", "data-user", "data-int", "data-num", "data-need", "data-perm", "data-perm-btn", "data-mode")]
    if k: el.append("%s=%s" % (k[0], at[k[0]]))
DEVK = {x[len("data-k="):] for x in hit if x.startswith("data-k=")}
rep("④ 畫面上的按鈕、欄位", sorted(set(el)), hit)
gen = sorted(set(re.findall(r"(data-[a-z0-9]+)=\"' ?\+|(?<=[ '\"])(data-[a-z0-9]+)=\"", open(D + "/ui/app.js", encoding="utf-8").read()))); gen = sorted({a or b for a, b in gen} - {"data-i", "data-f", "data-v", "data-col", "data-k2", "data-sf", "data-sk", "data-rf", "data-nf", "data-color", "data-id", "data-tk"})
rep("⑤ 程式產生的按鈕、欄位", gen, {x.split("=")[0] for x in hit})
js = [k for k in H["cov"] if not k.startswith("@")]; rep("⑥ 畫面程式有名字的函式", sorted({k.split("@")[0] for k in js}), {k.split("@")[0] for k in js if H["cov"][k]})
# 一行一行核對：Python 每一行、畫面程式每一段都要跑過；走不到的要寫明原因
LN = collections.defaultdict(set)
for f in glob.glob(OUT + "/涵蓋_*.json"):
    for b, n in json.load(open(f, encoding="utf-8")).get("lines", []): LN[b].add(n)
def lines(c):
    r = {x for _, _, x in c.co_lines() if x}
    for k in c.co_consts: r |= lines(k) if hasattr(k, "co_lines") else set()
    return r
def gate(t, tot, miss, note):
    global bad
    un = [x for x in miss if not any(k == x[1] or (len(k) > 14 and k in x[1]) for k in note)]; bad += len(un)
    print("%s 共 %d：跑過 %.2f%%、有說明 %d、漏 %d" % (t, tot, 100 - 100.0 * sum(x[2] for x in miss) / tot, len(miss) - len(un), len(un)))
    for x in un: print("  漏", x[0], x[1][:160])
tot, miss = 0, []
for f in sorted(glob.glob(D + "/*.py")):
    b = os.path.basename(f)
    if b.startswith(("sim_", "build")): continue
    s = open(f, encoding="utf-8").read(); al = {x for x in lines(compile(s, b, "exec")) if x > 0}; tot += len(al); L = s.split("\n"); miss += [("%s:%d" % (b, x), L[x - 1].strip(), 1) for x in sorted(al - LN[b])]
if LN: gate("⑦ Python 程式行", tot, miss, NOTE["程式行"])
s = open(D + "/ui/app.js", encoding="utf-8", newline="").read().encode("utf-16-le"); j = "".join("1" if "1" in x else "0" for x in zip(*[h["js"] for h in HS])); cut = lambda a, b: s[2 * a:2 * b].decode("utf-16-le", "replace"); seg = [(m.start(), m.end()) for m in re.finditer("0+", j)]
gate("⑧ 畫面程式（字）", len(j), [("app.js:%d" % (cut(0, a).count("\n") + 1), cut(a, b).strip(), b - a) for a, b in seg if re.search(r"\w", cut(a, b))], NOTE["畫面程式"])
if len(j) * 2 != len(s): print("  漏：畫面程式和測試時的版本不同"); bad += 1
if H["err"]: print("畫面程式錯誤", H["err"]); bad += 1
json.dump({i: ev[i] for i in ITEMS}, open(OUT + "/證據彙整.json", "w", encoding="utf-8"), ensure_ascii=False)
print("結論：%s" % ("全部測完、全部通過" if not bad else "還有 %d 個沒過或漏測" % bad)); sys.exit(1 if bad else 0)
