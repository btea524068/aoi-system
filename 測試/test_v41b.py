"""v4.1 測試回報修改（2026-12-15）：功能使用權限、改自己密碼開關、機械廠解鎖密碼"""
import os, sys, json, tempfile
import os; sys.path.insert(0, os.environ.get("DAQ4", "/home/claude/daq4"))
import auth as A
PASS = []
def check(c, m):
    if not c: raise AssertionError("FAIL: " + m)
    PASS.append(m); print("  OK", m)
def err(f):
    try: f(); return None
    except A.AuthError as e: return str(e)

work = tempfile.mkdtemp(); path = os.path.join(work, "auth.json")
ev = []; now = [1_800_000_000.0]
au = A.Auth(path, lambda m, cat="": ev.append((cat, m)), clock=lambda: now[0])
v = au.login("siong", "siongtech106"); boss = au.login("boss", "12345678"); adm = au.login("admin", "12345678"); op = au.login("op", "12345678")
# ---- 功能使用
check(au.can(boss, "features") and not au.can(adm, "features") and not au.can(op, "features"), "功能使用預設只有主管可以切換")
check(any(i["key"] == "perm.features" for i in au.view(boss)["items"]), "權限表有「功能使用」那一列")
au.save(boss, {"perms": {"perm.features": {"2": 2, "3": 2}}})
check(au.can(adm, "features") and au.can(op, "features"), "主管可以開放給管理員、操作員切換功能使用")
au.save(op, {"features": {"downtime": {"use": False}}})
check(au.data["features"]["downtime"]["use"] is False, "操作員被開放後可以切換功能")
au.save(op, {"features": {"downtime": {"use": True}}})
au.save(boss, {"perms": {"perm.features": {"2": 0}}})
check(not au.can(adm, "features") and not au.can(op, "features"), "管理員關掉後操作員也跟著不能切換（下層不能高過上層）")
check(err(lambda: au.save(op, {"features": {"downtime": {"use": False}}})) == "沒有權限切換功能使用", "沒權限切換時顯示錯誤")
# ---- 改自己的密碼
check(not au.can(boss, "own_pw") and au.can(adm, "own_pw") and not au.can(op, "own_pw"), "預設主管、操作員不能改自己的密碼，管理員可以")
check(au.me(boss)["can"]["own_pw"] is False, "畫面拿到主管不能改自己的密碼")
check(err(lambda: au.change_own_password(op, "12345678", "abcdefgh")) is not None, "操作員改自己密碼被擋")
check(au._match("op", "12345678") is not None, "被擋後操作員密碼沒變")
au.save(boss, {"accounts": [{"rank": 3, "pw_self": True}]})
check(au.can(op, "own_pw") and any("操作員 可以改自己的密碼" in m for _, m in ev), "主管可以打開操作員改自己密碼並寫事件")
check(au.view(boss)["accounts"][1]["pw_self"] is True, "畫面顯示操作員可以改自己的密碼")
au.save(boss, {"accounts": [{"rank": 3, "pw_self": False}]})
check(err(lambda: au.save(adm, {"accounts": [{"rank": 2, "pw_self": False}]})) is not None or au.data["accounts"][1]["pw_self"] is True, "管理員不能改自己的開關")
au.save(v, {"accounts": [{"rank": 1, "pw_self": True}]})
check(au.can(boss, "own_pw"), "廠商可以打開主管改自己的密碼")
au.save(v, {"accounts": [{"rank": 1, "pw_self": False}]})
# 舊檔沒有 pw_self → 依預設
raw = json.load(open(path, encoding="utf-8"))
for a in raw["accounts"]: a.pop("pw_self", None)
json.dump(raw, open(path, "w", encoding="utf-8"))
au2 = A.Auth(path, clock=lambda: now[0])
check([a["pw_self"] for a in au2.data["accounts"]] == [False, True, False], "舊設定檔補上預設的改自己密碼開關")
# ---- 機械廠解鎖密碼
au.save(v, {"oem": {"enabled": True, "pw": "oem12345"}})
oem = au.login(au.data["oem"]["user"], "oem12345")
au.data["perms"]["conn"]["open"] = False
check(au.level(oem, "conn") == 0 and not any(i["key"] == "conn" for i in au.view(oem)["items"]), "沒開放的項目機械廠看不到")
check(err(lambda: au.unlock_add(oem, "zz99zz99", 4)) is not None, "機械廠不能自己新增解鎖密碼")
tmp = au.login("siong", "siongtech106"); au.temp_add(v, "tmp1", "tmp12345", 2); tp = au.login("tmp1", "tmp12345")
check(err(lambda: au.unlock_add(tp, "zz99zz99", 4)) is not None, "臨時帳號不能新增解鎖密碼")
check(err(lambda: au.unlock_add(v, "ab12cd34", 0)) == "有效時間要 1～72 小時", "有效時間要 1～72 小時")
au.unlock_add(v, "ab12cd34", 4)
check(len(au.view(v)["unlocks"]) == 1 and au.view(v)["unlocks"][0]["valid"], "廠商頁列出解鎖密碼")
check("unlocks" not in au.view(oem) and "unlocks" not in au.view(tp), "機械廠和臨時帳號看不到解鎖密碼清單")
check(err(lambda: au.unlock_use(oem, "wrong000")) == "解鎖密碼錯誤或已過期", "解鎖密碼錯誤")
check(err(lambda: au.unlock_use(boss, "ab12cd34")) is not None, "主管不能用解鎖密碼")
au.unlock_use(oem, "ab12cd34")
check(au.oem_unlocked(oem) and au.level(oem, "conn") == 2, "解鎖後機械廠可以改沒開放的項目")
vw = au.view(oem)
check(vw["unlocked"] and any(i["key"] == "conn" for i in vw["items"]) and 13000 < au.me(oem)["unlock_remain"] <= 14400, "解鎖後權限表列出鎖住的項目並顯示剩餘時間")
au.save(oem, {"perms": {"conn": {"open": True, "oem": 2, "1": 2, "2": 1, "3": 0}}})
check(au.data["perms"]["conn"]["open"] and au.level(boss, "conn") == 2 and au.level(adm, "conn") == 1, "解鎖中可以打開項目並設定各層級")
check(any("機械廠用解鎖密碼解鎖" in m for _, m in ev), "解鎖寫進事件紀錄")
now[0] += 4 * 3600 + 1
check(not au.oem_unlocked(oem) and au.me(oem)["unlock_remain"] is None, "到期自動恢復原狀")
check(au.data["perms"]["conn"]["open"], "解鎖期間存下的設定保留")
check(err(lambda: au.unlock_use(oem, "ab12cd34")) == "解鎖密碼錯誤或已過期", "過期的解鎖密碼不能再用")
au.unlock_add(v, "ef56gh78", 8); au.unlock_use(oem, "ef56gh78")
au.unlock_revoke(v, "ef56gh78")
check(not au.oem_unlocked(oem), "廠商作廢後立刻恢復")
check(err(lambda: au.unlock_revoke(v, "ab12cd34", delete=True)) is None and len(au.data["unlocks"]) == 1, "過期的可以刪除")
au.unlock_add(v, "ij90kl12", 8); au.unlock_use(oem, "ij90kl12"); au.unlock_end(oem)
check(not au.oem_unlocked(oem) and any("機械廠結束解鎖" in m for _, m in ev), "機械廠可以自己結束解鎖")
check(err(lambda: au.unlock_revoke(v, "ij90kl12", delete=True)) == "還有效的解鎖密碼要先作廢", "有效的要先作廢才能刪除")
for _ in range(5): err(lambda: au.unlock_use(oem, "bad00000"))
check(err(lambda: au.unlock_use(oem, "ij90kl12")) == "解鎖密碼錯誤太多次，請 1 分鐘後再試", "錯太多次要等 1 分鐘")
check("ij90kl12" in open(path, encoding="utf-8").read(), "解鎖密碼存進設定檔（重開後還在）")
au.save(oem, {"perms": {"conn": {"open": False}}})
check(au.data["perms"]["conn"]["open"] is True, "沒解鎖時機械廠不能改廠商開放")
print("全部通過：%d 項" % len(PASS))

