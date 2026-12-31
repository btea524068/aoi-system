# -*- coding: utf-8 -*-
"""把以前每一版的回歸測試也納進來：一支一支跑，沒過就算不過；跑到的程式行數一起算進涵蓋"""
import runpy, io, contextlib
from flib import *
T = [("test_v43_plcnet", "B01 B05 B06"), ("test_v43_engine", "B12 A09"), ("test_v43_integration", "F05"), ("test_v43_web", "S05"), ("test_v43_features", "G01"), ("test_v43_orders", "D10"), ("test_v431_map", "F06 F07"), ("test_v440_plc", "F06"), ("test_v441_tags", "N07"), ("test_v41b", "F09"), ("test_v442", "R04"), ("test_v443", "G04"), ("test_v444", "N10"), ("test_v445", "B01"), ("test_v447", "F05")]
if len(sys.argv) == 1:
    import subprocess
    for t, i in T:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), t], env=dict(os.environ, UT="_子_" + t), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300); n = r.stdout.count("OK "); ck(i, "舊版回歸測試 %s" % t, r.returncode == 0 and n > 0, "%d 項 OK、FAIL %d，最後一行：%s" % (n, r.stdout.count("FAIL"), (r.stdout + r.stderr).strip().split("\n")[-1][:150]))
    done0 = done(); sys.stdout.flush(); os._exit(done0)
os.environ["DAQ4"] = D; t = sys.argv[1]; sys.argv = [t + ".py"]; sys.path.insert(0, os.path.join(HERE, "..")); rc = 0
def bye(c=0):
    json.dump({"funcs": sorted(FUNCS), "apis": [], "lines": sorted(LINES)}, open(os.path.join(OUT, "涵蓋_%s.json" % t), "w", encoding="utf-8")); sys.stdout.flush(); _x(c)
_x = os._exit; os._exit = bye
try: runpy.run_path(os.path.join(HERE, "..", t + ".py"), run_name="__main__")
except SystemExit as e: rc = e.code if isinstance(e.code, int) else (1 if e.code else 0)
except BaseException: import traceback; traceback.print_exc(); rc = 1
bye(rc)
