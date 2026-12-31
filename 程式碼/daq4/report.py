# -*- coding: utf-8 -*-
"""AOI生產優化系統 訂單報告與 SPC（v4.1 步驟 5）

報告：一批一份 HTML（用瀏覽器開，要 PDF 就在瀏覽器「列印 → 另存 PDF」），
照片直接嵌在檔案裡，整份可以單獨帶走。
SPC：IV4 自動傳送的工具數值，算平均、標準差、Cp、Cpk（要填上下限才算得出 Cp／Cpk）。
"""
import base64
import html
import math
import os
import threading
import time

import reclog

ITEMS = [("qty", "數量與 NG 率"), ("speed", "車速曲線"), ("speed_set", "設定 vs 實際車速"),
         ("photos", "NG 照片"), ("downtime", "停機紀錄"), ("spc", "SPC 圖")]
MAX_PHOTOS = 24
MAX_SAMPLES = 20000


def default_report():
    # v4.3：給客戶看的品質報告；內部用的停機紀錄、SPC 預設不放（阿量可勾）
    return {"folder": "品質報告", "auto": True, "pdf": True, "title": "", "sign": True,
            "items": {k: k not in ("downtime", "spc") for k, _ in ITEMS}}


def find_edge():
    """Windows 內建的 Edge（背景轉 PDF 用）；找不到回傳 None"""
    cands = []
    for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        b = os.environ.get(env)
        if b:
            cands.append(os.path.join(b, "Microsoft", "Edge", "Application", "msedge.exe"))
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