# ---- IV4 部分備份／還原（模擬器）
import iv4 as I, sim_iv4 as SIM
SIM.start(port=8561, host="127.0.0.1")
import time as _t; _t.sleep(0.3)
c = I.Iv4Client("127.0.0.1", 8561, 3.0); c.connect()
b1 = I.backup(c)
check(b1["model"] == "IV4-G500CA" and b1["version"] == "R1.10.00" and isinstance(b1["checksum"], int), "備份記下型號、版本、設定核對和")
p = b1["programs"][0]
check(p["program"] == 3 and p["name"] == "三層A楞 印刷" and len(p["tools"]) == 5 and p["ocr"] == {"05": "LOT003"} and p["ftp"]["1"] == "IV4", "目前程式備份：名稱、5 個工具、OCR 基準文字、FTP 檔名")
ball = I.backup(c, list(range(0, 32)))
check([x["program"] for x in ball["programs"]] == [0, 1, 2, 3, 4, 5] and ball["skipped"] == list(range(6, 32)), "全部程式備份：有工具的 6 個程式，空的跳過")
check(I._int(c.cmd("PR")[0]) == 3, "全部備份後切回原本的程式")
# 改亂設定
I.write_threshold(c, 1, False, 1); I.write_ocr_text(c, 5, "XXX"); I.rename_program(c, "亂改"); I.write_ftp_name(c, 2, "BAD")
I.switch_program(c, 1); I.write_threshold(c, 2, True, 5); I.switch_program(c, 3)
rep = I.restore(c, ball, write=False)
d3 = [r for r in rep if r["program"] == 3][0]; d1 = [r for r in rep if r["program"] == 1][0]
check(len(d3["diffs"]) == 4 and len(d1["diffs"]) == 1 and all(not r["diffs"] for r in rep if r["program"] not in (1, 3)), "比較找出改過的 5 項")
check(I.read_threshold(c, 1, False) == 1, "只比較不會寫入")
rep = I.restore(c, ball)
check(sum(r["written"] for r in rep) == 5 and all(not r["failed"] and not r["left"] for r in rep), "還原寫回 5 項並核對一致")
check(I.read_threshold(c, 1, False) == 80 - 1 - 3 and I.read_ocr_text(c, 5) == "LOT003" and I.read_program_name(c) == "三層A楞 印刷", "還原後數值正確")
check(I._int(c.cmd("PR")[0]) == 3, "還原後切回原本的程式")
rep = I.restore(c, ball, programs=[1])
check([r["program"] for r in rep] == [1] and rep[0]["written"] == 0, "可以只還原指定程式，一樣的不重寫")
SIM.STATE.store[2]["tools"].pop(4)
rep = I.restore(c, ball, programs=[2])
check(rep[0]["failed"] and "要先在 IV4 建好" in rep[0]["failed"][0], "IV4 少了工具時提示要先建好")
# ---- 伺服器 /api/iv4/backup 的處理（用假的 Engine）
import server as SV
class FakeLink:
    def call(self, fn, timeout=15): return fn(c)
