# -*- coding: utf-8 -*-
"""AOI生產優化系統 v4.1 帳號與權限

層級：廠商 → 機械廠 → 第 1、2、3 個權限帳戶（預設：主管、管理員、操作員）。
另有臨時帳號（權限等於廠商，但不能改廠商帳號密碼、不能新增臨時帳號）。
帳號資料存在 auth.json（和 config.json 同一個資料夾），恢復出廠不會動到機械廠的密碼和權限範圍。
"""
import os
import json
import time
import hmac
import hashlib
import secrets
import string
import threading
import datetime

HIDE, VIEW, EDIT = 0, 1, 2
LEVEL_TEXT = {HIDE: "隱藏", VIEW: "只能看", EDIT: "可以改"}

VENDOR_USER = "siong"
VENDOR_DEFAULT_PW = "siongtech106"
ACCOUNT_DEFAULT_PW = "12345678"

# 權限項目：key, 分類, 名稱, 是否選用功能, 主管頁是否列出, 預設 [機械廠, 1, 2, 3]
PERM_ITEMS = [
    ("prod.circ", "生產參數", "印刷輪圓周", None, True, [2, 1, 1, 0]),
    ("prod.shift", "生產參數", "班別設定（班別名稱、時間、提示）", None, True, [2, 2, 1, 0]),
    ("prod.stop", "生產參數", "停機判斷秒數、停機原因清單", "downtime", True, [2, 2, 2, 0]),
    ("prod.reject", "生產參數", "剔除與警報數值（警報條件）", "reject", True, [2, 2, 2, 0]),
    ("prod.delay", "生產參數", "照片傳送延遲補償", None, True, [2, 2, 2, 0]),
    ("data.file", "數據", "檔名與儲存資料夾", None, True, [2, 2, 2, 0]),
    ("data.manage", "數據", "資料管理：刪除、改名", None, True, [2, 2, 2, 0]),
    ("data.report", "數據", "給客戶的品質報告產生與內容", "report", True, [2, 2, 2, 0]),
    ("data.backup", "資料", "每天自動備份（開關、時間、保留天數）", None, True, [2, 2, 1, 0]),
    ("data.qreport", "報告", "給客戶的品質報告（抬頭、Logo、內容）", "report", True, [2, 2, 1, 0]),
    ("prod.oee", "報告", "生產效率 OEE（標準車速、計畫停機）", "oee", True, [2, 2, 1, 0]),
    ("alarm.list", "機台異常", "機台異常清單、異常來源", None, True, [2, 2, 1, 0]),
    ("alarm.reset", "機台異常", "異常復歸按鈕、送給哪幾台", None, True, [2, 2, 1, 0]),
    ("alarm.page", "機台異常", "機台異常頁（看目前異常和歷史）", None, True, [2, 2, 2, 1]),
    ("conn.plcs", "連線", "PLC 清單（新增、使用／不使用、自動連線）", None, True, [2, 1, 0, 0]),
    ("aoi.timing", "AOI", "拍照時機、線速度校正（寫入 PLC）", None, True, [2, 1, 1, 0]),
    ("aoi.tools", "AOI", "位置 → 看哪幾個工具", None, True, [2, 2, 1, 0]),
    ("data.events", "數據", "事件紀錄（查看；紀錄由系統寫入，不能改）", None, True, [1, 1, 1, 0]),
    ("order.cust", "訂單管理", "客戶與版號資料", None, True, [2, 2, 2, 1]),
    ("order.recipe", "訂單管理", "配方：新增、修改、複製、從 IV4 讀取；照片資料夾檔名", None, True, [2, 2, 2, 2]),
    ("fac.clear", "恢復出廠", "清除紀錄、恢復出廠值", None, True, [2, 2, 2, 0]),
    ("fac.save", "恢復出廠", "儲存目前設定為出廠值", None, True, [2, 2, 0, 0]),
    ("fac.backup", "恢復出廠", "匯出／匯入設定（換電腦、更新前備份）", None, True, [2, 2, 0, 0]),
    ("perm.buttons", "權限", "按鈕密碼保護（哪些按鈕要密碼、至少要哪一層級）", None, True, [2, 2, 0, 0]),
    ("perm.features", "權限", "功能使用（已開放的選用功能要不要使用）", None, True, [2, 2, 0, 0]),
    ("conn", "連線", "PLC 連線、AOI 連線、網頁功能、進階", None, False, [2, 0, 0, 0]),
    ("live.tags", "即時數據", "軟元件、點位設定", None, False, [2, 0, 0, 0]),
    ("aoi.dev", "AOI", "軟元件、儲存容量、指示燈", None, False, [2, 0, 0, 0]),
    ("aoi.backup", "AOI", "IV4 設定備份與還原", None, True, [2, 2, 1, 0]),
]
VIEW_ONLY_ITEMS = {"data.events"}  # 最高只能看

