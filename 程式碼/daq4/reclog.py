# -*- coding: utf-8 -*-
"""每張紙紀錄、每捆紀錄（v4.4.4）：放在那一批的資料夾，點位表裡的數值一起存。

先排隊、每秒寫一次檔：判定時不會被硬碟卡住；檔案剛好被 Excel 開著寫不進去，會留著等關掉再寫。
中途改了點位（欄位不一樣）→ 換新檔 _2、_3，舊檔的欄位不會對錯。
"""
import csv
import io
import os
import shutil
import threading
import time

KEEP = 50000      # 一直寫不進去時最多留幾列


def replace(tmp, path):
    """新檔換掉舊檔。Windows 上舊檔剛好被別的程式讀著（防毒、備份、Excel）會被拒絕，等一下再試，最多約 1 秒"""
    for _ in range(20):
        try:
            return os.replace(tmp, path)
        except PermissionError:
            time.sleep(0.05)
    os.replace(tmp, path)


def keep_broken(path):
    """檔案讀不出來：先把原檔另存一份，之後存檔才不會把原本的資料蓋掉。回傳給事件紀錄用的說明"""
    b, x = os.path.splitext(path)
    to = "%s_讀不出來_%s%s" % (b, time.strftime("%Y%m%d_%H%M%S"), x)
    try:
        shutil.copy2(path, to)
        return "原檔已另存成「%s」" % os.path.basename(to)
    except OSError as e:
        return "原檔另存失敗：%s" % e


class RowLog:
    def __init__(self, stem, head, on_event):
        self.stem, self.head, self.ev = stem, list(head), on_event
        self.lock = threading.Lock()        # 排隊用
        self.io_lock = threading.Lock()     # 寫檔用
        self.rows = []          # [(資料夾, 欄位, 內容)]
        self.path = {}          # (資料夾, 欄位) → 檔案
        self.warned = 0.0

    def add(self, folder, row, tags=()):
        head = tuple(self.head + ["%s(%s)" % (n, d) for n, d, _ in tags])
        with self.lock:
            self.rows.append((folder, head, list(row) + [v for _, _, v in tags]))
            if len(self.rows) > KEEP:
                del self.rows[:len(self.rows) - KEEP]

    def _file(self, folder, head):
        """這組欄位要寫哪個檔：同欄位接著寫，欄位不同換下一個"""
        p = self.path.get((folder, head))
        if p and os.path.exists(p):
            return p
        n = 1
        while True:
            p = os.path.join(folder, self.stem + ("" if n == 1 else "_%d" % n) + ".csv")
            if not os.path.exists(p) or os.path.getsize(p) == 0:
                break
            with open(p, "r", encoding="utf-8-sig", newline="") as f:
                if tuple(next(csv.reader(f), [])) == head:
                    break
            n += 1
        if len(self.path) > 50:
            self.path.clear()
        self.path[(folder, head)] = p
        return p

    def flush(self):
        with self.io_lock:
            with self.lock:
                rows, self.rows = self.rows, []
            groups = {}
            for r in rows:
                groups.setdefault((r[0], r[1]), []).append(r)
            back = []
            for (folder, head), g in groups.items():
                try:
                    if not os.path.isdir(folder):
                        continue        # 資料夾被刪掉了，不要自己又建回來
                    p = self._file(folder, head)
                    new = not os.path.exists(p) or os.path.getsize(p) == 0
                    buf = io.StringIO()
                    w = csv.writer(buf)
                    if new:
                        w.writerow(head)
                    w.writerows(x[2] for x in g)
                    with open(p, "ab") as f:
                        f.write(buf.getvalue().encode("utf-8-sig" if new else "utf-8"))
                except OSError as e:
                    back += g
                    if time.monotonic() - self.warned > 60 or not self.warned:
                        self.warned = time.monotonic()
                        self.ev("%s 寫不進去（檔案可能被 Excel 開著），先留著，關掉後自動補寫：%s" % (self.stem, e), "警告")
            if back:
                with self.lock:
                    self.rows = back + self.rows
