# -*- coding: utf-8 -*-
"""
AOI：接收 IV4 照片、依紙張分組判定、NG 分析、容量管理
- 資料夾（一批）：PLC「資料夾開始信號」上升沿建立「年月日_時分秒_自訂名稱」，「資料夾結束信號」上升沿結束
- 紙張：PLC 紙張計數 D 值每增加 1 = 新的一張紙；照片依到達時間歸到當時那張紙
- 照片 OK/NG：從 IV4 檔名的 OK / NG 判斷；一張紙任一張照片 NG，整張紙 NG
- 數量只算紙張：本批（開始檢查／新資料夾時清零）、總計（按歸零才清，存在 aoi_state.json）
- 只存 NG：一張紙結束後如果是 OK，就刪掉那張紙的照片
- 容量：超過上限自動刪除最舊的資料夾（目前資料夾除外），或停止儲存
- v4.1：IV4 自動傳送判定結果（OE,1）→ 每張紙的 OK/NG 不靠照片也算得到（FTP 只傳 NG 照片時用）
- v4.1：位置辨識（檔名裡的 Master 編號 → 位置名稱）、順序檢查（張數、拍攝順序）
"""
import os
import re
import csv
import json
import time
import shutil
import threading
import datetime
import collections

import reclog

PHOTO_EXT = (".jpg", ".jpeg", ".bmp", ".png", ".iv4p")
VIEW_EXT = (".jpg", ".jpeg", ".bmp", ".png")
CTYPE = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".bmp": "image/bmp", ".png": "image/png"}
DEFAULT_PHOTO_KB = 170.0  # 1520×960 JPEG 附加判定資訊約 170 KB（手冊 9-10 頁）
OTHER_DIR = "_IV4其他檔案"
NG_CSV = "NG分析.csv"
REJUDGE_CSV = "人工複判.csv"
WAIT_PHOTO_S = 10.0  # 判定和照片互等幾秒；過了就不等
ORDERS = {"前角": "first", "糊面": "middle", "後角": "last"}


def parse_judge(filename):
    """從 IV4 檔名找 OK / NG：例 IV4_00012_000_NG_20261211_221530.jpeg"""
    base = os.path.basename(filename)
    stem = base.rsplit(".", 1)[0]
    tokens = re.split(r"[_\-, .]+", stem.upper())
    if "NG" in tokens:
        return "NG"
    if "OK" in tokens:
        return "OK"
    up = stem.upper()
    if up.endswith("NG"):
        return "NG"
    if up.endswith("OK"):
        return "OK"
    return None


def tools_cfg(get_root):
    """v4.3 位置 → 看哪幾個工具：回傳 (啟用, [(位置名, first/middle/last, {工具})])"""
    t = (get_root() or {}).get("tools") or {}
    rows = [(str(r.get("name", "")), r.get("order", "middle"), set("%02d" % int(x) for x in (r.get("tools") or [])))
            for r in t.get("rows") or [] if str(r.get("name", "")).strip()]
    return bool(t.get("enabled")), rows


def shot_position(k, n):
    """同一張紙第 k 張（0 起算）、共 n 張 → first／middle／last"""
    if k == 0:
        return "first"
    if k == n - 1:
        return "last"
    return "middle"


def safe_name(s, default="photo"):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", str(s)).strip().strip(".")
    return s or default


NAME_MAX = 70  # 客戶_廠_版號_名稱 合起來最多幾個字。Windows 整個路徑只能 260 字，還要留給資料夾、日期時間、照片檔名


def join_name(parts):
    """組檔名開頭：不能用的字換成 _；太長時從最長的那一段縮短（畫面 app.js 的 joinName 要一樣）"""
    parts = [x for x in (safe_name(p, "") for p in parts if p) if x]
    while sum(map(len, parts)) + len(parts) - 1 > NAME_MAX:
        i = max(range(len(parts)), key=lambda k: len(parts[k]))
        parts[i] = parts[i][:-1].rstrip(" .")
    return "_".join(parts)


def batch_key(name, path=""):
    """資料夾新舊：看檔名後面的 日期_時間（客戶名稱在前面，不能直接照名稱排）；被改過名的看修改時間"""
    m = re.search(r"(\d{8}_\d{6})(?:_(\d+))?$", str(name))
    if m:
        return m.group(1), int(m.group(2) or 1), str(name)
    try:
        t = datetime.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y%m%d_%H%M%S")
    except (OSError, ValueError):
        t = "00000000_000000"
    return t, 1, str(name)


def folder_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


class Sheet:
    __slots__ = ("sid", "seq", "no", "start", "photos", "ng", "counted", "final", "ng_values", "tag_values", "ng_time", "batch",
                 "results", "seq_err", "ng_pos", "manual", "iv4_ng", "plc_ng")

    def __init__(self, sid, seq, no, start, batch):
        self.sid, self.seq, self.no, self.start, self.batch = sid, seq, no, start, batch
        self.photos = []  # dict(name, judge, path, size, time, deleted)
        self.ng = False
        self.counted = None  # None / "OK" / "NG"
        self.final = False
        self.ng_values = None
        self.tag_values = None    # 判定當下的點位數值 [(名稱, 軟元件, 顯示值)]
        self.ng_time = None
        self.results = []  # IV4 自動傳送的判定結果 dict(judge, values, master, t)
        self.seq_err = None
        self.ng_pos = []
        self.manual = None   # 人工複判：None＝沒改判，"OK"／"NG"
        self.iv4_ng = False  # IV4 的原判定
        self.plc_ng = ""     # PLC 判出來的 NG（糊面長度不對＝開槽問題）


