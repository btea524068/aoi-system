# -*- coding: utf-8 -*-
"""
資料管理（v4.1 步驟 3）
- 只能管理兩個儲存資料夾：「即時數據記錄」(rec) 與「AOI 影像」(aoi)，路徑一律限制在資料夾裡面
- 記錄中的檔案／資料夾不能改名、移動、刪除（可以看、複製）
- 刪除：Windows 放到資源回收筒；其他系統（測試用）移到資料夾內的「_資源回收筒」
- 匯出到 USB：列出 Windows 的卸除式磁碟
"""
import os
import re
import sys
import shutil
import zipfile
import datetime
import threading

RECYCLE_DIR = "_資源回收筒"
BAD_NAME = re.compile(r'[\\/:*?"<>|\r\n\t]')
IMG_EXT = (".jpg", ".jpeg", ".bmp", ".png")
MAX_LIST = 5000


class FileError(Exception):
    pass


def _norm(p):
    return os.path.normcase(os.path.realpath(p))


def check_name(name):
    name = str(name or "").strip()
    if not name or name in (".", ".."):
        raise FileError("名稱不可空白")
    if BAD_NAME.search(name):
        raise FileError('名稱不能有 \\ / : * ? " < > | 這些字元')
    if len(name) > 120:
        raise FileError("名稱太長（最多 120 字）")
    if name.endswith(".") or name.endswith(" "):
        raise FileError("名稱結尾不能是點或空白")
    if name == RECYCLE_DIR:
        raise FileError("這個名稱保留給資源回收筒")
    return name


