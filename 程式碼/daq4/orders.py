# -*- coding: utf-8 -*-
"""AOI生產優化系統 v4.3 客戶 → 廠 → 版號

三層：客戶（名稱、備註）→ 廠（廠名）→ 版號（版號、備註、紙幅 mm、存入時間、配方）。
同一個廠底下版號不可重複（不分大小寫）；不同廠可以有一樣的版號。
配方、照片資料夾檔名綁在「廠」上（廠代號 fid 全系統唯一，畫面和 API 用它當 cid）。
資料存在 orders.json，永遠不會被清除或恢復出廠。
舊格式自動升級：
  v4.1 步驟 2 之前（客戶、版號兩份清單）→ 先轉成 v4.2；
  v4.2（客戶＝名稱＋廠，版號掛在客戶下）→ 同名客戶合併、廠變成第二層；原檔另存 orders.json.v42.bak。
"""
import os
import json
import shutil
import threading
import datetime

MAX_NAME = 40
MAX_NOTE = 100
BAD_CHARS = set('\\/:*?"<>|\r\n\t')
OLD_VERSIONS_CUSTOMER = "（舊版號）"


class OrderError(Exception):
    pass


MAX_TOOL = 64
RECIPE_META = ("copied_from", "saved", "by")


def _num(v, what):
    if v is None or v == "":
        return None
    try:
        x = int(v)
    except (TypeError, ValueError):
        raise OrderError("%s要是整數" % what)
    if not -9999999 <= x <= 9999999:
        raise OrderError("%s超出 -9999999～9999999" % what)
    return x


def clean_recipe(r, keep_meta=False):
    """檢查配方內容，回傳整理過的 dict（錯誤丟 OrderError）
    program：IV4 程式 0～127；tools：[{tool, lower, upper}]；ocr：{"05": 基準文字}；
    speed_set：設定車速（None＝不改）；reject：剔除與警報設定（None＝不改）"""
    if not isinstance(r, dict):
        raise OrderError("配方格式不對")
    out = {}
    p = r.get("program")
    if p is None or p == "":
        out["program"] = None
    else:
        try:
            p = int(p)
        except (TypeError, ValueError):
            raise OrderError("IV4 程式編號要是 0～127")
        if not 0 <= p <= 127:
            raise OrderError("IV4 程式編號要是 0～127")
        out["program"] = p
    tools, seen = [], set()
    for t in r.get("tools") or []:
        try:
            n = int(t.get("tool"))
        except (TypeError, ValueError, AttributeError):
            raise OrderError("工具編號要是 0～64")
        if not 0 <= n <= MAX_TOOL or n in seen:
            raise OrderError("工具編號 %s 不對或重複" % t.get("tool"))
        seen.add(n)
        lo, hi = _num(t.get("lower"), "工具 %02d 下限" % n), _num(t.get("upper"), "工具 %02d 上限" % n)
        if lo is None and hi is None:
            continue
        if lo is not None and hi is not None and lo > hi:
            raise OrderError("工具 %02d 下限不能大於上限" % n)
        tools.append({"tool": n, "lower": lo, "upper": hi})
    out["tools"] = sorted(tools, key=lambda x: x["tool"])
    ocr = {}
    for k, v in (r.get("ocr") or {}).items():
        try:
            n = int(k)
        except (TypeError, ValueError):
            raise OrderError("OCR 工具編號不對")
        v = str(v if v is not None else "")
        if len(v) > 32 or "," in v or "\r" in v or "\n" in v:
            raise OrderError("工具 %02d 基準文字最多 32 個字，不可有逗號" % n)
        if not 1 <= n <= MAX_TOOL:
            raise OrderError("OCR 工具編號要是 01～64")
        ocr["%02d" % n] = v
    out["ocr"] = ocr
    sp = r.get("speed_set")
    if sp is None or sp == "":
        out["speed_set"] = None
    else:
        try:
            out["speed_set"] = float(sp)
        except (TypeError, ValueError):
            raise OrderError("設定車速要是數字")
        if not 0 <= out["speed_set"] <= 100000:
            raise OrderError("設定車速超出範圍")
    rj = r.get("reject")
    out["reject"] = dict(rj) if isinstance(rj, dict) else None
    tm = {}
    for k, v in (r.get("timing") or {}).items() if isinstance(r.get("timing"), dict) else []:
        if v is None or v == "":
            continue
        try:
            tm[str(k)] = float(v)
        except (TypeError, ValueError):
            raise OrderError("拍照時機「%s」要是數字" % k)
    out["timing"] = tm
    if keep_meta:
        for k in RECIPE_META:
            if r.get(k):
                out[k] = str(r[k])
    return out


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def _today():
    return datetime.date.today().strftime("%Y-%m-%d")


