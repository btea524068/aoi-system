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

PHOTO_EXT = (".jpg", ".jpeg", ".bmp", ".png", ".iv4p")
VIEW_EXT = (".jpg", ".jpeg", ".bmp", ".png")
CTYPE = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".bmp": "image/bmp", ".png": "image/png"}
DEFAULT_PHOTO_KB = 170.0  # 1520×960 JPEG 附加判定資訊約 170 KB（手冊 9-10 頁）
OTHER_DIR = "_IV4其他檔案"
NG_CSV = "NG分析.csv"
REJUDGE_CSV = "人工複判.csv"
GRACE_S = 2.0  # 下一張紙開始後再等多久才結算上一張（等最後的照片傳完）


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


MASTER_RE = re.compile(r"^(?:M|MS|MST|MASTER|BASE)(\d{1,2})$")


def parse_master(filename):
    """從 IV4 詳細檔名找 Master（基準）編號：例 IV4_00012_M01_NG.jpeg → 1；找不到回傳 None
    （IV4 檔名「詳細」可加入 Master 欄位；實際字樣要到現場確認，這裡接受 M01、MS01、MST01、MASTER01）"""
    stem = os.path.basename(filename).rsplit(".", 1)[0]
    for tok in re.split(r"[_\-, .]+", stem.upper()):
        m = MASTER_RE.match(tok)
        if m:
            return int(m.group(1))
    return None


def position_cfg(cfg):
    """位置辨識設定 → (啟用, {master: (順序, 名稱)}, 每張紙張數, 動作)"""
    p = cfg.get("position") or {}
    on = bool(p.get("enabled"))
    table = {}
    for r in p.get("masters") or []:
        try:
            table[int(r.get("master"))] = (int(r.get("order")), str(r.get("name", "")).strip())
        except (TypeError, ValueError):
            pass
    try:
        shots = int(p.get("shots", 0) or 0)
    except (TypeError, ValueError):
        shots = 0
    return on, table, shots, p.get("action", "alarm")


def tools_cfg(get_root):
    """v4.3 位置 → 看哪幾個工具：回傳 (啟用, [(位置名, first/middle/last, {工具})])"""
    t = (get_root() or {}).get("tools") or {}
    rows = [(str(r.get("name", "")), r.get("order", "middle"), set("%02d" % int(x) for x in (r.get("tools") or [])))
            for r in t.get("rows") or [] if str(r.get("name", "")).strip()]
    return bool(t.get("enabled")), rows


def shot_position(k, n, final):
    """同一張紙第 k 張（0 起算）、共 n 張 → first／middle／last"""
    if k == 0:
        return "first"
    if final and k == n - 1:
        return "last"
    return "middle"


def check_sequence(masters, table, shots):
    """順序檢查：masters＝這張紙依到達順序的 Master 編號（None＝讀不到）
    回傳 None＝正常，或錯誤說明文字"""
    if not table:
        return None
    if shots and len(masters) != shots:
        return "張數不對（%d 張，應為 %d 張）" % (len(masters), shots)
    if any(m is None for m in masters):
        return "有照片讀不到基準編號"
    unknown = [m for m in masters if m not in table]
    if unknown:
        return "基準 %02d 不在位置表內" % unknown[0]
    orders = [table[m][0] for m in masters]
    if orders != sorted(orders):
        return "拍攝順序不對（%s）" % "→".join(table[m][1] or ("%02d" % m) for m in masters)
    return None