def _send_to_recycle_windows(path):
    """用 SHFileOperationW + FOF_ALLOWUNDO 放到資源回收筒；成功回傳 True"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
        FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 4, 0x10, 0x40, 0x400
        op = SHFILEOPSTRUCTW()
        op.wFunc = FO_DELETE
        op.pFrom = os.path.abspath(path) + "\0"
        op.fFlags = FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI
        r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return r == 0 and not op.fAnyOperationsAborted and not os.path.exists(path)
    except Exception:
        return False


def usb_drives():
    """卸除式磁碟清單 [{"path": "E:\\", "label": "E:（卸除式）", "free": bytes}]；非 Windows 回傳空清單"""
    out = []
    t = os.environ.get("DAQ_EXPORT_TEST_DIR")
    if t:
        out.append({"path": t, "label": "測試用匯出資料夾", "free": 0})
    if sys.platform != "win32":
        return out
    try:
        import ctypes
        k = ctypes.windll.kernel32
        mask = k.GetLogicalDrives()
        for i in range(26):
            if mask & (1 << i):
                root = "%s:\\" % chr(65 + i)
                if k.GetDriveTypeW(root) == 2:  # DRIVE_REMOVABLE
                    try:
                        free = shutil.disk_usage(root).free
                    except OSError:
                        continue
                    out.append({"path": root, "label": "%s:（卸除式磁碟）" % chr(65 + i), "free": free})
    except Exception:
        pass
    return out


class FileManager:
    def __init__(self, roots_fn, locked_fn, on_event):
        """roots_fn() -> {"rec": ("即時數據記錄", 路徑), "aoi": ("AOI 影像", 路徑)}
        locked_fn() -> 記錄中的路徑清單（檔案或資料夾）"""
        self.roots_fn = roots_fn
        self.locked_fn = locked_fn
        self.event = on_event
        self.lock = threading.Lock()

    # ---- 路徑
    def roots(self):
        out = []
        for k, (label, path) in self.roots_fn().items():
            out.append({"key": k, "label": label, "path": path})
        return out

    def _root(self, key):
        r = self.roots_fn().get(key)
        if not r:
            raise FileError("沒有這個資料夾")
        os.makedirs(r[1], exist_ok=True)
        return r[1]

    def _abs(self, key, rel, must_exist=True):
        root = self._root(key)
        rel = str(rel or "").replace("\\", "/").strip("/")
        parts = [x for x in rel.split("/") if x not in ("", ".")]
        if any(x == ".." for x in parts):
            raise FileError("路徑錯誤")
        if parts and parts[0] == RECYCLE_DIR:
            raise FileError("不能操作資源回收筒")
        p = os.path.join(root, *parts) if parts else root
        nr, np_ = _norm(root), _norm(p)
        if np_ != nr and not np_.startswith(nr + os.sep):
            raise FileError("只能管理儲存資料夾裡的東西")
        if must_exist and not os.path.exists(p):
            raise FileError("找不到：%s" % (rel or "（資料夾）"))
        return root, p, "/".join(parts)

    def _locked(self):
        return [_norm(x) for x in (self.locked_fn() or []) if x]

    def is_locked(self, p):
        """p 本身記錄中，或 p 是資料夾且裡面有記錄中的東西"""
        n = _norm(p)
        for x in self._locked():
            if x == n or x.startswith(n + os.sep):
                return True
        return False

    def _check_unlocked(self, p, what):
        if self.is_locked(p):
            raise FileError("記錄中的檔案或資料夾不能%s" % what)

    # ---- 讀
    def tree(self, key, depth=4):
        root = self._root(key)

        def walk(p, rel, d):
            out = []
            try:
                names = sorted(os.listdir(p), reverse=True)
            except OSError:
                return out
            for n in names:
                if n == RECYCLE_DIR or n.startswith("."):
                    continue
                fp = os.path.join(p, n)
                if os.path.isdir(fp):
                    r = (rel + "/" + n) if rel else n
                    out.append({"name": n, "rel": r, "locked": self.is_locked(fp),
                                "children": walk(fp, r, d - 1) if d > 1 else []})
            return out
        return walk(root, "", depth)

    def listdir(self, key, rel=""):
        root, p, rel = self._abs(key, rel)
        if not os.path.isdir(p):
            raise FileError("不是資料夾")
        locked = self._locked()
        entries = []
        names = sorted(os.listdir(p))
        for n in names:
            if (not rel and n == RECYCLE_DIR) or n.startswith("."):
                continue
            fp = os.path.join(p, n)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            isdir = os.path.isdir(fp)
            nn = _norm(fp)
            lk = any(x == nn or x.startswith(nn + os.sep) for x in locked)
            ext = os.path.splitext(n)[1].lower()
            entries.append({"name": n, "rel": (rel + "/" + n) if rel else n, "dir": isdir,
                            "size": 0 if isdir else st.st_size,
                            "mtime": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                            "locked": lk, "kind": "dir" if isdir else ("img" if ext in IMG_EXT else
                                                                     ("csv" if ext == ".csv" else "file"))})
            if len(entries) >= MAX_LIST:
                break
        entries.sort(key=lambda e: (not e["dir"], e["name"]))
        return {"key": key, "rel": rel, "entries": entries, "truncated": len(entries) >= MAX_LIST}

    def path_of(self, key, rel):
        """給下載／預覽用：回傳實際檔案路徑（必須是檔案）"""
        _, p, _ = self._abs(key, rel)
        if not os.path.isfile(p):
            raise FileError("不是檔案")
        return p

    def preview_csv(self, key, rel, max_rows=200):
        p = self.path_of(key, rel)
        raw = open(p, "rb").read(2 * 1024 * 1024)
        for enc in ("utf-8-sig", "cp950", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        import csv
        import io
        rows = []
        for i, r in enumerate(csv.reader(io.StringIO(text))):
            if i > max_rows:
                break
            rows.append(r)
        return {"name": os.path.basename(p), "header": rows[0] if rows else [], "rows": rows[1:]}

    # ---- 寫
    def mkdir(self, key, rel, name):
        name = check_name(name)
        _, p, _ = self._abs(key, rel)
        if not os.path.isdir(p):
            raise FileError("不是資料夾")
        dst = os.path.join(p, name)
        if os.path.exists(dst):
            raise FileError("已經有同名的檔案或資料夾")
        os.makedirs(dst)
        self.event("資料管理：新增資料夾 %s" % self._show(key, dst), "操作")

    def rename(self, key, rel, new_name):
        new_name = check_name(new_name)
        root, p, rel = self._abs(key, rel)
        if p == root:
            raise FileError("不能改儲存資料夾本身的名稱")
        self._check_unlocked(p, "改名")
        if os.path.isfile(p) and not os.path.splitext(new_name)[1]:
            new_name += os.path.splitext(p)[1]  # 沒打副檔名就沿用原本的
        dst = os.path.join(os.path.dirname(p), new_name)
        if os.path.exists(dst) and _norm(dst) != _norm(p):
            raise FileError("已經有同名的檔案或資料夾")
        os.rename(p, dst)
        self.event("資料管理：改名 %s → %s" % (rel, new_name), "操作")
        return new_name

    def _unique(self, path):
        if not os.path.exists(path):
            return path
        base, ext = os.path.splitext(path)
        if os.path.isdir(path):
            base, ext = path, ""
        n = 2
        while os.path.exists("%s (%d)%s" % (base, n, ext)):
            n += 1
        return "%s (%d)%s" % (base, n, ext)

    def transfer(self, key, rels, dkey, drel, move=False):
        """複製或移動到另一個資料夾（可以跨 rec / aoi）"""
        if not rels:
            raise FileError("請先選檔案")
        _, dst_dir, _ = self._abs(dkey, drel)
        if not os.path.isdir(dst_dir):
            raise FileError("目的地不是資料夾")
        done = 0
        for rel in rels:
            root, p, r = self._abs(key, rel)
            if p == root:
                raise FileError("不能%s整個儲存資料夾" % ("移動" if move else "複製"))
            if move:
                self._check_unlocked(p, "移動")
            nd, npth = _norm(dst_dir), _norm(p)
            if nd == npth or nd.startswith(npth + os.sep):
                raise FileError("不能放到自己裡面")
            dst = os.path.join(dst_dir, os.path.basename(p))
            if move and _norm(os.path.dirname(p)) == nd:
                continue
            dst = self._unique(dst)
            if move:
                shutil.move(p, dst)
            elif os.path.isdir(p):
                shutil.copytree(p, dst)
            else:
                shutil.copy2(p, dst)
            done += 1
        self.event("資料管理：%s %d 個項目到 %s" % ("移動" if move else "複製", done, self._show(dkey, dst_dir)), "操作")
        return done

    def delete(self, key, rels):
        if not rels:
            raise FileError("請先選檔案")
        targets = []
        for rel in rels:
            root, p, r = self._abs(key, rel)
            if p == root:
                raise FileError("不能刪除整個儲存資料夾")
            self._check_unlocked(p, "刪除")
            targets.append((root, p, r))
        n = 0
        for root, p, r in targets:
            if not _send_to_recycle_windows(p):
                bin_dir = os.path.join(root, RECYCLE_DIR)
                os.makedirs(bin_dir, exist_ok=True)
                stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                shutil.move(p, self._unique(os.path.join(bin_dir, "%s_%s" % (stamp, os.path.basename(p)))))
            n += 1
        self.event("資料管理：刪除 %d 個項目（放到資源回收筒）：%s" % (n, "、".join(t[2] for t in targets[:5]) +
                                                       ("…" if len(targets) > 5 else "")), "操作")
        return n

    def make_zip(self, key, rels, name=None):
        if not rels:
            raise FileError("請先選檔案")
        items = [self._abs(key, r) for r in rels]
        parent = os.path.dirname(items[0][1])
        if not name:
            name = os.path.basename(items[0][1]) if len(items) == 1 else "壓縮_" + datetime.datetime.now().strftime(
                "%Y%m%d_%H%M%S")
        name = check_name(os.path.splitext(name)[0] if name.lower().endswith(".zip") else name) + ".zip"
        dst = self._unique(os.path.join(parent, name))
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
            for root, p, r in items:
                if os.path.isdir(p):
                    for dp, _, fs in os.walk(p):
                        for f in fs:
                            fp = os.path.join(dp, f)
                            z.write(fp, os.path.relpath(fp, os.path.dirname(p)))
                else:
                    z.write(p, os.path.basename(p))
        self.event("資料管理：壓縮成 %s" % os.path.basename(dst), "操作")
        return os.path.basename(dst)

    def export(self, key, rels, dest):
        """複製到 USB（dest 必須是 usb_drives() 列出的磁碟，或測試時指定的資料夾）"""
        allowed = [d["path"] for d in usb_drives()]
        test_dest = os.environ.get("DAQ_EXPORT_TEST_DIR")
        if dest not in allowed and not (test_dest and _norm(dest) == _norm(test_dest)):
            raise FileError("找不到這個 USB 磁碟，請重新插入後再試")
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        dst_dir = os.path.join(dest, "AOI生產優化系統匯出_" + stamp)
        os.makedirs(dst_dir, exist_ok=True)
        n = 0
        for rel in rels:
            _, p, _ = self._abs(key, rel)
            d = self._unique(os.path.join(dst_dir, os.path.basename(p)))
            if os.path.isdir(p):
                shutil.copytree(p, d)
            else:
                shutil.copy2(p, d)
            n += 1
        self.event("資料管理：匯出 %d 個項目到 %s" % (n, dst_dir), "操作")
        return dst_dir

    def _show(self, key, p):
        root = self._root(key)
        r = os.path.relpath(p, root)
        label = self.roots_fn()[key][0]
        return label if r == "." else "%s › %s" % (label, r.replace(os.sep, " › "))

    def clear_all(self, key):
        """清除紀錄用：刪掉資料夾裡的全部內容（不放資源回收筒），記錄中的跳過"""
        root = self._root(key)
        n = 0
        if not os.path.isdir(root):
            return 0
        for name in os.listdir(root):
            p = os.path.join(root, name)
            if self.is_locked(p):
                continue
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
                n += 1
            except OSError:
                pass
        return n