NO_FACTORY = "（不分廠）"
SORTS = ("new", "old", "az")
PAGE = 30


def customer_label(c, f=None):
    return (c["name"] + (" " + f["name"] if f is not None else "")).strip() if c else ""


def _paper(v):
    if v is None or v == "":
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise OrderError("紙幅要是數字（mm）")
    if not 50 <= x <= 5000:
        raise OrderError("紙幅要 50～5000 mm")
    return round(x, 1)


class OrderBook:
    def __init__(self, path, event=None):
        self.path = path
        self.event = event or (lambda *a, **k: None)
        self.lock = threading.RLock()
        self.data = self._empty()
        self.version = 1
        self._load()

    @staticmethod
    def _empty():
        return {"fmt": 3, "customers": [], "current": {"cid": "", "fid": "", "version": ""}, "next_id": 1}

    # ---- 檔案
    def _load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8-sig") as f:
                d = json.load(f)
            if isinstance(d, dict) and "customers" not in d and ("customer" in d or "version" in d):
                d = self._from_step2(d)
                self._from_v42(d, note="（從 v4.1 舊格式）")
                return
            if isinstance(d, dict) and int(d.get("fmt", 2) or 2) < 3:
                self._from_v42(d)
                return
            self._read3(d)
        except Exception as e:  # noqa
            self.event("讀取客戶與版號清單失敗：%s" % e, "異常")

    def _ver_clean(self, v):
        nv = {"name": str(v.get("name", "")), "note": str(v.get("note", "")), "created": str(v.get("created", "")),
              "paper": None}
        try:
            nv["paper"] = _paper(v.get("paper"))
        except OrderError:
            pass
        if isinstance(v.get("recipe"), dict):
            try:
                nv["recipe"] = clean_recipe(v["recipe"], keep_meta=True)
            except OrderError:
                pass
        return nv

    def _read3(self, d):
        nid = int(d.get("next_id", 1) or 1)
        ids = set()
        for x in d.get("customers", []):
            if not isinstance(x, dict) or not str(x.get("name", "")).strip():
                continue
            cid = str(x.get("id") or "")
            if not cid or cid in ids:
                cid = "c%d" % nid
                nid += 1
            ids.add(cid)
            cu = {"id": cid, "name": str(x["name"]), "note": str(x.get("note", "")), "created": str(x.get("created", "")),
                  "factories": []}
            for f in x.get("factories", []):
                if not isinstance(f, dict) or not str(f.get("name", "")).strip():
                    continue
                fid = str(f.get("id") or "")
                if not fid or fid in ids:
                    fid = "f%d" % nid
                    nid += 1
                ids.add(fid)
                fa = {"id": fid, "name": str(f["name"]), "created": str(f.get("created", "")),
                      "versions": [self._ver_clean(v) for v in f.get("versions", [])
                                   if isinstance(v, dict) and str(v.get("name", "")).strip()]}
                pn = f.get("photo_name")
                if isinstance(pn, dict) and pn.get("mode") == "custom" and str(pn.get("prefix", "")).strip():
                    fa["photo_name"] = {"mode": "custom", "prefix": str(pn["prefix"]).strip()[:MAX_NAME]}
                cu["factories"].append(fa)
            self.data["customers"].append(cu)
        for k in ids:
            if k[1:].isdigit():
                nid = max(nid, int(k[1:]) + 1)
        self.data["next_id"] = nid
        cur = d.get("current") or {}
        c, f = self._cust(str(cur.get("cid", ""))), None
        if c is not None:
            self.data["current"]["cid"] = c["id"]
            f = self._fac(c, str(cur.get("fid", "")))
            if f is not None:
                self.data["current"]["fid"] = f["id"]
                i = self._ver(f, str(cur.get("version", "")))
                if i is not None:
                    self.data["current"]["version"] = f["versions"][i]["name"]

    @staticmethod
    def _from_step2(d):
        """v4.1 步驟 2 之前：客戶、版號兩份獨立清單 → v4.2 格式"""
        def items(k):
            return [{"name": str(x.get("name", "")).strip(), "note": str(x.get("note", "")),
                     "created": str(x.get("created", ""))}
                    for x in d.get(k, []) if isinstance(x, dict) and str(x.get("name", "")).strip()]
        olds, oldv = items("customer"), items("version")
        cur = d.get("current") or {}
        custs = [{"id": "c%d" % (i + 1), "name": o["name"], "factory": "", "note": o["note"], "created": o["created"],
                  "versions": []} for i, o in enumerate(olds)]
        cname = str(cur.get("customer", "")).strip()
        owner = next((c for c in custs if c["name"].lower() == cname.lower()), None) if cname else None
        if oldv and owner is None:
            owner = {"id": "c%d" % (len(custs) + 1), "name": OLD_VERSIONS_CUSTOMER, "factory": "",
                     "note": "升級時自動建立：舊版號原本不屬於任何客戶", "created": _today(), "versions": []}
            custs.append(owner)
        if owner is not None:
            owner["versions"] = oldv
        return {"customers": custs, "next_id": len(custs) + 1,
                "current": {"cid": owner["id"] if owner and cname else "",
                            "version": str(cur.get("version", "")) if owner and cname else ""}}

    def _from_v42(self, d, note=""):
        """v4.2：客戶（名稱＋廠）→ 客戶（同名合併）→ 廠 → 版號"""
        cur = d.get("current") or {}
        cur_cid, cur_ver = str(cur.get("cid", "")), str(cur.get("version", ""))
        nid = 1
        merged = 0
        newcur = {"cid": "", "fid": "", "version": ""}
        for x in d.get("customers", []):
            if not isinstance(x, dict) or not str(x.get("name", "")).strip():
                continue
            name = str(x["name"]).strip()
            c = self._find_cust(name)
            if c is None:
                c = {"id": "c%d" % nid, "name": name, "note": str(x.get("note", "")), "created": str(x.get("created", "")),
                     "factories": []}
                nid += 1
                self.data["customers"].append(c)
            else:
                merged += 1
                if x.get("note") and x.get("note") not in c["note"]:
                    c["note"] = (c["note"] + "；" + str(x["note"])).strip("；")[:MAX_NOTE]
            fname = str(x.get("factory", "")).strip() or NO_FACTORY
            f = self._find_fac(c, fname)
            if f is None:
                f = {"id": "f%d" % nid, "name": fname, "created": str(x.get("created", "")), "versions": []}
                nid += 1
                c["factories"].append(f)
            for v in x.get("versions", []):
                if isinstance(v, dict) and str(v.get("name", "")).strip() and self._ver(f, v["name"]) is None:
                    f["versions"].append(self._ver_clean(v))
            pn = x.get("photo_name")
            if isinstance(pn, dict) and pn.get("mode") == "custom" and str(pn.get("prefix", "")).strip():
                f["photo_name"] = {"mode": "custom", "prefix": str(pn["prefix"]).strip()[:MAX_NAME]}
            if str(x.get("id", "")) == cur_cid and cur_cid:
                newcur = {"cid": c["id"], "fid": f["id"], "version": ""}
                i = self._ver(f, cur_ver)
                if i is not None:
                    newcur["version"] = f["versions"][i]["name"]
        self.data["next_id"] = nid
        self.data["current"] = newcur
        try:
            if os.path.exists(self.path):
                shutil.copyfile(self.path, self.path + ".v42.bak")
            self._save()
        except OSError:
            pass
        nf = sum(len(c["factories"]) for c in self.data["customers"])
        nv = sum(len(f["versions"]) for c in self.data["customers"] for f in c["factories"])
        self.event("客戶與版號清單升級成「客戶 → 廠 → 版號」%s：%d 個客戶、%d 個廠、%d 個版號（同名客戶合併 %d 筆）；原檔另存 orders.json.v42.bak"
                   % (note, len(self.data["customers"]), nf, nv, merged), "設定")

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
        self.version += 1

    # ---- 尋找
    def _cust(self, cid):
        for c in self.data["customers"]:
            if c["id"] == cid:
                return c
        return None

    def _find_cust(self, name):
        n = str(name).strip().lower()
        for c in self.data["customers"]:
            if c["name"].lower() == n:
                return c
        return None

    @staticmethod
    def _fac(c, fid):
        for f in c["factories"]:
            if f["id"] == fid:
                return f
        return None

    @staticmethod
    def _find_fac(c, name):
        n = str(name).strip().lower()
        for f in c["factories"]:
            if f["name"].lower() == n:
                return f
        return None

    def _fac_any(self, fid):
        """廠代號 → (客戶, 廠)"""
        for c in self.data["customers"]:
            for f in c["factories"]:
                if f["id"] == fid:
                    return c, f
        return None, None

    @staticmethod
    def _ver(f, name):
        key = str(name).strip().lower()
        if not key:
            return None
        for i, v in enumerate(f["versions"]):
            if v["name"].lower() == key:
                return i
        return None

    def _need_cust(self, cid):
        c = self._cust(str(cid or ""))
        if c is None:
            raise OrderError("找不到這個客戶（清單可能剛被修改，請重新整理）")
        return c

    def _need_fac(self, fid):
        c, f = self._fac_any(str(fid or ""))
        if f is None:
            raise OrderError("找不到這個廠（清單可能剛被修改，請重新整理）")
        return c, f

    def _nid(self, p):
        x = "%s%d" % (p, self.data["next_id"])
        self.data["next_id"] += 1
        return x

    @staticmethod
    def _text(s, what, maxlen, required=False, filename=False):
        s = str(s or "").strip()
        if required and not s:
            raise OrderError("%s不可空白" % what)
        if len(s) > maxlen:
            raise OrderError("%s最多 %d 個字" % (what, maxlen))
        if filename and any(c in BAD_CHARS for c in s):
            raise OrderError('%s不能有 \\ / : * ? " < > | 這些字（會用在檔名）' % what)
        return s

    # ---- 讀
    def current(self):
        """目前選用：cid、fid、customer、factory、version、paper（紙幅）；photo_prefix＝照片資料夾自訂開頭"""
        with self.lock:
            cur = self.data["current"]
            c = self._cust(cur["cid"])
            f = self._fac(c, cur["fid"]) if c else None
            v = None
            if f is not None and cur["version"]:
                i = self._ver(f, cur["version"])
                v = f["versions"][i] if i is not None else None
            pn = (f or {}).get("photo_name") or {}
            fname = f["name"] if f else ""
            return {"cid": c["id"] if c else "", "fid": f["id"] if f else "",
                    "customer": c["name"] if c else "",
                    "factory": "" if fname == NO_FACTORY else fname,
                    "version": v["name"] if v else "", "paper": v.get("paper") if v else None,
                    "photo_prefix": pn.get("prefix", "") if pn.get("mode") == "custom" else ""}

    def label(self, fid, ver=""):
        with self.lock:
            c, f = self._fac_any(fid)
            return (customer_label(c, f) + (" " + ver if ver else "")).strip() if f else ""

    def customers(self, q=""):
        """客戶清單（含廠數、版號數），q＝打字搜尋"""
        q = str(q or "").strip().lower()
        with self.lock:
            out = []
            for c in self.data["customers"]:
                if q and q not in c["name"].lower():
                    continue
                out.append({"id": c["id"], "name": c["name"], "note": c["note"], "created": c["created"],
                            "factories": len(c["factories"]), "versions": sum(len(f["versions"]) for f in c["factories"])})
            return out

    def factories(self, cid, q=""):
        q = str(q or "").strip().lower()
        with self.lock:
            c = self._cust(str(cid or ""))
            if c is None:
                return []
            out = []
            for f in c["factories"]:
                if q and q not in f["name"].lower():
                    continue
                last = max([v.get("created", "") for v in f["versions"]] or [""])
                out.append({"id": f["id"], "name": f["name"], "versions": len(f["versions"]), "last": last[:10],
                            "photo_name": dict(f.get("photo_name") or {"mode": "default"})})
            return out

    def versions(self, fid, q="", sort="new", offset=0, limit=PAGE):
        """版號清單：sort＝new（存入時間新→舊）／old／az；先給 limit 個，往下捲再拿 offset 之後的"""
        q = str(q or "").strip().lower()
        with self.lock:
            c, f = self._fac_any(str(fid or ""))
            if f is None:
                return {"items": [], "total": 0}
            vs = [(i, v) for i, v in enumerate(f["versions"]) if not q or q in v["name"].lower() or q in str(v.get("note") or "").lower()]
            # 存入順序：清單前面＝較新（新增時插在最前面）
            if sort == "old":
                vs.reverse()
            elif sort == "az":
                vs.sort(key=lambda x: x[1]["name"].lower())
            total = len(vs)
            offset, limit = max(0, int(offset or 0)), max(1, min(500, int(limit or PAGE)))
            items = [{"name": v["name"], "note": v["note"], "paper": v.get("paper"), "created": v["created"],
                      "has_recipe": bool(v.get("recipe"))} for _, v in vs[offset:offset + limit]]
            return {"items": items, "total": total, "offset": offset}

    # ---- 配方（每個 廠＋版號 一份；fid 當 cid 用）
    def _need_ver(self, fid, ver):
        c, f = self._need_fac(fid)
        i = self._ver(f, ver)
        if i is None:
            raise OrderError("找不到版號「%s」" % ver)
        return c, f, f["versions"][i]

    def get_recipe(self, fid, ver):
        with self.lock:
            r = self._need_ver(fid, ver)[2].get("recipe")
            return json.loads(json.dumps(r)) if r else None

    def set_recipe(self, fid, ver, recipe, who="", copied_from=""):
        r = None
        if recipe is not None:
            r = clean_recipe(recipe)
            r["saved"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if who:
                r["by"] = who
            if copied_from:
                r["copied_from"] = copied_from
        with self.lock:
            v = self._need_ver(fid, ver)[2]
            if r is None:
                v.pop("recipe", None)
            else:
                v["recipe"] = r
            self._save()
            return json.loads(json.dumps(r)) if r else None

    def set_photo_name(self, fid, mode, prefix=""):
        """照片資料夾檔名（綁 客戶＋廠）：default＝客戶_廠_版號_日期_時間；custom＝自訂開頭_日期_時間"""
        if mode not in ("default", "custom"):
            raise OrderError("檔名方式只能選預設或自訂")
        prefix = self._text(prefix, "自訂開頭", MAX_NAME, mode == "custom", True)
        with self.lock:
            c, f = self._need_fac(fid)
            old = f.get("photo_name") or {"mode": "default"}
            if mode == "default":
                f.pop("photo_name", None)
            else:
                f["photo_name"] = {"mode": "custom", "prefix": prefix}
            self._save()
            if old != (f.get("photo_name") or {"mode": "default"}):
                self.event("照片資料夾檔名（%s）：%s" % (customer_label(c, f), "自訂開頭 " + prefix if mode == "custom" else "預設 客戶_廠_版號_日期_時間"), "設定")

    def export_data(self):
        with self.lock:
            return json.loads(json.dumps(self.data))

    def import_data(self, d):
        if not isinstance(d, dict) or not isinstance(d.get("customers"), list):
            raise OSError("設定檔裡的客戶資料格式不對")
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            self.data = self._empty()
            self._load()
            self._save()
            self.version += 1

    def snapshot(self):
        """給畫面：客戶（含廠，不含版號，版號用 versions() 分頁拿）＋目前選用"""
        with self.lock:
            return {"customers": [{"id": c["id"], "name": c["name"], "note": c["note"],
                                   "factories": [{"id": f["id"], "name": f["name"], "versions": len(f["versions"]),
                                                  "last": max([v.get("created", "") for v in f["versions"]] or [""])[:10],
                                                  "photo_name": dict(f.get("photo_name") or {"mode": "default"})}
                                                 for f in c["factories"]]}
                                  for c in self.data["customers"]],
                    "current": self.current(), "rev": self.version}

    # ---- 客戶
    def add_customer(self, name, note="", select=False):
        name = self._text(name, "客戶名稱", MAX_NAME, True, True)
        note = self._text(note, "備註", MAX_NOTE)
        with self.lock:
            if self._find_cust(name) is not None:
                raise OrderError("客戶「%s」已經在清單裡" % name)
            c = {"id": self._nid("c"), "name": name, "note": note, "created": _today(), "factories": []}
            self.data["customers"].insert(0, c)
            if select:
                self.data["current"] = {"cid": c["id"], "fid": "", "version": ""}
            self._save()
            self.event("新增客戶：%s" % name, "設定")
            return c["id"]

    def edit_customer(self, cid, name, note):
        name = self._text(name, "客戶名稱", MAX_NAME, True, True)
        note = self._text(note, "備註", MAX_NOTE)
        with self.lock:
            c = self._need_cust(cid)
            o = self._find_cust(name)
            if o is not None and o is not c:
                raise OrderError("客戶「%s」已經在清單裡" % name)
            old = c["name"]
            c.update(name=name, note=note)
            self._save()
            self.event("修改客戶：%s%s" % (old, "" if old == name else " → " + name), "設定")

    def delete_customer(self, cid):
        with self.lock:
            c = self._need_cust(cid)
            if self.data["current"]["cid"] == c["id"]:
                raise OrderError("目前選用中的客戶不能刪除，請先切換到其他客戶")
            nf = len(c["factories"])
            nv = sum(len(f["versions"]) for f in c["factories"])
            self.data["customers"].remove(c)
            self._save()
            self.event("刪除客戶：%s（含 %d 個廠、%d 個版號）" % (c["name"], nf, nv), "設定")
            return nv

    # ---- 廠
    def add_factory(self, cid, name, select=False):
        name = self._text(name, "廠名", MAX_NAME, True, True)
        with self.lock:
            c = self._need_cust(cid)
            if self._find_fac(c, name) is not None:
                raise OrderError("客戶「%s」已經有「%s」" % (c["name"], name))
            f = {"id": self._nid("f"), "name": name, "created": _today(), "versions": []}
            c["factories"].append(f)
            if select:
                self.data["current"] = {"cid": c["id"], "fid": f["id"], "version": ""}
            self._save()
            self.event("新增廠：%s" % customer_label(c, f), "設定")
            return f["id"]

    def edit_factory(self, fid, name):
        name = self._text(name, "廠名", MAX_NAME, True, True)
        with self.lock:
            c, f = self._need_fac(fid)
            o = self._find_fac(c, name)
            if o is not None and o is not f:
                raise OrderError("客戶「%s」已經有「%s」" % (c["name"], name))
            old = f["name"]
            f["name"] = name
            self._save()
            self.event("修改廠：%s %s%s" % (c["name"], old, "" if old == name else " → " + name), "設定")

    def delete_factory(self, fid):
        with self.lock:
            c, f = self._need_fac(fid)
            if self.data["current"]["fid"] == f["id"]:
                raise OrderError("目前選用中的廠不能刪除，請先切換到其他廠")
            n = len(f["versions"])
            c["factories"].remove(f)
            self._save()
            self.event("刪除廠：%s（含 %d 個版號）" % (customer_label(c, f), n), "設定")
            return n

    # ---- 版號
    def add_version(self, fid, name, note="", paper=None, select=False):
        name = self._text(name, "版號", MAX_NAME, True, True)
        note = self._text(note, "版號備註", MAX_NOTE)
        paper = _paper(paper)
        with self.lock:
            c, f = self._need_fac(fid)
            if self._ver(f, name) is not None:
                raise OrderError("%s 已經有版號「%s」" % (customer_label(c, f), name))
            f["versions"].insert(0, {"name": name, "note": note, "paper": paper, "created": _now()})
            if select:
                self.data["current"] = {"cid": c["id"], "fid": f["id"], "version": name}
            self._save()
            self.event("新增版號：%s（%s）" % (name, customer_label(c, f)), "設定")
            return name

    def edit_version(self, fid, old, name, note, paper=None):
        name = self._text(name, "版號", MAX_NAME, True, True)
        note = self._text(note, "版號備註", MAX_NOTE)
        paper = _paper(paper)
        with self.lock:
            c, f = self._need_fac(fid)
            i = self._ver(f, old)
            if i is None:
                raise OrderError("找不到版號「%s」" % old)
            j = self._ver(f, name)
            if j is not None and j != i:
                raise OrderError("%s 已經有版號「%s」" % (customer_label(c, f), name))
            oldname = f["versions"][i]["name"]
            f["versions"][i].update(name=name, note=note, paper=paper)
            cur = self.data["current"]
            if cur["fid"] == f["id"] and cur["version"] == oldname:
                cur["version"] = name
            self._save()
            self.event("修改版號：%s%s（%s）" % (oldname, "" if oldname == name else " → " + name, customer_label(c, f)), "設定")

    def is_current_version(self, fid, name):
        with self.lock:
            cur = self.data["current"]
            return cur["fid"] == str(fid or "") and cur["version"].lower() == str(name or "").strip().lower() != ""

    def delete_version(self, fid, name):
        with self.lock:
            c, f = self._need_fac(fid)
            i = self._ver(f, name)
            if i is None:
                raise OrderError("找不到版號「%s」" % name)
            n = f["versions"].pop(i)["name"]
            cur = self.data["current"]
            if cur["fid"] == f["id"] and cur["version"] == n:
                cur["version"] = ""
            self._save()
            self.event("刪除版號：%s（%s）" % (n, customer_label(c, f)), "設定")

    # ---- 選用
    def select_customer(self, cid):
        with self.lock:
            cid = str(cid or "")
            c = self._need_cust(cid) if cid else None
            if self.data["current"]["cid"] == cid:
                return
            # 這個客戶最近用的廠；沒有的話，只有一個廠就直接選那個廠
            fid = ""
            if c:
                last = c.get("last_fid", "")
                if last and self._fac(c, last) is not None:
                    fid = last
                elif len(c["factories"]) == 1:
                    fid = c["factories"][0]["id"]
            self.data["current"] = {"cid": cid, "fid": fid, "version": ""}
            self._save()
            self.event("切換客戶：%s" % (c["name"] if c else "（不選）"), "操作")

    def select_factory(self, fid):
        with self.lock:
            fid = str(fid or "")
            cur = self.data["current"]
            if not fid:
                if cur["fid"]:
                    cur.update(fid="", version="")
                    self._save()
                return
            c, f = self._need_fac(fid)
            if cur["cid"] != c["id"]:
                raise OrderError("請先選客戶「%s」" % c["name"])
            if cur["fid"] == fid:
                return
            cur.update(fid=fid, version="")
            c["last_fid"] = fid
            self._save()
            self.event("切換廠：%s" % customer_label(c, f), "操作")

    def select_version(self, name):
        with self.lock:
            cur = self.data["current"]
            c = self._cust(cur["cid"])
            f = self._fac(c, cur["fid"]) if c else None
            name = str(name or "").strip()
            if name:
                if f is None:
                    raise OrderError("請先選客戶和廠，再選版號")
                i = self._ver(f, name)
                if i is None:
                    raise OrderError("%s 沒有版號「%s」" % (customer_label(c, f), name))
                name = f["versions"][i]["name"]
            if cur["version"] == name:
                return
            cur["version"] = name
            self._save()
            self.event("切換版號：%s" % (name or "（不選）"), "操作")

    # ---- 主畫面「新增」：客戶＋廠＋版號一次存好並選用（有的就沿用）
    def quick(self, customer, factory="", version="", vnote="", paper=None):
        name = self._text(customer, "客戶名稱", MAX_NAME, True, True)
        factory = self._text(factory, "廠名", MAX_NAME, False, True) or NO_FACTORY
        version = str(version or "").strip()
        if version:
            version = self._text(version, "版號", MAX_NAME, True, True)
            vnote = self._text(vnote, "版號備註", MAX_NOTE)
        paper = _paper(paper)
        with self.lock:
            added = []
            c = self._find_cust(name)
            if c is None:
                c = {"id": self._nid("c"), "name": name, "note": "", "created": _today(), "factories": []}
                self.data["customers"].insert(0, c)
                added.append("客戶 %s" % name)
            f = self._find_fac(c, factory)
            if f is None:
                f = {"id": self._nid("f"), "name": factory, "created": _today(), "versions": []}
                c["factories"].append(f)
                added.append("廠 %s" % factory)
            if version:
                i = self._ver(f, version)
                if i is None:
                    f["versions"].insert(0, {"name": version, "note": vnote, "paper": paper, "created": _now()})
                    added.append("版號 %s" % version)
                else:
                    version = f["versions"][i]["name"]
            self.data["current"] = {"cid": c["id"], "fid": f["id"], "version": version}
            self._save()
            if added:
                self.event("新增%s" % "、".join(added), "設定")
            self.event("切換客戶版號：%s / %s" % (customer_label(c, f), version or "（不選）"), "操作")
            return f["id"]