def html_to_pdf(html_path, timeout=90):
    """用 Edge 無畫面模式把報告轉成 PDF（低優先權，不影響生產）。回傳 (成功, PDF 路徑或錯誤說明)"""
    import subprocess
    exe = find_edge()
    if not exe:
        return False, "找不到 Microsoft Edge（Windows 10／11 內建）"
    pdf = os.path.splitext(html_path)[0] + ".pdf"
    url = "file:///" + os.path.abspath(html_path).replace("\\", "/")
    args = [exe, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
            "--no-pdf-header-footer", "--print-to-pdf=" + pdf, url]
    flags = 0
    if os.name == "nt":
        flags = 0x00004000 | 0x08000000  # BELOW_NORMAL_PRIORITY_CLASS | CREATE_NO_WINDOW
    try:
        subprocess.run(args, timeout=timeout, creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    if os.path.isfile(pdf) and os.path.getsize(pdf) > 0:
        return True, pdf
    return False, "Edge 沒有產生 PDF"


def default_spc():
    return {"limits": []}  # [{"name": "", "lo": "", "hi": ""}]，第 i 個對應第 i 個數值


# ---------------------------------------------------------------- SPC
def _num(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def spc_stats(values, lo=None, hi=None):
    xs = [v for v in (_num(x) for x in values) if v is not None]
    n = len(xs)
    out = {"n": n, "mean": None, "std": None, "min": None, "max": None, "cp": None, "cpk": None}
    if not n:
        return out
    mean = sum(xs) / n
    std = math.sqrt(sum((x - mean) ** 2 for x in xs) / (n - 1)) if n > 1 else 0.0
    out.update(mean=mean, std=std, min=min(xs), max=max(xs))
    lo, hi = _num(lo), _num(hi)
    if std > 0:
        if lo is not None and hi is not None and hi > lo:
            out["cp"] = (hi - lo) / (6 * std)
        sides = []
        if hi is not None:
            sides.append((hi - mean) / (3 * std))
        if lo is not None:
            sides.append((mean - lo) / (3 * std))
        if sides:
            out["cpk"] = min(sides)
    return out


class SpcCollector:
    """一批的工具數值：每張紙一列（list of str）"""

    def __init__(self):
        self.lock = threading.Lock()
        self.batch = ""
        self.rows = []

    def on_batch(self, name):
        with self.lock:
            if name != self.batch:
                self.batch = name
                self.rows = []

    def add(self, seq, values):
        if not values:
            return
        with self.lock:
            self.rows.append((seq, list(values)))
            del self.rows[:-MAX_SAMPLES]

    def columns(self):
        with self.lock:
            rows = list(self.rows)
        ncol = max([len(v) for _, v in rows] or [0])
        return [[v[i] if i < len(v) else None for _, v in rows] for i in range(ncol)]

    def table(self, limits):
        out = []
        for i, col in enumerate(self.columns()):
            lim = limits[i] if i < len(limits) else {}
            st = spc_stats(col, lim.get("lo"), lim.get("hi"))
            xs = [_num(x) for x in col]
            st.update(idx=i + 1, name=lim.get("name") or "數值 %d" % (i + 1), lo=lim.get("lo", ""), hi=lim.get("hi", ""),
                      trend=[x for x in xs if x is not None][-200:])
            out.append(st)
        return out


# ---------------------------------------------------------------- 車速取樣
class SpeedLog:
    """一批的車速（每秒一點）：(time, 實際, 設定)"""

    def __init__(self):
        self.lock = threading.Lock()
        self.batch = ""
        self.pts = []
        self.last = 0

    def on_batch(self, name):
        with self.lock:
            if name != self.batch:
                self.batch = name
                self.pts = []

    def add(self, now_ts, speed, setv):
        if speed is None or now_ts - self.last < 1.0:
            return
        self.last = now_ts
        with self.lock:
            self.pts.append((now_ts, float(speed), None if setv is None else float(setv)))
            del self.pts[:-MAX_SAMPLES]

    def points(self):
        with self.lock:
            return list(self.pts)


# ---------------------------------------------------------------- HTML
def _svg_line(series, w=760, h=220, colors=("#1f6feb", "#d1242f"), labels=None):
    pts_all = [p for s in series for p in s if p[1] is not None]
    if len(pts_all) < 2:
        return "<p class='muted'>資料不足，畫不出曲線。</p>"
    x0 = min(p[0] for p in pts_all)
    x1 = max(p[0] for p in pts_all) or x0 + 1
    y0 = min(0, min(p[1] for p in pts_all))
    y1 = max(p[1] for p in pts_all)
    if y1 <= y0:
        y1 = y0 + 1
    pad = 36

    def sx(x):
        return pad + (x - x0) / ((x1 - x0) or 1) * (w - pad - 8)

    def sy(y):
        return h - 22 - (y - y0) / (y1 - y0) * (h - 34)
    parts = ["<svg viewBox='0 0 %d %d' width='100%%' style='max-width:%dpx'>" % (w, h, w)]
    for k in range(5):
        yv = y0 + (y1 - y0) * k / 4
        parts.append("<line x1='%d' x2='%d' y1='%.1f' y2='%.1f' stroke='#ddd'/><text x='2' y='%.1f' font-size='11' fill='#666'>%s</text>"
                     % (pad, w - 8, sy(yv), sy(yv), sy(yv) + 4, ("%.4g" % yv)))
    for i, s in enumerate(series):
        s = [p for p in s if p[1] is not None]
        if len(s) < 2:
            continue
        step = max(1, len(s) // 1500)
        d = " ".join("%.1f,%.1f" % (sx(p[0]), sy(p[1])) for p in s[::step])
        parts.append("<polyline fill='none' stroke='%s' stroke-width='1.5' points='%s'/>" % (colors[i % len(colors)], d))
    if labels:
        for i, lb in enumerate(labels):
            parts.append("<text x='%d' y='%d' font-size='12' fill='%s'>%s</text>" % (pad + 8 + i * 120, h - 4, colors[i % len(colors)], html.escape(lb)))
    parts.append("</svg>")
    return "".join(parts)


def _f(v, d=2):
    return "" if v is None else ("%.*f" % (d, v))


def build_html(info, items, speed_pts=None, photos=None, downtimes=None, spc=None):
    """info：批次資料 dict；photos：[(說明, bytes, content-type)]；回傳 HTML 文字"""
    e = html.escape
    sheets = int(info.get("sheets") or 0)
    ng = int(info.get("ng") or 0)
    rate = (100.0 * ng / sheets) if sheets else 0.0
    css = ("body{font-family:'Microsoft JhengHei',sans-serif;margin:24px;color:#222}h1{font-size:22px}"
           "h2{font-size:17px;border-bottom:2px solid #1f6feb;padding-bottom:4px;margin-top:28px}"
           "table{border-collapse:collapse;margin:8px 0}td,th{border:1px solid #ccc;padding:4px 10px;font-size:14px}"
           "th{background:#f0f3f7}.muted{color:#888}.grid{display:flex;flex-wrap:wrap;gap:8px}"
           ".grid figure{margin:0;width:180px}.grid img{width:180px;border:1px solid #ccc}"
           "figcaption{font-size:12px}@media print{h2{page-break-after:avoid}}")
    css += ("@page{size:A4;margin:14mm}.head{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #1f6feb;padding-bottom:6px}"
            ".head b{font-size:20px}.sign{margin-top:30px;display:flex;gap:0}.sign div{flex:1;border:1px solid #999;height:70px;padding:4px 8px;font-size:13px}"
            ".big{font-size:26px;font-weight:700}")
    out = ["<!doctype html><html lang='zh-Hant'><head><meta charset='utf-8'><title>品質報告 %s</title><style>%s</style></head><body>"
           % (e(info.get("batch", "")), css)]
    out.append("<div class='head'><b>%s</b><span>品質報告</span></div>" % e(info.get("title") or ""))
    out.append("<h1>品質報告：%s %s %s</h1>" % (e(info.get("customer", "")), e(info.get("factory", "")), e(info.get("version", ""))))
    out.append("<table><tr><th>機台</th><td>%s</td><th>客戶</th><td>%s</td></tr>"
               "<tr><th>廠</th><td>%s</td><th>版號</th><td>%s</td></tr>"
               "<tr><th>開始</th><td>%s</td><th>結束</th><td>%s</td></tr></table>"
               % (e(info.get("machine", "")), e(info.get("customer", "")), e(info.get("factory", "")),
                  e(info.get("version", "")), e(info.get("start", "")), e(info.get("end", ""))))
    if items.get("qty", True):
        un = int(info.get("unchecked") or 0)
        out.append("<h2>數量與 NG 率</h2><table><tr><th>總張數</th><th>OK</th><th>NG（已剔除）</th><th>未檢查</th><th>NG 率</th></tr>"
                   "<tr><td class='big'>%d</td><td class='big'>%d</td><td class='big'>%d</td><td>%d</td><td class='big'>%.2f%%</td></tr></table>"
                   % (sheets, max(0, sheets - ng - un), ng, un, rate))
    sp = speed_pts or []
    if items.get("speed", True):
        out.append("<h2>車速曲線</h2>")
        out.append(_svg_line([[(t, a) for t, a, _ in sp], [(t, s) for t, _, s in sp]],
                             labels=["實際車速", "設定車速"]))
    if items.get("speed_set", True):
        act = [a for _, a, _ in sp if a is not None]
        st = [s for _, _, s in sp if s is not None]
        run = [a for a in act if a > 0]
        out.append("<h2>設定 vs 實際車速</h2><table><tr><th></th><th>平均</th><th>最高</th></tr>"
                   "<tr><th>設定</th><td>%s</td><td>%s</td></tr><tr><th>實際（運轉中）</th><td>%s</td><td>%s</td></tr></table>"
                   % (_f(sum(st) / len(st), 1) if st else "—", _f(max(st), 1) if st else "—",
                      _f(sum(run) / len(run), 1) if run else "—", _f(max(run), 1) if run else "—"))
        if st and run:
            out.append("<p>實際平均是設定平均的 %.1f%%。</p>" % (100.0 * (sum(run) / len(run)) / ((sum(st) / len(st)) or 1)))
    if items.get("photos", True):
        out.append("<h2>NG 照片</h2>")
        ph = photos or []
        if not ph:
            out.append("<p class='muted'>這一批沒有 NG 照片。</p>")
        else:
            out.append("<div class='grid'>")
            for cap, data, ct in ph[:MAX_PHOTOS]:
                out.append("<figure><img src='data:%s;base64,%s'><figcaption>%s</figcaption></figure>"
                           % (ct, base64.b64encode(data).decode(), e(cap)))
            out.append("</div>")
            if len(ph) > MAX_PHOTOS:
                out.append("<p class='muted'>只放前 %d 張，其餘在 AOI 影像資料夾。</p>" % MAX_PHOTOS)
    if items.get("downtime", True):
        out.append("<h2>停機紀錄</h2>")
        dts = downtimes or []
        if not dts:
            out.append("<p class='muted'>這段時間沒有停機。</p>")
        else:
            tot = sum(int(d.get("secs", 0)) for d in dts)
            out.append("<table><tr><th>開始</th><th>結束</th><th>秒數</th><th>原因</th></tr>")
            for d in dts:
                out.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                           % (e(d.get("start", "")), e(d.get("end", "") or "進行中"), d.get("secs", 0), e(d.get("reason") or "未填原因")))
            out.append("</table><p>共 %d 次、%d 秒。</p>" % (len(dts), tot))
    if items.get("spc", True) and spc is not None:
        out.append("<h2>SPC</h2>")
        if not spc:
            out.append("<p class='muted'>沒有工具數值（要開 IV4 自動傳送判定結果）。</p>")
        else:
            out.append("<table><tr><th>項目</th><th>筆數</th><th>平均</th><th>標準差</th><th>最小</th><th>最大</th><th>下限</th><th>上限</th><th>Cp</th><th>Cpk</th></tr>")
            for s in spc:
                out.append("<tr><td>%s</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                           % (e(s["name"]), s["n"], _f(s["mean"], 3), _f(s["std"], 3), _f(s["min"], 3), _f(s["max"], 3),
                              e(str(s["lo"])), e(str(s["hi"])), _f(s["cp"]), _f(s["cpk"])))
            out.append("</table>")
            for s in spc:
                tr = s.get("trend") or []
                out.append("<p>%s</p>" % e(s["name"]))
                out.append(_svg_line([[(i, v) for i, v in enumerate(tr)]], h=160))
    out.append("<p class='muted'>批次：%s　產生時間：%s</p>" % (e(info.get("batch", "")), time.strftime("%Y-%m-%d %H:%M:%S")))
    if info.get("sign", True):
        out.append("<div class='sign'><div>品管</div><div>生產</div><div>客戶確認</div></div>")
    out.append("</body></html>")
    return "".join(out)


def write_report(folder, info, html_text):
    os.makedirs(folder, exist_ok=True)
    safe = "".join(c for c in str(info.get("batch") or time.strftime("%Y%m%d_%H%M%S")) if c not in '\\/:*?"<>|')
    p = os.path.join(folder, "品質報告_%s.html" % safe)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html_text)
    reclog.replace(tmp, p)
    return p