# 選用功能：key, 名稱, 說明, 對應權限項目, 廠商預設開放
FEATURES = [
    ("bind_iv4", "配方", "選版號時套用配方（IV4 程式、界定值、基準文字、設定車速、剔除與警報）", True),
    ("report", "給客戶的品質報告", "換批自動產生一份 PDF", True),
    ("spc", "SPC／Cp、Cpk", "工具數值趨勢", False),
    ("wall", "瑕疵照片牆", "AOI 多一個分頁，列出 NG 照片", True),
    ("downtime", "停機紀錄", "車速為 0 自動記錄，選停機原因", True),
    ("reject", "剔除與警報", "整捆剔除、連續 NG 警報（AOI 多一頁）", True),
    ("notify", "通知", "LINE／Telegram", False),
    ("oee", "生產效率（OEE）", "每班、每天的稼動率、性能、良率（要搭配停機紀錄）", True),
]
FEATURE_KEYS = [f[0] for f in FEATURES]
# 每個選用功能在權限表裡也有一列（決定誰看得到、誰能改這個功能的設定）
FEATURE_PERM_DEFAULT = [2, 2, 1, 0]

# 主畫面按鈕密碼保護：key, 名稱, 預設最低層級（0 = 不用密碼；3 操作員、2 管理員、1 主管）
BUTTONS = [
    ("collect", "開始／停止採集", 0),
    ("aoi_check", "開始／停止檢查（AOI）", 0),
    ("reset", "異常復歸", 0),
    ("alarm_reset", "警報復歸", 0),
    ("flap", "重新學糊面長度", 0),
    ("shift", "換班", 0),
    ("timing", "拍照時機、線速度校正寫入 PLC", 2),
    ("rejudge", "人工複判（改判 OK／NG）", 3),
    ("order", "切換客戶／版號、新增", 2),
    ("files_tab", "資料管理分頁", 2),
    ("quit", "結束程式", 1),
]
BUTTON_KEYS = [b[0] for b in BUTTONS]

OEM_ALLOW = [("accounts", "設定主管、管理員、操作員的帳號和密碼"),
             ("perms", "調整主管以下各帳戶的權限"),
             ("features", "決定選用功能給不給客戶使用"),
             ("own_pw", "改自己的密碼")]

USER_RE_OK = set(string.ascii_letters + string.digits + "._-@")


def _same(a, b):
    """比對密碼。compare_digest 遇到中文字串會出錯，要先轉成位元組"""
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


def _hash(pw, salt=None):
    salt = salt or secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", str(pw).encode("utf-8"), salt.encode(), 60000).hex()
    return salt + "$" + h


def _check_hash(pw, stored):
    if not stored or "$" not in stored:
        return False
    salt = stored.split("$", 1)[0]
    return _same(_hash(pw, salt), stored)


def perm_items_all():
    """全部權限列（含選用功能列）：[(key, 分類, 名稱, 功能key, 主管頁列出, 預設)]"""
    out = list(PERM_ITEMS)
    for k, name, _, _ in FEATURES:
        out.append(("feat." + k, "選用功能", name, k, True, list(FEATURE_PERM_DEFAULT)))
    return out


def default_auth():
    perms = {}
    fopen = {k: d for k, _, _, d in FEATURES}
    for key, _, _, feat, _, dflt in perm_items_all():
        perms[key] = {"open": fopen.get(feat, True) if key.startswith("feat.") else True,
                      "oem": dflt[0], "1": dflt[1], "2": dflt[2], "3": dflt[3]}
    return {
        "version": 1,
        "vendor": {"user": VENDOR_USER, "pw": _hash(VENDOR_DEFAULT_PW)},
        "oem": {"enabled": True, "name": "", "user": "oem", "pw": "",
                "allow": {k: True for k, _ in OEM_ALLOW}},
        "accounts": [
            {"name": "主管", "user": "boss", "pw": ACCOUNT_DEFAULT_PW, "enabled": True, "pw_self": False},
            {"name": "管理員", "user": "admin", "pw": ACCOUNT_DEFAULT_PW, "enabled": True, "pw_self": True},
            {"name": "操作員", "user": "op", "pw": ACCOUNT_DEFAULT_PW, "enabled": True, "pw_self": False},
        ],
        "perms": perms,
        "features": {k: {"open": dflt, "use": dflt} for k, _, _, dflt in FEATURES},
        "autologout": {"enabled": True, "minutes": 10},
        "buttons": {k: d for k, _, d in BUTTONS},
        "temps": [],
        "unlocks": [],
    }


def merge_auth(loaded):
    base = default_auth()
    if not isinstance(loaded, dict):
        return base
    for k in ("vendor", "autologout"):
        if isinstance(loaded.get(k), dict):
            base[k].update(loaded[k])
    if isinstance(loaded.get("oem"), dict):
        allow = dict(base["oem"]["allow"])
        allow.update(loaded["oem"].get("allow") or {})
        base["oem"].update(loaded["oem"])
        base["oem"]["allow"] = allow
    if isinstance(loaded.get("accounts"), list) and len(loaded["accounts"]) == 3:
        base["accounts"] = [dict(b, **a) if isinstance(a, dict) else b for a, b in zip(loaded["accounts"], base["accounts"])]
    for key, v in (loaded.get("perms") or {}).items():
        if key in base["perms"] and isinstance(v, dict):
            base["perms"][key].update(v)
    for key, v in (loaded.get("features") or {}).items():
        if key in base["features"] and isinstance(v, dict):
            base["features"][key].update(v)
    for key, v in (loaded.get("buttons") or {}).items():
        if key in base["buttons"]:
            base["buttons"][key] = v
    if isinstance(loaded.get("temps"), list):
        base["temps"] = [t for t in loaded["temps"] if isinstance(t, dict) and t.get("user")]
    if isinstance(loaded.get("unlocks"), list):
        base["unlocks"] = [t for t in loaded["unlocks"] if isinstance(t, dict) and t.get("code")]
    return base