def safe_name(s, default="photo"):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", str(s)).strip().strip(".")
    return s or default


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
        self.alarm_seq = False    # 順序異常（亮 ALARM，警報復歸才清）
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
        self.sheet_value = None  # 上一次讀到的紙張計數
        # v4.3.1 對位模式（PLC 每張紙一筆紀錄＋IV4 結果編號）：照片先放著，等那張紙對好再歸
        self.mapped = False
        self.photo_hold = collections.deque()   # (vpath, data, peer, 收到時間)
        self.photo_slots = collections.deque()  # (sheet, 時間) 這張紙有 NG 判定、還在等 NG 照片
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
                return json.load(f)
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
            os.replace(tmp, self.state_path)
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
            parts = [safe_name(x, "") for x in parts if str(x or "").strip()]
            parts = [x for x in parts if x]
            name = "_".join(parts + [now.strftime("%Y%m%d_%H%M%S")]) if parts else now.strftime("%Y%m%d_%H%M%S")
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
                self._flush_after()
                return None
            self.batch = {"name": os.path.basename(path), "path": path, "start": now.strftime("%Y-%m-%d %H:%M:%S"),
                          "end": None, "auto": auto}
            self.sizes.setdefault(self.batch["name"], 0)
            self._clear_batch_locked(now)
            self._ev("%s → 建立 AOI 資料夾 %s" % (reason, self.batch["name"]))
        self._flush_events()
        return self.batch["name"]

    def _clear_batch_locked(self, now):
        self._finalize_all_locked()
        self.batch_counts = {"ok": 0, "ng": 0, "since": now.strftime("%Y-%m-%d %H:%M:%S")}
        self.sheets = []
        self.seq = 0
        self.ng_records = []
        self.last_photo = None

    def clear_display(self, reason="開始檢查"):
        """開始檢查：清掉畫面上的照片與本批數量（資料夾不變）"""
        with self.lock:
            self._finalize_all_locked()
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

    def _flush_after(self):
        pass

    # ---------------------------------------------------------------- 紙張
    def on_sheet_count(self, value, now=None, bits=16, since=None):
        """PLC 紙張計數 D 值（每張紙 +1）。since＝上一次讀到舊值的時間：
        數值是在 since 之後才變的，所以 since 之後到達的照片都算新的這張紙"""
        if value is None:
            return
        with self.lock:
            prev = self.sheet_value
            self.sheet_value = value
            if prev is None:
                return
            mod = 1 << bits
            diff = (value - prev) % mod
            if diff == 0:
                return
            if diff > 1000:  # 歸零或跳很多：當作重新起算，不算新的一張紙
                self._ev("紙張計數由 %d 變為 %d（歸零或重設），重新起算" % (prev, value))
            else:
                now = now or datetime.datetime.now()
                start = since if (since is not None and since <= now) else now
                ns = self._new_sheet_locked(value, start)
                self._pull_early_photos(ns)
        self._flush_events()

    def _new_sheet_locked(self, no, now):
        self.sid_seq += 1
        self.seq += 1
        s = Sheet(self.sid_seq, self.seq, no, now, self.batch["name"] if self.batch else None)
        self.sheets.append(s)
        if len(self.sheets) > 200:
            old = self.sheets.pop(0)
            if not old.final:
                self._finalize_locked(old)
        return s

    def _pull_early_photos(self, ns):
        """新紙的開始時間之前已經先歸到上一張紙、但其實在開始後才到的照片，移到新紙"""
        live = [x for x in self.sheets if x.batch == ns.batch and x is not ns]
        if not live:
            return
        prev = live[-1]
        if prev.final:
            return
        moved = [p for p in prev.photos if p["t"] > ns.start]
        if not moved:
            return
        prev.photos = [p for p in prev.photos if p["t"] <= ns.start]
        for i, p in enumerate(prev.photos, 1):
            self._reindex(prev, p, i)
        for p in moved:
            ns.photos.append(p)
            self._reindex(ns, p, len(ns.photos), old_sid=prev.sid)
        self._refresh_sheet(prev)
        self._refresh_sheet(ns)

    def _reindex(self, s, p, idx, old_sid=None):
        old_key = (old_sid if old_sid is not None else s.sid, p["idx"])
        new_name = "%05d_S%s_%02d_%s" % (s.seq, "-" if s.no is None else s.no, idx, safe_name(p["name"]))
        if p["path"] and not p["deleted"] and os.path.basename(p["path"]) != new_name:
            np_ = os.path.join(os.path.dirname(p["path"]), new_name)
            try:
                os.replace(p["path"], np_)
                p["path"] = np_
                p["file"] = new_name
            except OSError:
                pass
        if old_key in self.cache:
            self.cache[(s.sid, idx)] = self.cache.pop(old_key)
        if self.last_photo == old_key:
            self.last_photo = (s.sid, idx)
        p["idx"] = idx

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
                where = shot_position(k, n, s.final or self.mapped)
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
        on, table, _, _ = position_cfg(self.get_cfg())
        if on and not ton:
            pos = []
            for x in ngp + ngr:
                m = x.get("master")
                nm = table.get(m, (0, ""))[1] if m is not None else ""
                if nm and nm not in pos:
                    pos.append(nm)
            s.ng_pos = pos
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
        if not (s.photos or s.results or s.seq_err or s.plc_ng):
            want = None
        elif s.manual:
            want = s.manual
        elif s.ng:
            want = "NG"
        else:
            want = "SEQ" if s.seq_err else "OK"  # 順序異常不算 OK
        if s.counted != want:
            for c in (self.batch_counts, self.totals):
                if s.counted:
                    c[s.counted.lower()] = max(0, c.get(s.counted.lower(), 0) - 1)
                if want:
                    c[want.lower()] = c.get(want.lower(), 0) + 1
            s.counted = want
            self.state_dirty = True

    def _sheet_for(self, t):
        cfg = self.get_cfg()
        delay = max(0, int(cfg.get("delay_ms", 0) or 0)) / 1000.0
        eff = t - datetime.timedelta(seconds=delay)
        cand = None
        for s in self.sheets:
            if s.batch != (self.batch["name"] if self.batch else None):
                continue
            if s.start <= eff:
                cand = s
        if cand is None:
            live = [s for s in self.sheets if s.batch == (self.batch["name"] if self.batch else None)]
            if live:
                cand = live[0]
            else:
                cand = self._new_sheet_locked(self.sheet_value, t)
        if cand.final:  # 已結算的紙又收到照片（傳送延遲過久）：仍歸到那張紙
            pass
        return cand

    # ---------------------------------------------------------------- 收照片（FTP 執行緒）
    def on_file(self, vpath, data, append=False, peer="", force_sheet=None):
        name = os.path.basename(vpath)
        ext = os.path.splitext(name)[1].lower()
        if ext not in PHOTO_EXT:
            self._store_other(vpath, data, append)
            return
        if self.mapped and force_sheet is None:
            with self.lock:
                slot = self.photo_slots.popleft()[0] if self.photo_slots else None
                if slot is None:
                    self.photo_hold.append((vpath, data, peer, time.monotonic()))
                    return
            force_sheet = slot
        values = None
        try:
            values = self.get_values()  # 先取數據（不能在持有 AOI 鎖時取，避免互相等待）
        except Exception:  # noqa
            values = []
        now = datetime.datetime.now()
        with self.lock:
            late_ok = False
            if self.batch is not None and self.batch.get("end") is not None:
                delay = max(0, int(self.get_cfg().get("delay_ms", 0) or 0)) / 1000.0
                late_ok = time.time() - self.batch.get("end_t", 0) <= delay + 10
        if (self.batch is None or self.batch.get("end") is not None) and not late_ok:
            self.start_batch("收到照片但尚未開始檢查，自動", auto=True, now=now)
        with self.lock:
            if self.batch is None:
                raise OSError("沒有可用的 AOI 資料夾")
            cfg = self.get_cfg()
            judge = parse_judge(name)
            if judge is None and not self.no_judge_warned:
                self.no_judge_warned = True
                self._ev("照片檔名沒有 OK/NG（%s），先當作 OK。請在 IV4 的 FTP 傳送設定開啟「附加綜合判定條件」" % name)
            sheet = force_sheet if force_sheet is not None else self._sheet_for(now)
            idx = len(sheet.photos) + 1
            store = os.path.join(self.batch["path"], "%05d_S%s_%02d_%s" % (sheet.seq, "-" if sheet.no is None else sheet.no, idx, safe_name(name)))
            saved = False
            if self.saving_stopped:
                if not self.full_warned:
                    self.full_warned = True
                    self._ev("AOI 照片容量已滿，已停止儲存（設定為超過上限時停止儲存）")
            else:
                with open(store, "wb") as f:
                    f.write(data)
                saved = True
                self.sizes[self.batch["name"]] = self.sizes.get(self.batch["name"], 0) + len(data)
            ph = {"name": name, "file": os.path.basename(store), "judge": judge or "OK", "raw_judge": judge,
                  "master": parse_master(name),
                  "path": store if saved else None, "size": len(data), "time": now.strftime("%H:%M:%S"),
                  "deleted": not saved, "idx": idx, "t": now, "values": values if judge == "NG" else None}
            sheet.photos.append(ph)
            self._cache_put((sheet.sid, idx), data)
            self.photo_n += 1
            n = min(self.photo_n, 200)
            self.avg_kb += (len(data) / 1024.0 - self.avg_kb) / n
            self.state_dirty = True
            self.last_photo = (sheet.sid, idx)
            self._refresh_sheet(sheet)  # 判定與數量（只算紙張）
        self._flush_events()

    def _tag_values(self):
        """目前的點位數值（不能在持有 AOI 鎖時取，避免互相等待）"""
        try:
            return self.get_values()
        except Exception:  # noqa
            return []

    def on_result(self, judge, values=None, master=None, now=None, tools=None):
        """IV4 自動傳送（OE,1）的一筆判定結果：歸到當時那張紙（和照片同樣依時間）"""
        judge = "NG" if str(judge).upper() == "NG" else "OK"
        now = now or datetime.datetime.now()
        tagv = self._tag_values() if judge == "NG" else None
        with self.lock:
            if self.batch is None or self.batch.get("end") is not None:
                return False
            sheet = self._sheet_for(now)
            sheet.tag_values = sheet.tag_values or tagv
            sheet.results.append({"judge": judge, "values": values or [], "master": master, "t": now,
                                  "tools": dict(tools or {})})
            self._refresh_sheet(sheet)
        self._flush_events()
        return True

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
                    res.append({"judge": "--", "tools": {}, "values": [], "master": None, "t": now, "missing": True})
                else:
                    res.append({"judge": r.get("judge", "--"), "tools": dict(r.get("tools") or {}), "no": r.get("no"),
                                "values": r.get("values") or [], "master": None, "t": now, "ptime": r.get("ptime")})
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
                where = shot_position(k, n, True)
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
            # 每個 NG 判定會有一張 NG 照片（IV4 只用 FTP 傳 NG）
            for r in res:
                if r["judge"] == "NG":
                    if self.photo_hold:
                        attach.append((self.photo_hold.popleft(), s))
                    else:
                        self.photo_slots.append((s, time.monotonic()))
            if s.seq_err:
                self._ev(("未檢查：第 %d 張紙（計數 %s）%s" % (s.seq, s.no, s.seq_err), "AOI"))
                if (self.get_root().get("tools") or {}).get("unchecked", "alarm") in ("alarm", "reject"):
                    self.alarm_seq = True
            self._finalize_locked(s, mapped=True)
        for (vpath, data, peer, _t), sh in attach:
            self.on_file(vpath, data, peer=peer, force_sheet=sh)
        self._flush_events()
        return s

    def _expire_photos(self):
        """對位模式：放太久對不到紙的照片 → 歸到最近一張紙；等太久沒來的 NG 照片位置丟掉"""
        if not self.mapped:
            return
        old = []
        with self.lock:
            t = time.monotonic()
            while self.photo_hold and t - self.photo_hold[0][3] > 10:
                old.append(self.photo_hold.popleft())
            while self.photo_slots and t - self.photo_slots[0][1] > 10:
                self.photo_slots.popleft()
            target = self.sheets[-1] if self.sheets else None
            if old:
                self._ev("有 %d 張 NG 照片對不到紙（IV4 的 FTP 傳太慢或掉照片），先歸到最近一張" % len(old) if target is not None else
                         "收到 %d 張 NG 照片，但沒有紙在跑（手動觸發？），存到 %s\\對不到紙" % (len(old), OTHER_DIR))
        for vpath, data, peer, _t in old:
            if target is not None:
                self.on_file(vpath, data, peer=peer, force_sheet=target)
            else:
                self._store_other("對不到紙/" + os.path.basename(vpath), data, False)      # 照片不可以不見

    def clear_records(self):
        """恢復出廠頁「清除全部 AOI 紀錄」：照片資料夾、NG 分析、數量（本批與總計）"""
        with self.lock:
            if self.batch is not None and self.batch.get("end") is None:
                raise OSError("檢查中（資料夾還沒結束）不能清除，請先停止檢查")
            self.sheets, self.ng_records = [], []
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
    def _finalize_locked(self, s, mapped=False):
        if s.final:
            return
        s.final = True
        cfg = self.get_cfg()
        if cfg.get("save_mode", "all") == "ng" and not s.ng:
            for ph in s.photos:
                if ph["path"] and not ph["deleted"]:
                    try:
                        os.remove(ph["path"])
                        ph["deleted"] = True
                        if s.batch in self.sizes:
                            self.sizes[s.batch] = max(0, self.sizes[s.batch] - ph["size"])
                    except OSError:
                        pass
        ton, trows = tools_cfg(self.get_root)
        if ton and not mapped:
            need = len(set(o for _, o, _ in trows))
            got = len(s.results) if s.results else (0 if cfg.get("ftp_ng_only") else len(s.photos))
            if got < need:
                s.seq_err = "只收到 %d 張照片（應為 %s）" % (got, "＋".join(nm for nm, _, _ in trows))
                if (self.get_root().get("tools") or {}).get("unchecked", "alarm") in ("alarm", "reject"):
                    self.alarm_seq = True
                self._ev(("未檢查：第 %d 張紙（計數 %s）%s" % (s.seq, "-" if s.no is None else s.no, s.seq_err), "AOI"))
            self._refresh_sheet(s)
        on, table, shots, action = position_cfg(cfg)
        if on and table and not ton and not mapped:
            src = s.results if (s.results and any(r.get("master") is not None for r in s.results)) else s.photos
            if cfg.get("ftp_ng_only") and src is s.photos:
                src = []  # 只傳 NG 照片時，照片張數不能拿來檢查順序
            if src:
                err = check_sequence([x.get("master") for x in src], table, shots)
                if err:
                    s.seq_err = err
                    if action == "alarm":
                        self.alarm_seq = True
                    self._ev(("順序異常：第 %d 張紙（計數 %s）%s" % (s.seq, "-" if s.no is None else s.no, err), "AOI"))
                    self._refresh_sheet(s)  # 順序異常的紙改算到「順序異常」，不算 OK
        if s.ng:
            self._write_ng_row(s)
        if s.batch:
            self.pending_final.append({"seq": s.seq, "no": s.no, "ng": s.ng, "batch": s.batch,
                                       "seq_err": s.seq_err, "pos": list(s.ng_pos), "pos_text": "、".join(s.ng_pos),
                                       "tagv": s.tag_values or s.ng_values or [],
                                       "unchecked": bool(s.seq_err) and not s.manual and not s.ng,  # 有 NG 就算 NG，跟畫面上的張數一致
                                       "values": [r.get("values") for r in s.results if r.get("values")],
                                       "time": (s.ng_time or s.start).strftime("%H:%M:%S")})

    def _finalize_all_locked(self):
        for s in self.sheets:
            if not s.final and (s.photos or s.results):
                self._finalize_locked(s)

    def _write_ng_row(self, s):
        if not self.batch or s.batch != self.batch["name"]:
            path = os.path.join(self.root(), s.batch or "", NG_CSV)
        else:
            path = os.path.join(self.batch["path"], NG_CSV)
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
                now = datetime.datetime.now()
                with self.lock:
                    # 下一張紙開始超過（延遲補償 + 2 秒）→ 結算上一張
                    delay = max(0, int(self.get_cfg().get("delay_ms", 0) or 0)) / 1000.0
                    ended = self.batch is not None and self.batch.get("end") is not None and \
                        time.time() - self.batch.get("end_t", 0) > delay + GRACE_S
                    for i, s in enumerate(self.sheets):
                        if s.final:
                            continue
                        nxt = self.sheets[i + 1] if i + 1 < len(self.sheets) else None
                        if (nxt is not None and (now - nxt.start).total_seconds() > delay + GRACE_S) or ended:
                            if s.photos or s.results:
                                self._finalize_locked(s)
                            else:
                                s.final = True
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
                judge = None  # 改回跟 IV4 一樣就等於還原（順序異常的紙判 OK 要記成改判）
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
        on, table, _, _ = position_cfg(self.get_cfg())

        def pos(p):
            m = p.get("master")
            return (table.get(m, (0, ""))[1] or ("基準 %02d" % m)) if (on and m is not None) else ""
        order = [table[m][1] or ("基準 %02d" % m) for m in sorted(table, key=lambda k: table[k][0])] if on else []
        return {"sid": s.sid, "seq": s.seq, "no": s.no, "judge": "NG" if s.ng else "OK", "final": s.final,
                "seq_err": s.seq_err, "pos": "、".join(s.ng_pos), "order": order,
                "iv4": "NG" if s.iv4_ng else "OK", "manual": s.manual, "folder": s.batch,
                "masters": [x.get("master") for x in (s.results if any(r.get("master") is not None for r in s.results) else s.photos)],
                "photos": [{"url": "/api/aoi/photo?sid=%d&i=%d" % (s.sid, p["idx"]), "name": p["name"],
                            "judge": p["judge"], "time": p["time"], "deleted": p["deleted"], "pos": pos(p),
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
                    "sheet_value": self.sheet_value, "sheet": cur,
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
        pon, table, _, _ = position_cfg(self.get_cfg())
        ton, trows = tools_cfg(self.get_root)
        by_order = {o: nm for nm, o, _ in trows}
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
                where = ""
                if ton:
                    g = groups.get(f.split("_")[0], [])
                    k = g.index(f) if f in g else 0
                    where = by_order.get(shot_position(k, len(g), True), "")
                elif pon:
                    m = parse_master(orig)
                    where = table.get(m, (0, ""))[1] if m is not None else ""
                if pos and where != pos:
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
            if self.batch and self.batch.get("end") is None:
                self._finalize_all_locked()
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