class FakeE:
    base = tempfile.mkdtemp(); collecting = False; iv4 = FakeLink(); evs = []
    def event(self, m, cat=""): self.evs.append(m)
fe = FakeE()
SIM.STATE.store[2]["tools"][4] = [70, 100]
r = SV.iv4_backup(fe, {"op": "backup", "scope": "all"}, "主管")
check(r["ok"] and r["result"]["programs"] == 6 and os.path.isdir(os.path.join(fe.base, "IV4備份")), "伺服器：全部程式備份存成檔案")
lst = SV.iv4_backup(fe, {"op": "list"})["result"]
check(len(lst) == 1 and lst[0]["by"] == "主管" and len(lst[0]["programs"]) == 6, "伺服器：列出備份與備份人")
fe.collecting = True
check(SV.iv4_backup(fe, {"op": "backup", "scope": "all"})["ok"] is False, "採集中不能備份全部程式")
check(SV.iv4_backup(fe, {"op": "restore", "file": lst[0]["file"]})["ok"] is False, "採集中不能還原")
check(SV.iv4_backup(fe, {"op": "backup", "scope": "current"})["ok"], "採集中可以備份目前程式")
fe.collecting = False
check(SV.iv4_backup(fe, {"op": "compare", "file": "../auth.json"})["ok"] is False, "檔名不能跳到別的資料夾")
I.write_threshold(c, 2, False, 7)
r = SV.iv4_backup(fe, {"op": "restore", "file": lst[0]["file"]})
check(r["ok"] and sum(x["written"] for x in r["result"]) == 1 and any("IV4 設定還原" in m for m in fe.evs), "伺服器：還原並寫進事件紀錄")
check(SV.iv4_backup(fe, {"op": "delete", "file": lst[0]["file"]})["ok"] and len(SV.iv4_backup(fe, {"op": "list"})["result"]) == 1, "伺服器：刪除備份")
print("全部通過：%d 項" % len(PASS))
