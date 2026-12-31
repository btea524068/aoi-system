# GitHub 的 Windows 上跑全部測試，結果印成一張表
import subprocess, sys, os, time, tempfile
H = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.abspath(sys.argv[1]); os.makedirs(OUT, exist_ok=True); bad = 0; rows = []
def run(name, args=(), env=None, t=300, tag=""):
    global bad
    t0 = time.time()
    with open(os.path.join(OUT, name + ("_" + "_".join(args) if args and name != "fcheck" else "") + tag + ".txt"), "w", encoding="utf-8") as f:
        try: rc = subprocess.run([sys.executable, os.path.join(H, name + ".py"), *args], stdout=f, stderr=subprocess.STDOUT, env=env, timeout=t).returncode
        except subprocess.TimeoutExpired: rc = "逾時"
    bad += rc != 0; rows.append("%s %s %s  %.0f 秒" % ("OK  " if rc == 0 else "FAIL", name, " ".join(args) + tag, time.time() - t0)); print(rows[-1], flush=True)
for n in ("test_v43_plcnet", "test_v43_engine", "test_v43_integration", "test_v43_web", "test_v43_features", "test_v43_orders", "test_v431_map", "test_v440_plc", "test_v441_tags", "test_v41b", "test_v442", "test_v443", "test_v444", "test_v445", "test_v447"): run(n)
run("test_v445", ("mbtcp",)); run("test_v445", ("slmpu",))
port = 17500
for mode, ui in (("link", "test_v446_ui"), ("solo", "test_v444_ui"), ("link", "test_v445_ui")):
    o = os.path.join(OUT, "demo_%s.out" % ui); e = dict(os.environ, MODE=mode, DEMO_OUT=o, DEC="1", NGR="0.3")
    d = subprocess.Popen([sys.executable, os.path.join(H, "run_demo.py"), tempfile.mkdtemp(), str(port), str(port + 21), str(port + 50)], stdout=open(o, "w"), stderr=subprocess.DEVNULL, env=e)
    time.sleep(6); run(ui, env=e); d.kill(); port += 100
# 完整功能測試：242 項清單，每一項留證據；最後 fcheck 核對有沒有漏（清單、API、按鈕、欄位、函式）
H = os.path.join(H, "完整測試"); F = os.path.join(OUT, "完整測試"); e = dict(os.environ, FOUT=F)
for n, t in (("fback1", 400), ("fback2", 400), ("fback3", 400), ("fback4", 600), ("fback5", 900), ("fback6", 300), ("fold", 900), ("fui", 1500), ("fui3", 900)): run(n, env=e, t=t)
for m in ("abort", "error", "empty"): run("fui2", env=dict(e, MODES=m, UT="_" + m), t=1200, tag=m)
run("fcheck", (F,), env=e)
open(os.path.join(OUT, "結果.txt"), "w", encoding="utf-8").write("\n".join(rows)); sys.exit(bool(bad))