class AuthError(Exception):
    pass


class Session:
    __slots__ = ("token", "kind", "user", "rank", "local", "last", "created", "unlock")

    def __init__(self, kind, user, rank, local):
        self.token = secrets.token_hex(20)
        self.kind = kind      # vendor / temp / oem / acct
        self.user = user
        self.rank = rank      # acct 才有：1、2、3
        self.local = local    # 工業電腦視窗
        self.last = time.monotonic()
        self.created = time.time()
        self.unlock = None    # 機械廠輸入的解鎖密碼（code）


class Auth:
    def __init__(self, path, event=None, clock=time.time):
        self.path = path
        self.event = event or (lambda msg, cat="登入": None)
        self.clock = clock
        self.lock = threading.RLock()
        self.sessions = {}
        self.fails = {}
        self.data = self._load()

    # ---- 檔案
    def _load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8-sig") as f:
                    return merge_auth(json.load(f))
            except (OSError, ValueError):
                self.event("讀取帳號檔失敗，改用預設帳號", "異常")
        d = default_auth()
        self._save(d)
        return d

    def _save(self, d=None):
        d = d if d is not None else self.data
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            pass

    # ---- 身分
    def display_name(self, s):
        if s is None:
            return "未登入"
        if s.kind == "vendor":
            return "廠商"
        if s.kind == "temp":
            return "臨時帳號 %s" % s.user
        if s.kind == "oem":
            return self.data["oem"].get("name") or "機械廠"
        return self.data["accounts"][s.rank - 1]["name"]

    def _all_users(self, skip=None):
        d = self.data
        out = [d["vendor"]["user"], d["oem"]["user"]] + [a["user"] for a in d["accounts"]] + [t["user"] for t in d["temps"]]
        if skip is not None:
            out.remove(skip)
        return [u.lower() for u in out if u]

    def _check_user_name(self, name, old=None):
        name = str(name).strip()
        if not name:
            raise AuthError("帳號不可空白")
        if len(name) > 32 or any(c not in USER_RE_OK for c in name):
            raise AuthError("帳號只能用英文字母、數字和 . _ - @，最多 32 字")
        if name.lower() in self._all_users(skip=old):
            raise AuthError("帳號「%s」已經有人用了" % name)
        return name

    @staticmethod
    def _check_pw(pw):
        pw = str(pw)
        if len(pw) < 4 or len(pw) > 32:
            raise AuthError("密碼要 4～32 個字")
        return pw

    def _temp_valid(self, t):
        return not t.get("revoked") and self.clock() < float(t.get("expire", 0))

    def login(self, user, pw, ip="", local=False):
        """成功回傳 Session；失敗丟 AuthError"""
        user = str(user).strip()
        key = ip or "local"
        with self.lock:
            n, t = self.fails.get(key, (0, 0))
            if n >= 5 and time.monotonic() - t < 60:
                raise AuthError("密碼錯誤太多次，請 1 分鐘後再試")
            s = self._match(user, str(pw))
            if s is None:
                self.fails[key] = (n + 1, time.monotonic())
                raise AuthError("帳號或密碼錯誤")
            self.fails.pop(key, None)
            s.local = local
            self.sessions[s.token] = s
        self.event("登入：%s（%s，%s）" % (self.display_name(s), s.user, "工業電腦" if local else (ip or "遠端")), "登入")
        return s

    def _match(self, user, pw):
        d = self.data
        u = user.lower()
        if u == d["vendor"]["user"].lower() and _check_hash(pw, d["vendor"]["pw"]):
            return Session("vendor", d["vendor"]["user"], 0, False)
        o = d["oem"]
        if o.get("enabled") and o.get("pw") and u == o["user"].lower() and _check_hash(pw, o["pw"]):
            return Session("oem", o["user"], 0, False)
        for i, a in enumerate(d["accounts"]):
            if a.get("enabled") and u == a["user"].lower() and _same(str(a["pw"]), pw):
                return Session("acct", a["user"], i + 1, False)
        for t in d["temps"]:
            if u == t["user"].lower() and _same(str(t["pw"]), pw):
                if not self._temp_valid(t):
                    return None
                return Session("temp", t["user"], 0, False)
        return None

    def verify(self, user, pw, key, ip="local"):
        """資料管理刪除／改名：再輸入一次帳號密碼（不登入、不換人），回傳顯示名稱；失敗丟 AuthError"""
        k = "verify:" + (ip or "local")
        with self.lock:
            n, t = self.fails.get(k, (0, 0))
            if n >= 5 and time.monotonic() - t < 60:
                raise AuthError("密碼錯誤太多次，請 1 分鐘後再試")
            s = self._match(str(user).strip(), str(pw))
            if s is None:
                self.fails[k] = (n + 1, time.monotonic())
                raise AuthError("帳號或密碼錯誤")
            self.fails.pop(k, None)
        if self.level(s, key) < EDIT:
            raise AuthError("這個帳號沒有刪除／改名的權限")
        return self.display_name(s)

    def factory_data(self):
        """存成出廠值的部分：帳號密碼、權限、選用功能、自動登出、按鈕保護（不含廠商、臨時帳號）"""
        with self.lock:
            d = json.loads(json.dumps(self.data))
        return {k: d[k] for k in ("oem", "accounts", "perms", "features", "autologout", "buttons")}

    def restore_factory(self, fd, why=None):
        """恢復出廠值：用存下的資料（沒有就用程式預設），廠商帳號與臨時帳號不動；全部的人登出"""
        base = default_auth()
        src = fd or {k: base[k] for k in ("oem", "accounts", "perms", "features", "autologout", "buttons")}
        with self.lock:
            cur = json.loads(json.dumps(self.data))
            for k, v in src.items():
                cur[k] = v
            self.data = merge_auth(cur)
            self._save()
            self.sessions.clear()
        self.event("%s：帳號密碼、權限、選用功能已還原，所有人已登出" % (why or "恢復出廠值"), "設定")

    def reload(self, why="從備份還原"):
        """帳號檔被換掉（還原備份）：重新讀進來，所有人登出"""
        with self.lock:
            self.data = self._load()
            self.sessions.clear()
        self.event("%s：帳號密碼、權限已還原，所有人已登出" % why, "設定")

    def logout(self, token, reason="登出"):
        with self.lock:
            s = self.sessions.pop(token, None)
        if s:
            self.event("%s：%s（%s）" % (reason, self.display_name(s), s.user), "登入")

    def idle_limit(self):
        a = self.data["autologout"]
        if not a.get("enabled"):
            return None
        return max(1, min(120, int(a.get("minutes", 10)))) * 60

    def get(self, token, touch=False):
        """取得有效的 Session（逾時、臨時帳號到期會被登出）"""
        if not token:
            return None
        with self.lock:
            s = self.sessions.get(token)
            if s is None:
                return None
            reason = None
            if s.kind == "temp":
                t = self._find_temp(s.user)
                if t is None or not self._temp_valid(t):
                    reason = "臨時帳號到期，強制登出"
            lim = self.idle_limit()
            if reason is None and lim and time.monotonic() - s.last > lim:
                reason = "閒置自動登出"
            if reason is None and s.kind == "acct" and not self.data["accounts"][s.rank - 1].get("enabled"):
                reason = "帳號已停用，強制登出"
            if reason:
                self.sessions.pop(token, None)
            elif touch:
                s.last = time.monotonic()
        if reason:
            self.event("%s：%s（%s）" % (reason, self.display_name(s), s.user), "登入")
            return None
        return s

    def remain(self, s):
        lim = self.idle_limit()
        if s is None or not lim:
            return None
        return max(0, int(lim - (time.monotonic() - s.last)))

    def _find_temp(self, user):
        for t in self.data["temps"]:
            if t["user"] == user:
                return t
        return None

    # ---- 權限計算
    def is_vendorish(self, s):
        return s is not None and s.kind in ("vendor", "temp")

    def feature_on(self, key):
        f = self.data["features"].get(key, {})
        return bool(f.get("open")) and bool(f.get("use"))

    def column_chain(self, key, unlocked=False):
        """這一列各欄實際生效值：[機械廠, 1, 2, 3]（下一層不能高過上一層）；unlocked = 機械廠解鎖中，看機械廠自己那格時不管廠商開放"""
        p = self.data["perms"][key]
        cap = EDIT if (p.get("open") or unlocked) else HIDE
        if key in VIEW_ONLY_ITEMS:
            cap = min(cap, VIEW)
        out = []
        for col in ("oem", "1", "2", "3"):
            cap = min(cap, int(p.get(col, 0)))
            out.append(cap)
        return out

    def level(self, s, key):
        """登入者對權限項目的等級（0 隱藏、1 只能看、2 可以改）；未登入一律 0"""
        if s is None or key not in self.data["perms"]:
            return HIDE
        item = PERM_INDEX.get(key)
        feat = item[3] if item else None
        if self.is_vendorish(s):
            return VIEW if key in VIEW_ONLY_ITEMS else EDIT
        if feat and not self.feature_on(feat):
            return HIDE
        if s.kind == "oem" and self.oem_unlocked(s):
            return VIEW if key in VIEW_ONLY_ITEMS else EDIT
        chain = self.column_chain(key)
        return chain[0] if s.kind == "oem" else chain[s.rank]

    def levels(self, s):
        return {k: self.level(s, k) for k in self.data["perms"]}

    def can(self, s, what):
        """管理動作：accounts / perms / features / autologout / vendor / temps / buttons / own_pw"""
        if s is None:
            return False
        if s.kind == "vendor":
            return True
        if s.kind == "temp":
            return what not in ("temps", "vendor_pw")
        allow = self.data["oem"]["allow"]
        if what == "buttons":
            return self.level(s, "perm.buttons") >= EDIT
        if what == "buttons_view":
            return self.level(s, "perm.buttons") >= VIEW
        if s.kind == "oem":
            if self.oem_unlocked(s) and what in ("accounts", "perms", "features", "autologout"):
                return True
            if what in ("accounts", "perms", "features", "own_pw"):
                return bool(allow.get(what))
            return what == "autologout"
        if what == "own_pw":
            return bool(self.data["accounts"][s.rank - 1].get("pw_self", s.rank == 2))
        if what == "features":
            return self.level(s, "perm.features") >= EDIT
        return s.rank == 1 and what in ("accounts", "perms", "autologout")

    def button_ok(self, s, key):
        need = int(self.data["buttons"].get(key, 0) or 0)
        if not need:
            return True
        if s is None:
            return False
        if s.kind != "acct":
            return True
        return s.rank <= need

    def me(self, s):
        info = {"logged_in": s is not None, "name": self.display_name(s), "user": s.user if s else "",
                "kind": s.kind if s else "", "rank": s.rank if s else 0,
                "remain": self.remain(s), "idle_limit": self.idle_limit(),
                "levels": self.levels(s),
                "features": {k: self.feature_on(k) or (self.is_vendorish(s) and self.data["features"][k]["open"]) for k in FEATURE_KEYS},
                "buttons": dict(self.data["buttons"]),
                "can": {w: self.can(s, w) for w in ("accounts", "perms", "features", "autologout", "buttons", "buttons_view", "own_pw", "temps", "vendor_pw")},
                "vendor_page": self.is_vendorish(s),
                "unlock_remain": self.unlock_remain(s)}
        if s and s.kind == "temp":
            t = self._find_temp(s.user)
            info["expire"] = t and t.get("expire")
        return info

    # ---- 設定頁資料
    def view(self, s):
        """權限頁、廠商設定頁要顯示的資料（依登入者過濾）"""
        d = self.data
        out = {"items": [], "features": [], "buttons": [], "me": self.me(s)}
        vend = self.is_vendorish(s)
        unl = s is not None and s.kind == "oem" and self.oem_unlocked(s)
        for key, cat, name, feat, boss_list, _ in perm_items_all():
            p = d["perms"][key]
            if not vend and not unl:
                if not p.get("open") or (feat and not d["features"][feat]["open"]):
                    continue
                if s.kind == "acct" and (not boss_list or self.level(s, key) == HIDE):
                    continue
                if s.kind == "oem" and self.column_chain(key)[0] == HIDE and not boss_list:
                    continue
            is_open = bool(p.get("open")) and (not key.startswith("feat.") or bool(d["features"][feat]["open"]))
            out["items"].append({"key": key, "cat": cat, "name": name, "feature": feat if key.startswith("feat.") else None,
                                 "open": is_open, "oem": int(p.get("oem", 0)),
                                 "c1": int(p.get("1", 0)), "c2": int(p.get("2", 0)), "c3": int(p.get("3", 0)),
                                 "view_only": key in VIEW_ONLY_ITEMS, "chain": self.column_chain(key)})
        for k, name, note, _ in FEATURES:
            f = d["features"][k]
            if not vend and not unl and not f.get("open"):
                continue
            out["features"].append({"key": k, "name": name, "note": note, "open": bool(f.get("open")), "use": bool(f.get("use"))})
        out["buttons"] = [{"key": k, "name": n, "need": int(d["buttons"].get(k, 0) or 0)} for k, n, _ in BUTTONS]
        out["autologout"] = dict(d["autologout"])
        if self.can(s, "accounts"):
            accs = []
            for i, a in enumerate(d["accounts"]):
                if s.kind == "acct" and i + 1 <= s.rank:
                    continue  # 主管只列下面兩個層級
                accs.append({"rank": i + 1, "name": a["name"], "user": a["user"], "pw": a["pw"], "enabled": bool(a.get("enabled")),
                             "pw_self": bool(a.get("pw_self", i == 1))})
            out["accounts"] = accs
        out["account_names"] = [a["name"] for a in d["accounts"]]
        if vend:
            o = d["oem"]
            out["oem"] = {"enabled": bool(o.get("enabled")), "name": o.get("name", ""), "user": o.get("user", ""),
                          "has_pw": bool(o.get("pw")), "allow": dict(o["allow"])}
            out["vendor_user"] = d["vendor"]["user"]
            out["oem_allow_items"] = [list(x) for x in OEM_ALLOW]
            if self.can(s, "temps"):
                now = self.clock()
                out["temps"] = [{"user": t["user"], "pw": t["pw"], "hours": t.get("hours"),
                                 "expire": t.get("expire"), "created": t.get("created"),
                                 "valid": self._temp_valid(t), "revoked": bool(t.get("revoked")),
                                 "remain": max(0, int(float(t.get("expire", 0)) - now))} for t in d["temps"]]
            if s.kind == "vendor":
                now = self.clock()
                out["unlocks"] = [{"code": t["code"], "hours": t.get("hours"), "expire": t.get("expire"),
                                   "valid": self._temp_valid(t), "revoked": bool(t.get("revoked")),
                                   "remain": max(0, int(float(t.get("expire", 0)) - now))} for t in d["unlocks"]]
        out["unlocked"] = unl
        return out

    def save(self, s, req):
        """儲存權限頁 / 廠商設定頁；req 只放有改的部分。回傳變更說明清單"""
        if s is None:
            raise AuthError("請先登入")
        changes = []
        remap = {}        # 帳戶換位置：已經登入的人跟著自己的帳戶走，不能變成別人的權限
        with self.lock:
            new = json.loads(json.dumps(self.data))
            if "accounts" in req:
                if not self.can(s, "accounts"):
                    raise AuthError("沒有權限設定帳號")
                seen = {}
                for a in req["accounts"]:
                    r = int(a["rank"])
                    if r not in (1, 2, 3) or r in seen:
                        raise AuthError("帳戶資料錯誤")
                    if s.kind == "acct" and r <= s.rank:
                        raise AuthError("只能設定下面層級的帳號")
                    seen[r] = a
                cur = new["accounts"]
                for r, a in seen.items():
                    acc = cur[r - 1]
                    if "user" in a and str(a["user"]).strip() != acc["user"]:
                        acc["user"] = str(a["user"]).strip()
                    if "pw" in a and str(a["pw"]) != acc["pw"]:
                        acc["pw"] = self._check_pw(a["pw"])
                        changes.append("%s 密碼已變更" % acc["name"])
                    if "enabled" in a:
                        acc["enabled"] = bool(a["enabled"])
                    if "pw_self" in a and bool(a["pw_self"]) != bool(acc.get("pw_self", r == 2)):
                        acc["pw_self"] = bool(a["pw_self"])
                        changes.append("%s %s改自己的密碼" % (acc["name"], "可以" if acc["pw_self"] else "不能"))
                    if "name" in a and not (s.kind == "acct"):
                        nm = str(a["name"]).strip()[:12]
                        if not nm:
                            raise AuthError("層級名稱不可空白")
                        acc["name"] = nm
                if "order" in req and self.is_vendorish(s):
                    order = [int(x) for x in req["order"]]
                    if sorted(order) != [1, 2, 3]:
                        raise AuthError("排序資料錯誤")
                    new["accounts"] = [cur[i - 1] for i in order]
                    remap = {old: k + 1 for k, old in enumerate(order)}
                    # 權限欄位跟著帳戶走
                    for p in new["perms"].values():
                        vals = [p[str(i)] for i in order]
                        p["1"], p["2"], p["3"] = vals
                self._check_unique(new)
                changes.append("帳號設定已儲存")
            if "perms" in req:
                if not self.can(s, "perms"):
                    raise AuthError("沒有權限調整權限表")
                for key, v in req["perms"].items():
                    if key not in new["perms"]:
                        continue
                    p = new["perms"][key]
                    if self.is_vendorish(s):
                        cols = ("open", "oem", "1", "2", "3")
                    elif s.kind == "oem":
                        cols = ("open", "oem", "1", "2", "3") if self.oem_unlocked(s) else ("1", "2", "3")
                    else:
                        cols = tuple(str(i) for i in range(s.rank + 1, 4))
                    for col in cols:
                        if col in v:
                            p[col] = bool(v[col]) if col == "open" else max(0, min(2, int(v[col])))
                    # 不能高過自己（非廠商）
                    if not self.is_vendorish(s):
                        if s.kind == "oem" and self.oem_unlocked(s):
                            mine = EDIT
                        else:
                            mine = self.column_chain(key)[0 if s.kind == "oem" else s.rank]
                        for col in cols:
                            if col != "open" and p[col] > mine:
                                p[col] = mine
                changes.append("權限表已儲存")
            if "features" in req:
                for key, v in req["features"].items():
                    if key not in new["features"]:
                        continue
                    f = new["features"][key]
                    if "open" in v and bool(v["open"]) != f["open"]:
                        if not self.is_vendorish(s) and not (s.kind == "oem" and self.oem_unlocked(s)):
                            raise AuthError("只有廠商能開放或鎖住選用功能")
                        f["open"] = bool(v["open"])
                    if "use" in v and bool(v["use"]) != f["use"]:
                        if not self.can(s, "features"):
                            raise AuthError("沒有權限切換功能使用")
                        if not f["open"] and not self.is_vendorish(s) and not (s.kind == "oem" and self.oem_unlocked(s)):
                            raise AuthError("這個功能沒有開放")
                        f["use"] = bool(v["use"])
                        changes.append("功能「%s」%s" % (dict((k, n) for k, n, _, _ in FEATURES)[key], "使用" if f["use"] else "不使用"))
            if "autologout" in req:
                if not self.can(s, "autologout"):
                    raise AuthError("沒有權限修改自動登出")
                a = req["autologout"]
                m = int(a.get("minutes", new["autologout"]["minutes"]))
                if not 1 <= m <= 120:
                    raise AuthError("自動登出時間要 1～120 分鐘")
                new["autologout"] = {"enabled": bool(a.get("enabled", True)), "minutes": m}
                changes.append("自動登出：%s" % ("%d 分鐘" % m if new["autologout"]["enabled"] else "不使用"))
            if "buttons" in req:
                if not self.can(s, "buttons"):
                    raise AuthError("沒有權限修改按鈕密碼保護")
                for k, v in req["buttons"].items():
                    if k in new["buttons"]:
                        v = int(v or 0)
                        if v not in (0, 1, 2, 3):
                            raise AuthError("按鈕保護層級錯誤")
                        new["buttons"][k] = v
                changes.append("按鈕密碼保護已儲存")
            if "oem" in req:
                if not self.is_vendorish(s):
                    raise AuthError("只有廠商能設定機械廠帳號")
                o, v = new["oem"], req["oem"]
                if "user" in v:
                    o["user"] = str(v["user"]).strip()
                if "name" in v:
                    o["name"] = str(v["name"]).strip()[:20]
                if "enabled" in v:
                    o["enabled"] = bool(v["enabled"])
                for k, _ in OEM_ALLOW:
                    if k in (v.get("allow") or {}):
                        o["allow"][k] = bool(v["allow"][k])
                if v.get("pw"):
                    o["pw"] = _hash(self._check_pw(v["pw"]))
                    changes.append("機械廠密碼已重設")
                self._check_unique(new)
                changes.append("機械廠帳號已儲存")
            self.data = new
            for ss in self.sessions.values():
                if ss.kind == "acct" and ss.rank in remap:
                    ss.rank = remap[ss.rank]
            self._save()
        for c in changes:
            self.event("%s（%s）" % (c, self.display_name(s)), "設定")
        return changes

    def _check_unique(self, d):
        users = [d["vendor"]["user"], d["oem"]["user"]] + [a["user"] for a in d["accounts"]] + [t["user"] for t in d["temps"]]
        low = []
        for u in users:
            u = str(u).strip()
            if not u:
                raise AuthError("帳號不可空白")
            if len(u) > 32 or any(c not in USER_RE_OK for c in u):
                raise AuthError("帳號「%s」只能用英文字母、數字和 . _ - @，最多 32 字" % u)
            if u.lower() in low:
                raise AuthError("帳號「%s」重複了" % u)
            low.append(u.lower())

    # ---- 密碼
    def change_own_password(self, s, old, new):
        if s is None:
            raise AuthError("請先登入")
        if not self.can(s, "own_pw"):
            raise AuthError("沒有權限改密碼")
        new = self._check_pw(new)
        with self.lock:
            d = self.data
            if s.kind == "vendor":
                if not _check_hash(old, d["vendor"]["pw"]):
                    raise AuthError("舊密碼不正確")
                d["vendor"]["pw"] = _hash(new)
            elif s.kind == "oem":
                if not _check_hash(old, d["oem"]["pw"]):
                    raise AuthError("舊密碼不正確")
                d["oem"]["pw"] = _hash(new)
            elif s.kind == "acct":
                a = d["accounts"][s.rank - 1]
                if not _same(str(a["pw"]), str(old)):
                    raise AuthError("舊密碼不正確")
                a["pw"] = new
            else:
                raise AuthError("臨時帳號不能改密碼")
            self._save()
        self.event("%s 變更了自己的密碼" % self.display_name(s), "設定")

    # ---- 臨時帳號
    def temp_add(self, s, user, pw, hours):
        if not self.can(s, "temps"):
            raise AuthError("只有廠商能新增臨時帳號")
        hours = int(hours)
        if not 1 <= hours <= 72:
            raise AuthError("有效時間要 1～72 小時")
        with self.lock:
            user = self._check_user_name(user)
            pw = self._check_pw(pw)
            now = self.clock()
            self.data["temps"].append({"user": user, "pw": pw, "hours": hours, "created": now, "expire": now + hours * 3600})
            self._save()
        self.event("新增臨時帳號 %s（%d 小時，到 %s）" % (user, hours, _fmt(now + hours * 3600)), "登入")

    def temp_revoke(self, s, user):
        if not self.can(s, "temps"):
            raise AuthError("只有廠商能作廢臨時帳號")
        with self.lock:
            t = self._find_temp(user)
            if t is None:
                raise AuthError("找不到這個臨時帳號")
            t["revoked"] = True
            self._save()
            for tok, ss in list(self.sessions.items()):
                if ss.kind == "temp" and ss.user == user:
                    self.sessions.pop(tok, None)
        self.event("作廢臨時帳號 %s" % user, "登入")

    def temp_delete(self, s, user):
        if not self.can(s, "temps"):
            raise AuthError("只有廠商能刪除臨時帳號")
        with self.lock:
            t = self._find_temp(user)
            if t is None:
                raise AuthError("找不到這個臨時帳號")
            if self._temp_valid(t):
                raise AuthError("還有效的臨時帳號要先作廢")
            self.data["temps"].remove(t)
            self._save()
        self.event("刪除臨時帳號 %s" % user, "登入")

    # ---- 機械廠解鎖密碼（廠商給，有時效；機械廠輸入後可以改廠商沒開放的項目）
    def _find_unlock(self, code):
        for t in self.data["unlocks"]:
            if _same(str(t["code"]), str(code)):
                return t
        return None

    def oem_unlocked(self, s):
        if s is None or s.kind != "oem" or not s.unlock:
            return False
        t = self._find_unlock(s.unlock)
        return t is not None and self._temp_valid(t)

    def unlock_remain(self, s):
        if not self.oem_unlocked(s):
            return None
        t = self._find_unlock(s.unlock)
        return max(0, int(float(t.get("expire", 0)) - self.clock()))

    def unlock_add(self, s, code, hours):
        if s is None or s.kind != "vendor":
            raise AuthError("只有廠商能新增解鎖密碼")
        hours = int(hours)
        if not 1 <= hours <= 72:
            raise AuthError("有效時間要 1～72 小時")
        code = self._check_pw(code)
        with self.lock:
            if self._find_unlock(code) is not None:
                raise AuthError("這組解鎖密碼已經有了")
            now = self.clock()
            self.data["unlocks"].append({"code": code, "hours": hours, "created": now, "expire": now + hours * 3600})
            self._save()
        self.event("新增機械廠解鎖密碼（%d 小時，到 %s）" % (hours, _fmt(now + hours * 3600)), "設定")

    def unlock_revoke(self, s, code, delete=False):
        if s is None or s.kind != "vendor":
            raise AuthError("只有廠商能作廢解鎖密碼")
        with self.lock:
            t = self._find_unlock(code)
            if t is None:
                raise AuthError("找不到這組解鎖密碼")
            if delete:
                if self._temp_valid(t):
                    raise AuthError("還有效的解鎖密碼要先作廢")
                self.data["unlocks"].remove(t)
            else:
                t["revoked"] = True
            self._save()
        self.event("%s機械廠解鎖密碼" % ("刪除" if delete else "作廢"), "設定")

    def unlock_use(self, s, code):
        if s is None or s.kind != "oem":
            raise AuthError("解鎖密碼只給機械廠使用")
        with self.lock:
            n, ts = self.fails.get("unlock", (0, 0))
            if n >= 5 and time.monotonic() - ts < 60:
                raise AuthError("解鎖密碼錯誤太多次，請 1 分鐘後再試")
            t = self._find_unlock(str(code).strip())
            if t is None or not self._temp_valid(t):
                self.fails["unlock"] = (n + 1, time.monotonic())
                raise AuthError("解鎖密碼錯誤或已過期")
            self.fails.pop("unlock", None)
            s.unlock = t["code"]
        self.event("機械廠用解鎖密碼解鎖（到 %s）" % _fmt(float(t["expire"])), "設定")

    def unlock_end(self, s):
        if s is not None and s.kind == "oem" and s.unlock:
            s.unlock = None
            self.event("機械廠結束解鎖", "設定")

    def expire_sweep(self):
        """定時呼叫：到期的臨時帳號、閒置的連線強制登出"""
        with self.lock:
            toks = list(self.sessions)
        for t in toks:
            self.get(t)


