import sys, os, json, time
sys.path.insert(0, "/home/claude/daq4")
import core, server
cfgp = sys.argv[1]
E = core.Engine(cfgp)
httpd, port, app = server.start_server(E, "/home/claude/daq4/ui")
print(json.dumps({"port": port, "token": app.local_token}), flush=True)
app.quit_cb = lambda: (E.shutdown(), os._exit(0))
while True:
    time.sleep(1)