class AoiManager:
    def __init__(self, get_cfg, base_dir, on_event, get_values, get_order=None, get_root=None):
        self.get_root = get_root or (lambda: {})
        """get_cfg() → 目前的 aoi 設定；get_values() → [(名稱, 軟元件, 顯示值)]（在取得本物件的鎖之前呼叫）"""
        self.get_cfg = get_cfg
        self.base_dir = base_dir
        self.emit = on_event
        self.get_values = get_values
        self.get_order = get_order
        self.pending_final = []   # 結算完的紙（給剔除、警報、SPC、通知用），在鎖外交出去
        self.on_sheet_final = None
        self.on_rejudge = None    # fn(資料夾, 序號, 改判後)：班別、當日的張數跟著改
        self.on_batch_end = None  # fn(batch dict + 數量)：訂單報告、一批結束摘要
        self.pending_ends = []
        self.alarm_seq = False    # 未檢查（亮 ALARM，警報復歸才清）
        self.lock = threading.RLock()
        self.pending_events = []
        self.state_path = os.path.join(base_dir, "aoi_state.json")
        st = self._load_state()
        self.totals = st.get("totals", {"ok": 0, "ng": 0, "since": _now_text()})
        self.prog_names = st.get("prog_names", {})
        self.tool_notes = st.get("tool_notes", {})
        self.avg_kb = float(st.get("avg_kb", DEFAULT_PHOTO_KB) or DEFAULT_PHOTO_KB)
        self.photo_n = int(st.get("photo_n", 0))
        self.state_dirty = False
        self.state_saved = 0
        # 本批
        self.batch = None  # {"name","path","start","end","auto"}
        self.batch_counts = {"ok": 0, "ng": 0, "since": None}
        self.sheets = []  # 本批最近的紙（最多保留 200 張在記憶體）
        self.sid_seq = 0
        self.seq = 0
        # 照片先放著，等 PLC 的紙張紀錄把那張紙對好再歸。OK、NG 分開排隊：IV4 只傳 NG 或全部都傳都對得上
        self.photo_hold = {"OK": collections.deque(), "NG": collections.deque()}   # (vpath, data, peer, 收到時間)
        self.photo_slots = {"OK": collections.deque(), "NG": collections.deque()}  # (sheet, 時間, 第幾張, 共幾張) 有判定、還在等照片
        self.ng_due = []      # (sheet, 時間) NG 紙等照片到齊才寫進 NG分析.csv，照片數才會對
        self.ng_records = []  # 本批 NG 紙張
        self.cache = collections.OrderedDict()  # (sid, idx) → bytes，最近的照片
        self.cache_bytes = 0
        self.no_judge_warned = False
        self.last_photo = None
        # 容量
        self.sizes = {}  # 資料夾名稱 → bytes
        self.other_size = 0
        self.size_ready = False
        self.saving_stopped = False
        self.full_warned = False
        self.running = True
        self.thread = threading.Thread(target=self._loop, name="aoi", daemon=True)
        self.thread.start()

    # ---------------------------------------------------------------- 設定 / 狀態
    def root(self):
        folder = str(self.get_cfg().get("folder", "AOI影像")).strip() or "AOI影像"
        if not os.path.isabs(folder):
            folder = os.path.join(self.base_dir, folder)
        return folder

    def _load_state(self):
        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                d = json.load(f)
                return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_state(self, force=False):
        if not (self.state_dirty or force):
            return
        if not force and time.time() - self.state_saved < 2:
            return
        data = {"totals": self.totals, "prog_names": self.prog_names, "tool_notes": self.tool_notes,
                "avg_kb": round(self.avg_kb, 2), "photo_n": self.photo_n}
        try:
            tmp = self.state_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            reclog.replace(tmp, self.state_path)
            self.state_dirty = False
            self.state_saved = time.time()
        except OSError:
            pass

    def _ev(self, msg):
        self.pending_events.append(msg)

    def _flush_events(self):
        with self.lock:
            evs, self.pending_events = self.pending_events, []
            fin, self.pending_final = self.pending_final, []
            ends, self.pending_ends = self.pending_ends, []
        for m in evs:
            if isinstance(m, tuple):
                self.emit(m[0], m[1])
            else:
                self.emit(m)
        cb = self.on_sheet_final
        if cb:
            for f in fin:
                try:
                    cb(f)
                except Exception as e:  # noqa
                    self.emit("AOI 結算後處理錯誤：%s" % e)
        cb2 = self.on_batch_end
        if cb2:
            for b in ends:
                try:
                    cb2(b)
                except Exception as e:  # noqa
                    self.emit("AOI 批次結束處理錯誤：%s" % e)

    # ---------------------------------------------------------------- 批次（資料夾）
    def start_batch(self, reason, auto=False, now=None):
        with self.lock:
            now = now or datetime.datetime.now()
            if self.batch is not None and self.batch.get("end") is None:
                self._end_batch_locked("開始新資料夾", now)
            cfg = self.get_cfg()
            od = {}
            if self.get_order:
                try:
                    od = self.get_order() or {}
                except Exception:  # noqa
                    od = {}
            if str(od.get("photo_prefix") or "").strip():
                parts = [od.get("photo_prefix")]  # 這個客戶＋廠設定了自訂開頭
            else:
                parts = [od.get("customer"), od.get("factory"), od.get("version"), cfg.get("name", "")]
            name = "_".join(x for x in (join_name(parts), now.strftime("%Y%m%d_%H%M%S")) if x)
            root = self.root()
            path = os.path.join(root, name)
            n = 2
            while os.path.exists(path):
                path = os.path.join(root, "%s_%d" % (name, n))
                n += 1
            try:
                os.makedirs(path, exist_ok=True)
            except OSError as e:
                self._ev("無法建立 AOI 資料夾 %s：%s" % (path, e))
                return None
            self.batch = {"name": os.path.basename(path), "path": path, "start": now.strftime("%Y-%m-%d %H:%M:%S"),
                          "end": None, "auto": auto}
            self.sizes.setdefault(self.batch["name"], 0)
            self._clear_batch_locked(now)
            self._ev("%s → 建立 AOI 資料夾 %s" % (reason, self.batch["name"]))
        self._flush_events()
        return self.batch["name"]

    def _clear_batch_locked(self, now):
        self._flush_ng(force=True)
        self.batch_counts = {"ok": 0, "ng": 0, "since": now.strftime("%Y-%m-%d %H:%M:%S")}
        self.sheets = []
        self.seq = 0
        self.ng_records = []
        self.last_photo = None

    def clear_display(self, reason="開始檢查"):
        """開始檢查：清掉畫面上的照片與本批數量（資料夾不變）"""
        with self.lock:
            self.batch_counts = {"ok": 0, "ng": 0, "since": _now_text()}
            self.sheets = []
            self.last_photo = None
            self._ev("%s：清除畫面照片與本批數量" % reason)
        self._flush_events()

    def end_batch(self, reason, now=None):
        with self.lock:
            if self.batch is None or self.batch.get("end") is not None:
                self._ev("%s，但目前沒有進行中的 AOI 資料夾" % reason)
            else:
                self._end_batch_locked(reason, now or datetime.datetime.now())
        self._flush_events()

    def _end_batch_locked(self, reason, now):
        self.batch["end"] = now.strftime("%Y-%m-%d %H:%M:%S")
        self.batch["end_t"] = time.time()  # 結束後幾秒內到達的照片仍歸到這個資料夾
        c = self.batch_counts
        self._ev("%s → 結束 AOI 資料夾 %s（OK %d 張、NG %d 張）" % (reason, self.batch["name"], c["ok"], c["ng"]))
        self.pending_ends.append(dict(self.batch, ok=c["ok"], ng=c["ng"], unchecked=c.get("seq", 0), miss=c.get("miss", 0),
                                      seq_err=sum(1 for s in self.sheets if s.seq_err)))

    # ---------------------------------------------------------------- 紙張
    def _new_sheet_locked(self, no, now):
        self.sid_seq += 1
        self.seq += 1
        s = Sheet(self.sid_seq, self.seq, no, now, self.batch["name"] if self.batch else None)
        self.sheets.append(s)
        if len(self.sheets) > 200:
            self.sheets.pop(0)
        return s

    def add_miss(self, n):
        """漏觸發（PLC 記的）：只計數，不影響 OK／NG"""
        with self.lock:
            self.batch_counts["miss"] = self.batch_counts.get("miss", 0) + n
            self.totals["miss"] = self.totals.get("miss", 0) + n
            self.state_dirty = True

    def _refresh_sheet(self, s):
        """依照片重新判定這張紙，並調整數量（只算紙張）與 NG 分析清單"""
        ngp = [p for p in s.photos if p["judge"] == "NG"]
        ngr = [r for r in s.results if r["judge"] == "NG"]
        ton, trows = tools_cfg(self.get_root)
        if ton and s.results:
            # 只看這個位置勾選的工具；IV4 沒送各工具判定時，照整張的 OK／NG
            ngr, pos = [], []
            n = len(s.results)
            for k, r in enumerate(s.results):
                if r.get("missing"):
                    continue
                where = shot_position(k, n)
                for name, order, tools in trows:
                    if order != where:
                        continue
                    bad = any(r["tools"].get(t) == "NG" for t in tools) if r.get("tools") else r["judge"] == "NG"
                    if bad:
                        ngr.append(r)
                        if name not in pos:
                            pos.append(name)
            ngp = []
            s.ng_pos = pos
        if s.plc_ng and "糊面長度" not in s.ng_pos:
            s.ng_pos = list(s.ng_pos) + ["糊面長度"]
        s.iv4_ng = bool(ngp or ngr or s.plc_ng)
        s.ng = (s.manual == "NG") if s.manual else s.iv4_ng
        if s.ng:
            first = ngp[0] if ngp else (ngr[0] if ngr else None)
            s.ng_time = first["t"] if first else (s.ng_time or s.start)
            # 只能用點位數值；判定結果（r["values"]）是 IV4 的一致度，不是點位
            s.ng_values = next((p["values"] for p in s.photos if p["judge"] == "NG" and p.get("values")), None) or s.tag_values or s.ng_values
            if s not in self.ng_records:
                self.ng_records.append(s)
                self.ng_records.sort(key=lambda x: x.seq)
        elif s in self.ng_records:
            self.ng_records.remove(s)
        if s.manual:
            want = s.manual
        elif s.ng:
            want = "NG"
        else:
            want = "SEQ" if s.seq_err else "OK"  # 未檢查不算 OK
        if s.counted != want:
            for c in (self.batch_counts, self.totals):
                if s.counted:
                    c[s.counted.lower()] = max(0, c.get(s.counted.lower(), 0) - 1)
                if want:
                    c[want.lower()] = c.get(want.lower(), 0) + 1
            s.counted = want
            self.state_dirty = True

    # ---------------------------------------------------------------- 收照片（FTP 執行緒）
    def on_file(self, vpath, data, append=False, peer="", slot=None):
        name = os.path.basename(vpath)
        ext = os.path.splitext(name)[1].lower()
        if ext not in PHOTO_EXT:
            self._store_other(vpath, data, append)
            return
        judge = parse_judge(name)
        if slot is None:
            kind = judge or "NG"       # 檔名沒有 OK／NG：IV4 平常只傳 NG，先照 NG 排
            with self.lock:
                if not self.photo_slots[kind]:
                    self.photo_hold[kind].append((vpath, data, peer, time.monotonic()))
                    return
                slot = self.photo_slots[kind].popleft()
        sheet, _t, k, n = slot
        values = None
        try:
            values = self.get_values()  # 先取數據（不能在持有 AOI 鎖時取，避免互相等待）
        except Exception:  # noqa
            values = []
        now = datetime.datetime.now()
        with self.lock:
            if sheet.batch is None:
                raise OSError("沒有可用的 AOI 資料夾")
            own = sheet.batch == self.batch["name"]       # 換批後才到的照片：存回原來那一批，不動新的一批
            if judge is None and not self.no_judge_warned:
                self.no_judge_warned = True
                self._ev("照片檔名沒有 OK/NG（%s），先當作 NG。請在 IV4 的 FTP 傳送設定開啟「附加綜合判定條件」" % name)
            if judge is None:
                name = "NG_" + name        # 存檔時寫清楚，之後看照片牆、報告才一致
            idx = len(sheet.photos) + 1
            shot = "%02d-%02d" % (k + 1, n) if n else "%02d" % idx      # 第幾張-共幾張：照片牆才分得出前角、糊面、後角
            store = os.path.join(self.root(), sheet.batch, "%05d_S%s_%s_%s" % (sheet.seq, "-" if sheet.no is None else sheet.no, shot, safe_name(name)))
            saved = False
            if self.get_cfg().get("save_mode", "all") == "ng" and not sheet.ng:
                pass                   # 只存 NG 的紙：畫面看得到，不寫進硬碟
            elif self.saving_stopped:
                if not self.full_warned:
                    self.full_warned = True
                    self._ev("AOI 照片容量已滿，已停止儲存（設定為超過上限時停止儲存）")
            else:
                with open(store, "wb") as f:
                    f.write(data)
                saved = True
                self.sizes[sheet.batch] = self.sizes.get(sheet.batch, 0) + len(data)
            ph = {"name": name, "file": os.path.basename(store), "judge": judge or "NG",
                  "path": store if saved else None, "size": len(data), "time": now.strftime("%H:%M:%S"),
                  "deleted": not saved, "idx": idx, "t": now, "values": values if judge != "OK" else None}
            sheet.photos.append(ph)
            self._cache_put((sheet.sid, idx), data)
            self.photo_n += 1
            n = min(self.photo_n, 200)
            self.avg_kb += (len(data) / 1024.0 - self.avg_kb) / n
            self.state_dirty = True
            if own:
                self.last_photo = (sheet.sid, idx)
                self._refresh_sheet(sheet)  # 判定與數量（只算紙張）
        self._flush_events()

    def _tag_values(self):
        """目前的點位數值（不能在持有 AOI 鎖時取，避免互相等待）"""
        try:
            return self.get_values()
        except Exception:  # noqa
            return []

    def on_mapped(self, item, now=None):
        """對位模式：PLC 一張紙的紀錄＋這張紙每一張照片的 IV4 判定（sheetmap.ShotMapper 給的）"""
        from sheetmap import flag_text
        now = now or datetime.datetime.now()
        if self.batch is None or self.batch.get("end") is not None:
            self.start_batch("PLC 有紙在跑但尚未開始檢查，自動", auto=True, now=now)
        attach = []
        tagv = self._tag_values()
        with self.lock:
            s = self._new_sheet_locked(item.get("no"), now)
            s.tag_values = tagv
            res = []
            for r in item.get("results") or []:
                if r is None:
                    res.append({"judge": "--", "tools": {}, "values": [], "t": now, "missing": True})
                else:
                    res.append({"judge": r.get("judge", "--"), "tools": dict(r.get("tools") or {}), "no": r.get("no"),
                                "values": r.get("values") or [], "t": now, "ptime": r.get("ptime")})
            s.results = res
            flags = int(item.get("flags") or 0)
            if flags & 3:
                s.plc_ng = flag_text(flags & 3)
            why = [item.get("why")] if item.get("why") else []
            if not res:
                why.append("這張紙沒有拍照")
            if flags & 4:
                why.append(flag_text(4))
            ton, trows = tools_cfg(self.get_root)
            n = len(res)
            for k, r in enumerate(res):
                if r.get("missing"):
                    continue
                where = shot_position(k, n)
                if ton:
                    for name, order, tools in trows:
                        if order == where and any(r["tools"].get(t, "--") == "--" for t in tools):
                            why.append("%s的工具無法判定" % name)
                elif r["judge"] == "--":
                    why.append("第 %d 張無法判定" % (k + 1))
            if why:
                s.seq_err = "、".join(dict.fromkeys(why))
            self._refresh_sheet(s)
            if s.plc_ng:
                self._ev("NG：第 %d 張紙（計數 %s）%s" % (s.seq, s.no, s.plc_ng))
            # 每個判定等自己那種照片；IV4 只傳 NG 時，OK 的位置過 10 秒自己清掉
            for k, r in enumerate(res):
                if r["judge"] in self.photo_slots:
                    slot = (s, time.monotonic(), k, n)
                    if self.photo_hold[r["judge"]]:
                        attach.append((self.photo_hold[r["judge"]].popleft(), slot))
                    else:
                        self.photo_slots[r["judge"]].append(slot)
            if s.seq_err:
                self._ev(("未檢查：第 %d 張紙（計數 %s）%s" % (s.seq, s.no, s.seq_err), "AOI"))
                if (self.get_root().get("tools") or {}).get("unchecked", "alarm") in ("alarm", "reject"):
                    self.alarm_seq = True
            self._finalize_locked(s)
        for (vpath, data, peer, _t), slot in attach:
            self.on_file(vpath, data, peer=peer, slot=slot)
        self._flush_events()
        return s

    def _expire_photos(self):
        """對位模式：放太久對不到紙的照片 → 歸到最近一張紙；等太久沒來的 NG 照片位置丟掉"""
        old = []
        with self.lock:
            t = time.monotonic()
            for q in self.photo_hold.values():
                while q and t - q[0][3] > WAIT_PHOTO_S:
                    old.append(q.popleft())
            for q in self.photo_slots.values():
                while q and t - q[0][1] > WAIT_PHOTO_S:
                    q.popleft()
            target = self.sheets[-1] if self.sheets else None
            if old:
                self._ev("有 %d 張照片對不到紙（IV4 的 FTP 傳太慢或掉照片），先歸到最近一張" % len(old) if target is not None else
                         "收到 %d 張照片，但沒有紙在跑（手動觸發？），存到 %s\\對不到紙" % (len(old), OTHER_DIR))
        for vpath, data, peer, _t in old:
            if target is not None:
                self.on_file(vpath, data, peer=peer, slot=(target, 0, 0, 0))
            else:
                self._store_other("對不到紙/" + os.path.basename(vpath), data, False)      # 照片不可以不見

    def clear_records(self):
        """恢復出廠頁「清除全部 AOI 紀錄」：照片資料夾、NG 分析、數量（本批與總計）"""
        with self.lock:
            if self.batch is not None and self.batch.get("end") is None:
                raise OSError("檢查中（資料夾還沒結束）不能清除，請先停止檢查")
            self.sheets, self.ng_records, self.ng_due = [], [], []
            for q in list(self.photo_slots.values()) + list(self.photo_hold.values()):
                q.clear()
            self.cache.clear()
            self.cache_bytes = 0
            self.last_photo = None
            self.batch = None
            self.batch_counts = {"ok": 0, "ng": 0, "since": _now_text()}
            self.totals = {"ok": 0, "ng": 0, "since": _now_text()}
            self.alarm_seq = False
            root = self.root()
            n = 0
            if os.path.isdir(root):
                for name in os.listdir(root):
                    fp = os.path.join(root, name)
                    try:
                        if os.path.isdir(fp):
                            shutil.rmtree(fp)
                        else:
                            os.remove(fp)
                        n += 1
                    except OSError:
                        pass
            self.sizes, self.other_size = {}, 0
            self.saving_stopped = self.full_warned = False
            self.state_dirty = True
            self._save_state(force=True)
            self._ev(("清除全部 AOI 紀錄（%d 個資料夾／檔案、NG 分析、數量）" % n, "設定"))
        self._flush_events()
        return n

    def alarm_reset(self):
        with self.lock:
            self.alarm_seq = False

    def _store_other(self, vpath, data, append):
        rel = [safe_name(p) for p in vpath.strip("/").split("/") if p not in ("", ".", "..")]
        dest = os.path.join(self.root(), OTHER_DIR, *rel) if rel else os.path.join(self.root(), OTHER_DIR, "file")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "ab" if append else "wb") as f:
            f.write(data)
        with self.lock:
            self.other_size += len(data)
            if "IV4_Series_FTP_Test" in vpath:
                self._ev("IV4 FTP 連線測試成功（收到 %s）" % os.path.basename(vpath))
        self._flush_events()

    def _cache_put(self, key, data):
        self.cache[key] = data
        self.cache_bytes += len(data)
        while self.cache_bytes > 60 * 1024 * 1024 and len(self.cache) > 1:
            _, d = self.cache.popitem(last=False)
            self.cache_bytes -= len(d)

    # ---------------------------------------------------------------- 結算
    def _finalize_locked(self, s):
        s.final = True
        if s.ng:
            self.ng_due.append((s, time.monotonic()))
        if s.batch:
            self.pending_final.append({"seq": s.seq, "no": s.no, "ng": s.ng, "batch": s.batch,
                                       "seq_err": s.seq_err, "pos": list(s.ng_pos), "pos_text": "、".join(s.ng_pos),
                                       "tagv": s.tag_values or s.ng_values or [],
                                       "unchecked": bool(s.seq_err) and not s.manual and not s.ng,  # 有 NG 就算 NG，跟畫面上的張數一致
                                       "values": [r.get("values") for r in s.results if r.get("values")],
                                       "time": (s.ng_time or s.start).strftime("%H:%M:%S")})

    def _flush_ng(self, force=False):
        """NG 照片到齊（或等超過時間、要換批）→ 寫進 NG分析.csv"""
        wait = [] if force else [x[0] for x in self.photo_slots["NG"]]
        now = time.monotonic()
        due = [x for x in self.ng_due if force or x[0] not in wait or now - x[1] > WAIT_PHOTO_S + 2]
        for x in due:
            self.ng_due.remove(x)
            self._write_ng_row(x[0])

    def _write_ng_row(self, s):
        path = os.path.join(self.root(), s.batch or "", NG_CSV)
        vals = s.ng_values or []
        new = not os.path.exists(path)
        try:
            with open(path, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["時間", "紙張序號", "紙張計數", "照片數", "NG照片數", "照片檔名", "NG位置", "順序檢查"] +
                               ["%s(%s)" % (n, d) for n, d, _ in vals])
                w.writerow([s.ng_time.strftime("%Y-%m-%d %H:%M:%S"), s.seq, "" if s.no is None else s.no,
                            len(s.photos), sum(1 for p in s.photos if p["judge"] == "NG"),
                            " ".join(p["file"] for p in s.photos), "、".join(s.ng_pos), s.seq_err or ""] +
                           [v for _, _, v in vals])
        except OSError as e:
            self._ev("寫入 NG 分析失敗：%s" % e)

    def _loop(self):
        last_cap = 0
        last_scan = 0
        while self.running:
            time.sleep(0.5)
            try:
                with self.lock:
                    self._flush_ng()
                    self._save_state()
                t = time.time()
                if not self.size_ready or t - last_scan > 1800:
                    last_scan = t
                    self._rescan_sizes()
                if t - last_cap > 10:
                    last_cap = t
                    self._check_capacity()
                self._expire_photos()
            except Exception as e:  # noqa
                with self.lock:
                    self._ev("AOI 背景作業錯誤：%s" % e)
            self._flush_events()

    # ---------------------------------------------------------------- 容量
    def _rescan_sizes(self):
        root = self.root()
        sizes, other = {}, 0
        if os.path.isdir(root):
            for n in os.listdir(root):
                p = os.path.join(root, n)
                if os.path.isdir(p):
                    if n == OTHER_DIR:
                        other = folder_size(p)
                    else:
                        sizes[n] = folder_size(p)
                elif os.path.isfile(p):
                    try:
                        other += os.path.getsize(p)
                    except OSError:
                        pass
        with self.lock:
            self.sizes = sizes
            if self.batch and self.batch["name"] not in self.sizes:
                self.sizes[self.batch["name"]] = 0
            self.other_size = other
            self.size_ready = True

    def used_bytes(self):
        with self.lock:
            return sum(self.sizes.values()) + self.other_size

    def _check_capacity(self):
        cfg = self.get_cfg()
        try:
            limit = float(cfg.get("capacity_gb", 500)) * 1024 ** 3
        except (TypeError, ValueError):
            return
        if limit <= 0:
            return
        used = self.used_bytes()
        action = cfg.get("over_action", "delete")
        if used <= limit:
            with self.lock:
                if self.saving_stopped:
                    self.saving_stopped = False
                    self.full_warned = False
                    self._ev("AOI 照片容量已低於上限，恢復儲存")
            return
        if action == "stop":
            with self.lock:
                if not self.saving_stopped:
                    self.saving_stopped = True
                    self._ev("AOI 照片已超過容量上限 %.0f GB，停止儲存新照片（請備份後刪除舊資料夾）" % (limit / 1024 ** 3))
            return
        target = limit * 0.98
        root = self.root()
        with self.lock:
            cur = self.batch["name"] if self.batch else None
            names = sorted((n for n in self.sizes if n != cur), key=lambda n: batch_key(n, os.path.join(root, n)))
        for n in names:
            if used <= target:
                break
            p = os.path.join(root, n)
            try:
                shutil.rmtree(p)
            except OSError as e:
                with self.lock:
                    self._ev("刪除舊資料夾 %s 失敗：%s" % (n, e))
                continue
            with self.lock:
                sz = self.sizes.pop(n, 0)
                used -= sz
                self._ev("AOI 照片超過容量上限，自動刪除最舊的資料夾 %s（%.1f GB）" % (n, sz / 1024 ** 3))
        if used > limit:
            with self.lock:
                if not self.full_warned:
                    self.full_warned = True
                    self._ev("AOI 照片仍超過容量上限（只剩目前資料夾），請調高上限或備份")

    def capacity(self):
        cfg = self.get_cfg()
        try:
            limit = float(cfg.get("capacity_gb", 500)) * 1024 ** 3
        except (TypeError, ValueError):
            limit = 0
        used = self.used_bytes()
        per = max(1.0, self.avg_kb * 1024)
        root = self.root()
        disk = None
        p = root
        while p and not os.path.exists(p):
            np_ = os.path.dirname(p)
            if np_ == p:
                break
            p = np_
        try:
            du = shutil.disk_usage(p)
            disk = {"total": du.total, "free": du.free, "used": du.used, "path": os.path.splitdrive(os.path.abspath(p))[0] or p}
        except OSError:
            pass
        # v4.3：實際可用＝設定上限和（已用＋硬碟剩餘）取較小的
        real = min(limit, used + disk["free"]) if disk else limit
        remain = max(0.0, real - used)
        return {"limit": limit, "real": real, "used": used, "remain": remain, "avg_kb": round(self.avg_kb, 1),
                "can_total": int(real / per) if real else 0, "can_remain": int(remain / per),
                "disk": disk, "ready": self.size_ready, "stopped": self.saving_stopped}

    # ---------------------------------------------------------------- 給畫面
    def rejudge(self, sid, judge, who=""):
        """人工複判：judge＝"OK"／"NG"，None＝還原成 IV4 判定。只能改本批還在記憶體裡的紙"""
        if judge not in ("OK", "NG", None):
            raise ValueError("判定只能是 OK 或 NG")
        with self.lock:
            s = next((x for x in self.sheets if x.sid == sid), None)
            if s is None or not self.batch or s.batch != self.batch["name"]:
                raise ValueError("只能改判本批的紙（這張紙已不在本批）")
            if not (s.photos or s.results):
                raise ValueError("這張紙還沒有判定")
            before = "NG" if s.ng else "OK"
            iv4j = "NG" if s.iv4_ng else "OK"
            if judge == iv4j and not s.seq_err:
                judge = None  # 改回跟 IV4 一樣就等於還原（未檢查的紙判 OK 要記成改判）
            if s.manual == judge:
                return self._sheet_view(s)
            old_manual = s.manual
            s.manual = judge
            self._refresh_sheet(s)
            after = "NG" if s.ng else "OK"
            self.batch_counts["rejudged"] = sum(1 for x in self.sheets if x.batch == s.batch and x.manual)
            if after == "NG" and s.final and old_manual is None and not s.iv4_ng:
                self._write_ng_row(s)
            path = os.path.join(self.batch["path"], REJUDGE_CSV)
            new = not os.path.exists(path)
            try:
                with open(path, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
                    w = csv.writer(f)
                    if new:
                        w.writerow(["改判時間", "紙張序號", "紙張計數", "IV4 判定", "改判前", "改判後", "帳號"])
                    w.writerow([_now_text(), s.seq, "" if s.no is None else s.no, iv4j, before,
                                ("還原 IV4（%s）" % iv4j) if judge is None else after, who])
            except OSError as e:
                self._ev("寫入人工複判紀錄失敗：%s" % e)
            self._ev(("人工複判：第 %d 張紙（計數 %s）%s → %s%s" % (
                s.seq, "-" if s.no is None else s.no, before, ("還原 IV4 判定 " + iv4j) if judge is None else after,
                "（%s）" % who if who else ""), "AOI"))
            self.state_dirty = True
            view = self._sheet_view(s)
            final = s.final
            now_judge = "NG" if s.ng else ("OK" if s.manual or not s.seq_err else "未檢查")
        self._flush_events()
        if final and self.on_rejudge:
            self.on_rejudge(view["folder"], view["seq"], now_judge)
        return view

    def reset_totals(self):
        with self.lock:
            self.totals = {"ok": 0, "ng": 0, "since": _now_text()}
            self.state_dirty = True
            self._save_state(force=True)
            self._ev("AOI 總計數量已歸零")
        self._flush_events()

    def _sheet_view(self, s):
        return {"sid": s.sid, "seq": s.seq, "no": s.no, "judge": "NG" if s.ng else "OK", "final": s.final,
                "seq_err": s.seq_err, "pos": "、".join(s.ng_pos),
                "iv4": "NG" if s.iv4_ng else "OK", "manual": s.manual, "folder": s.batch,
                "photos": [{"url": "/api/aoi/photo?sid=%d&i=%d" % (s.sid, p["idx"]), "name": p["name"],
                            "judge": p["judge"], "time": p["time"], "deleted": p["deleted"],
                            "view": os.path.splitext(p["name"])[1].lower() in VIEW_EXT} for p in s.photos]}

    def snapshot(self):
        with self.lock:
            cur = None
            if self.last_photo:
                for s in reversed(self.sheets):
                    if s.sid == self.last_photo[0]:
                        cur = self._sheet_view(s)
                        break
            c, t = self.batch_counts, self.totals
            return {"batch": dict(self.batch) if self.batch else None,
                    "batch_counts": dict(c), "totals": dict(t),
                    "sheet": cur,
                    "ng_count": len(self.ng_records), "alarm_seq": self.alarm_seq,
                    "seq_err": cur and next((s.seq_err for s in self.sheets if s.sid == cur["sid"]), None)}

    def photo(self, sid, idx):
        with self.lock:
            data = self.cache.get((sid, idx))
            if data is not None:
                for s in self.sheets:
                    if s.sid == sid and 0 < idx <= len(s.photos):
                        return data, CTYPE.get(os.path.splitext(s.photos[idx - 1]["name"])[1].lower(), "application/octet-stream")
                return data, "image/jpeg"
            for s in self.sheets:
                if s.sid == sid and 0 < idx <= len(s.photos):
                    p = s.photos[idx - 1]
                    if p["path"] and not p["deleted"] and os.path.isfile(p["path"]):
                        with open(p["path"], "rb") as f:
                            return f.read(), CTYPE.get(os.path.splitext(p["name"])[1].lower(), "application/octet-stream")
        return None, None

    def list_batches(self):
        root = self.root()
        out = []
        if os.path.isdir(root):
            for n in os.listdir(root):
                if n != OTHER_DIR and os.path.isdir(os.path.join(root, n)):
                    out.append(n)
        out.sort(key=lambda n: batch_key(n, os.path.join(root, n)), reverse=True)
        return out

    def _batch_path(self, name):
        name = os.path.basename(str(name))
        if not name or name in (".", "..", OTHER_DIR):
            return None
        p = os.path.join(self.root(), name)
        return p if os.path.isdir(p) else None

    def ng_list(self, name=None):
        """NG 分析：本批從記憶體（含進行中的數量），其他資料夾讀 NG分析.csv"""
        with self.lock:
            cur = self.batch["name"] if self.batch else None
            if not name or name == cur:
                rows = []
                for s in self.ng_records:
                    rows.append({"time": s.ng_time.strftime("%Y-%m-%d %H:%M:%S"), "seq": s.seq, "no": s.no,
                                 "photos": len(s.photos), "ng_photos": sum(1 for p in s.photos if p["judge"] == "NG"),
                                 "values": [v for _, _, v in (s.ng_values or [])], "folder": cur, "sid": s.sid,
                                 "pos": "、".join(s.ng_pos), "seq_err": s.seq_err or ""})
                head = ["%s(%s)" % (n, d) for n, d, _ in (self.ng_records[0].ng_values or [])] if self.ng_records else None
                return {"folder": cur, "rows": rows, "head": head, "live": True}
        p = self._batch_path(name)
        if not p:
            return {"folder": name, "rows": [], "head": None, "live": False}
        path = os.path.join(p, NG_CSV)
        rows, head = [], None
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                data = list(csv.reader(f))
            if data:
                v41 = len(data[0]) > 7 and data[0][6] == "NG位置"
                k = 8 if v41 else 6
                head = data[0][k:]
                for r in data[1:]:
                    if len(r) < 6:
                        continue
                    rows.append({"time": r[0], "seq": _i(r[1]), "no": _i(r[2]), "photos": _i(r[3]),
                                 "ng_photos": _i(r[4]), "values": r[k:], "folder": os.path.basename(p), "sid": None,
                                 "pos": r[6] if v41 and len(r) > 6 else "", "seq_err": r[7] if v41 and len(r) > 7 else ""})
        # 人工改判成 OK 的不算 NG（NG分析.csv 留著原本的判定，改判另外記在人工複判.csv）
        rj = self.rejudged(p)
        rows = [r for r in rows if rj.get(r["seq"]) in (None, "NG")]
        return {"folder": os.path.basename(p), "rows": rows, "head": head, "live": False}

    def rejudged(self, path):
        """這個資料夾的人工複判：{紙張序號: 最後的判定}（還原成 IV4 判定的也算）"""
        out = {}
        try:
            with open(os.path.join(path, REJUDGE_CSV), "r", encoding="utf-8-sig", newline="") as f:
                for r in list(csv.reader(f))[1:]:
                    if len(r) >= 6 and _i(r[1]) is not None:
                        out[_i(r[1])] = "NG" if "NG" in r[5] else "OK"
        except OSError:
            pass
        return out

    def batch_summary(self, name):
        """從每張紙紀錄.csv 算一批的張數（報告用；資料夾結束後、重開程式後也算得出來）。沒有紀錄回傳 None"""
        p = self._batch_path(name)
        if not p:
            return None
        rj, n, times = self.rejudged(p), {"OK": 0, "NG": 0, "未檢查": 0, "漏觸發": 0}, []
        for fn in sorted(os.listdir(p)):
            if not (fn.startswith("每張紙紀錄") and fn.endswith(".csv")):
                continue
            try:
                with open(os.path.join(p, fn), "r", encoding="utf-8-sig", newline="") as f:
                    for r in list(csv.reader(f))[1:]:
                        if len(r) < 4:
                            continue
                        j = r[3]
                        if j in ("OK", "NG", "未檢查"):
                            j = rj.get(_i(r[1]), j)
                        n[j] = n.get(j, 0) + 1
                        times.append(r[0])
            except OSError:
                pass
        if not times:
            return None
        return {"ok": n["OK"], "ng": n["NG"], "unchecked": n["未檢查"], "miss": n["漏觸發"], "start": min(times), "end": max(times)}

    def sheet_files(self, name, seq):
        """看照片：某資料夾某序號的紙（從硬碟）"""
        with self.lock:
            if self.batch and name == self.batch["name"]:
                for s in reversed(self.sheets):
                    if s.seq == seq:
                        return self._sheet_view(s)
        p = self._batch_path(name)
        if not p:
            return None
        pre = "%05d_" % int(seq)
        files = sorted(f for f in os.listdir(p) if f.startswith(pre))
        if not files:
            return {"sid": None, "seq": seq, "no": None, "judge": "NG", "final": True, "photos": [], "folder": name}
        no = files[0].split("_")[1][1:] if len(files[0].split("_")) > 1 else None
        photos = []
        for f in files:
            orig = f.split("_", 3)[3] if f.count("_") >= 3 else f
            photos.append({"url": "/api/aoi/file?folder=%s&name=%s" % (_q(os.path.basename(p)), _q(f)), "name": orig,
                           "judge": parse_judge(orig) or "OK", "time": "", "deleted": False,
                           "view": os.path.splitext(f)[1].lower() in VIEW_EXT})
        return {"sid": None, "seq": seq, "no": _i(no), "judge": "NG" if any(x["judge"] == "NG" for x in photos) else "OK",
                "final": True, "photos": photos, "folder": name}

    def ng_photo_files(self, name, limit=24):
        """報告用：某資料夾的 NG 照片 [(說明, 路徑)]（依檔名排序）"""
        p = self._batch_path(name)
        if not p:
            return []
        out, rj = [], self.rejudged(p)
        for f in sorted(os.listdir(p)):
            if os.path.splitext(f)[1].lower() not in VIEW_EXT:
                continue
            if rj.get(_i(f.split("_")[0])) == "OK":
                continue          # 人工改判成 OK 的紙，照片不放進給客戶的報告
            orig = f.split("_", 3)[3] if f.count("_") >= 3 else f
            if parse_judge(orig) != "NG":
                continue
            out.append(("第 %s 張 %s" % (f.split("_")[0].lstrip("0") or "0", orig), os.path.join(p, f)))
            if len(out) >= limit:
                break
        return out

    def wall(self, name=None, limit=24, scope="batch", pos="", page=1):
        """瑕疵照片牆：本批（或當日所有資料夾）的 NG 照片，新的在前；pos＝只看某個位置；分頁"""
        if not name:
            with self.lock:
                name = self.batch["name"] if self.batch else None
        if not name:
            bl = self.list_batches()
            name = bl[0] if bl else None
        folders = []
        if scope == "day":
            today = datetime.date.today()
            for n in self.list_batches():
                p = self._batch_path(n)
                try:
                    if p and datetime.date.fromtimestamp(os.path.getmtime(p)) == today:
                        folders.append(p)
                except OSError:
                    pass
        else:
            p = self._batch_path(name) if name else None
            if p:
                folders.append(p)
        if not folders:
            return {"folder": name or "", "photos": [], "total": 0, "page": 1, "pages": 1}
        by_order = dict({v: k for k, v in ORDERS.items()}, **{o: nm for nm, o, _ in tools_cfg(self.get_root)[1]})
        out = []
        for p in folders:
            files = sorted(f for f in os.listdir(p) if os.path.splitext(f)[1].lower() in VIEW_EXT and f.count("_") >= 3)
            groups = {}
            for f in files:
                groups.setdefault(f.split("_")[0], []).append(f)
            for f in reversed(files):
                orig = f.split("_", 3)[3]
                if parse_judge(orig) != "NG":
                    continue
                seq = f.split("_")[0].lstrip("0") or "0"
                m = re.match(r"^(\d+)-(\d+)$", f.split("_")[2])
                if m:
                    order = shot_position(int(m.group(1)) - 1, int(m.group(2)))
                else:                      # v4.4.8 以前的檔名沒有「共幾張」，只能照存下來的順序猜
                    g = groups[f.split("_")[0]]
                    order = shot_position(g.index(f), len(g))
                where = by_order.get(order, "")
                if pos and order != ORDERS.get(pos):
                    continue
                try:
                    t = datetime.datetime.fromtimestamp(os.path.getmtime(os.path.join(p, f))).strftime("%H:%M:%S")
                except OSError:
                    t = ""
                out.append({"url": "/api/aoi/file?folder=%s&name=%s" % (_q(os.path.basename(p)), _q(f)),
                            "seq": seq, "name": orig, "pos": where, "time": t, "folder": os.path.basename(p)})
        total = len(out)
        limit = max(1, int(limit or 24))
        pages = max(1, (total + limit - 1) // limit)
        page = max(1, min(int(page or 1), pages))
        return {"folder": os.path.basename(folders[0]) if scope != "day" else "當日 %d 個資料夾" % len(folders),
                "photos": out[(page - 1) * limit: page * limit], "total": total, "page": page, "pages": pages}

    def read_file(self, folder, name):
        p = self._batch_path(folder)
        if not p:
            return None, None
        fp = os.path.join(p, os.path.basename(str(name)))
        if not os.path.isfile(fp):
            return None, None
        with open(fp, "rb") as f:
            return f.read(), CTYPE.get(os.path.splitext(fp)[1].lower(), "application/octet-stream")

    def ng_csv_bytes(self, name=None):
        d = self.ng_list(name)
        import io
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["時間", "紙張序號", "紙張計數", "照片數", "NG照片數", "NG位置", "順序檢查"] + (d["head"] or []))
        for r in d["rows"]:
            w.writerow([r["time"], r["seq"], "" if r["no"] is None else r["no"], r["photos"], r["ng_photos"],
                        r.get("pos", ""), r.get("seq_err", "")] + r["values"])
        return ("﻿" + buf.getvalue()).encode("utf-8"), d["folder"] or "AOI"

    def set_prog_name(self, no, name):
        with self.lock:
            if no is None:
                return
            if self.prog_names.get(str(no)) != name:
                self.prog_names[str(no)] = name
                self.state_dirty = True

    def set_tool_note(self, prog, tool, note):
        with self.lock:
            self.tool_notes.setdefault(str(prog), {})[str(tool)] = str(note)[:30]
            self.state_dirty = True

    def shutdown(self):
        self.running = False
        with self.lock:
            self._flush_ng(force=True)
            self._save_state(force=True)


def _i(s):
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


def _q(s):
    import urllib.parse
    return urllib.parse.quote(str(s), safe="")


def _now_text():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