def gen_password(n=8):
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(chars) for _ in range(n))


def _fmt(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


PERM_INDEX = {x[0]: x for x in perm_items_all()}

# 設定檔路徑 → 權限項目（儲存設定時檢查）
CONFIG_PERM = [
    ("aoi.position", "aoi.tools"), ("tools", "aoi.tools"), ("timing", "aoi.timing"), ("lsgain", "aoi.timing"), ("road", "aoi.dev"),
    ("shift", "prod.shift"), ("oee", "prod.oee"), ("backup", "data.backup"),
    ("alarm.resets", "alarm.reset"), ("alarm", "alarm.list"), ("plcs", "conn.plcs"), ("run_mode", "conn.plcs"),
    ("aoi.ftp_ng_only", "aoi.dev"), ("iv4.auto_result", "aoi.dev"),
    ("reject_dev", "aoi.dev"), ("reject", "prod.reject"),
    ("downtime", "prod.stop"), ("report", "data.report"), ("notify", "feat.notify"), ("spc", "feat.spc"),
    ("file.prefix", "data.file"), ("file.folder", "data.file"),
    ("aoi.folder", "data.file"), ("aoi.name", "data.file"),
    ("aoi.delay_ms", "prod.delay"),
    ("plc", "conn"), ("iv4", "conn"), ("ftp", "conn"), ("web", "conn"), ("device_map", "conn"),
    ("speed.wheels", "prod.circ"), ("speed.wheel", "prod.circ"),
    ("speed", "live.tags"), ("collect", "live.tags"), ("cfg_ver", "live.tags"),
    ("io", "live.tags"), ("chart", "live.tags"), ("tags", "live.tags"),
    ("aoi", "aoi.dev"),
]


def config_perm(path):
    for prefix, key in CONFIG_PERM:
        if path == prefix or path.startswith(prefix + "."):
            return key
    return None


def config_diff(old, new, prefix=""):
    """回傳有變動的路徑清單（dict 逐層比，list 整個比）"""
    out = []
    if isinstance(old, dict) and isinstance(new, dict):
        for k in set(old) | set(new):
            p = prefix + "." + k if prefix else k
            if k not in old or k not in new:
                out.append(p)
            else:
                out += config_diff(old[k], new[k], p)
    elif old != new:
        out.append(prefix)
    return out
