# -*- coding: utf-8 -*-
"""畫面少見情況：打字錯、重複、沒資料、部分失敗、登入中斷、主程式視窗（pywebview）存檔失敗。
真的走得到的情況用真的程式；只有「PLC／IV4 剛好回這種結果」的用攔截指定回應，標「指定回應」。"""
import os, sys
os.environ["ONLY"] = "無"; os.environ["UTAG"] = "3"
PART = open(os.path.abspath(__file__).replace("fui3.py", "fui3_段.py"), encoding="utf-8").read()
def u_more(br, u0):
    """每一段分開跑：一段出錯會記成不過，後面照樣測"""
    import traceback
    ns = dict(globals()); ns["br"] = br; seg = re.split(r"(?m)^(?=# )", PART); only = os.environ.get("SEG", "")
    for k, x in enumerate(seg):
        if k and only and not any(w in x.split("\n")[0] for w in only.split(",")): continue
        n = len(flib.BAD); t = time.time()
        try: exec(compile(x, "fui3_段.py：" + x.split("\n")[0], "exec"), ns)
        except Exception as e:
            ck("T01", "這一段跑得完：" + x.split("\n")[0], False, "%s ｜%s" % (str(e)[:260], [f.line or f.lineno for f in traceback.extract_tb(e.__traceback__) if "fui3" in f.filename][:1]))
        try: ns["fk"].clear(); ns["close"](); ns["u"].cov()
        except Exception as e: print("收尾", e)
        print("  %-20s %.0fs 不過 %d" % (x.split("\n")[0][:20], time.time() - t, len(flib.BAD) - n), flush=True)
EXTRA_UI = (u_more,)
__file__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fui.py")
exec(compile(open(__file__, encoding="utf-8").read(), __file__, "exec"))
