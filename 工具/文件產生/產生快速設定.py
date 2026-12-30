# -*- coding: utf-8 -*-
"""快速設定版：IV4 端＋AOI 端，一張表＋重點圖（用既有的標紅框圖）"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 產生說明文件 as G
G.VER = "v4.4.8"

def im(p, cap):
    return '<figure style="margin:0;break-inside:avoid;width:49%%;display:inline-block;vertical-align:top"><img src="圖/%s" style="width:100%%;border:1px solid #c9d1dc"><figcaption style="font-size:8.5pt;color:#5b6678">%s</figcaption></figure>' % (p, cap)

def grid(*a):
    return '<div style="display:flex;gap:2%;flex-wrap:wrap;margin:2mm 0">' + "".join(im(*x) for x in a) + '</div>'

def tbl(rows):
    return '<table style="font-size:11pt"><tr><th style="width:6%">步</th><th style="width:34%">去哪裡</th><th>填什麼</th></tr>' + "".join(
        '<tr><td style="text-align:center;font-weight:bold;color:#c21e1e">%s</td><td>%s</td><td>%s</td></tr>' % r for r in rows) + '</table>'

iv = tbl([
 ("1", "感測器擴充設定 → 機器設定 → 網路設定［設定］", "抄下 <b>IV4 的 IP</b>（不用改）"),
 ("2", "感測器擴充設定 → 連線工具程式 → 輸出圖像／結果", "輸出位置：<b>FTP</b>"),
 ("3", "連接位置［設定］", "IP＝<b>工業電腦 IP</b>；埠 <b>21</b>；帳號、密碼＝<b>軟體 FTP 帳密</b>；PASV <b>有效</b>；［連接測試］要成功"),
 ("4", "傳送條件 條件 1［設定］", "綜合判定 ＝ <b>NG</b>（只傳 NG 照片）；標準；附加綜合判定條件 有效；時間戳記 有效"),
 ("5", "感測器設定 → 4 輸出分配 → 擴充功能", "邏輯1＝AND(工具02,03)；邏輯2＝AND(工具04,05)；邏輯3＝OR(工具01,邏輯1,邏輯2)；<b>綜合判定條件選邏輯3</b>"),
 ("6", "感測器設定 → 1 拍攝條件 → 觸發條件", "外部觸發；觸發延遲 <b>0 ms</b>"),
 ("7", "1 拍攝條件 → 高速拍攝", "高速化處理 <b>ON</b>；後台拍攝 <b>ON（10 張）</b>（PLC 程式改好才開）"),
 ("8", "感測器擴充設定 → 輸出入設定 → 選項", "程式切換方法：<b>控制面板／PC／通訊／自動切換</b>"),
 ("9", "［運轉］畫面左上", "看「處理」ms，記下來填軟體"),
]) + grid(("iv1b.png", "①看 IP"), ("iv2c.png", "②輸出位置選 FTP"), ("iv3b.png", "③FTP 連到工業電腦"), ("iv4b.png", "④條件選 NG（手冊圖是 OK，你選 NG）"),
          ("iv5d.png", "⑤邏輯設定（工具選「使用」）"), ("iv6b.png", "⑥外部觸發、延遲 0"), ("iv7.png", "⑦高速化＋後台拍攝"), ("iv9.png", "⑨處理時間看這裡"))

sw = tbl([
 ("1", "設定 → 連線 → 運轉模式、PLC 清單", "選<b>單機</b>或<b>連線</b>。AOI(FX5U)（連線模式加糊箱機）：SLMP TCP 或 MODBUS/TCP，IP、埠號跟 GX Works3 一樣，自動連線打勾，［測試連線］要已連線"),
 ("2", "設定 → 連線 → AOI 連線", "IV4 IP＝IV4 第 1 步的；埠 <b>8500</b>；FTP 開啟、埠 <b>21</b>、帳密同 IV4；每張判定結果＝<b>IV4 自動傳送</b>；<b>勾</b>「只用 FTP 傳 NG 照片」"),
 ("3", "設定 → 即時數據 → 採集方式", "取樣週期 <b>500</b> ms"),
 ("4", "設定 → AOI → 檢查按鈕、線速度校正", "開始 <b>M1</b>、停止 <b>M2</b>、ALARM <b>M4</b>；校正係數 <b>D420</b>，先寫 <b>1</b>；未檢查的紙：計數＋ALARM"),
 ("5", "設定 → AOI → 拍照時機", "只填兩個：鏡頭到紙板高度 <b>230</b>、光電到相機 <b>300</b>（用尺量）。視野、間距、糊面長度軟體和光電自己來。先［儲存設定］再［寫入 PLC］；算式不能是紅字"),
 ("6", "設定 → AOI → 位置 → 看哪幾個工具", "前角 <b>02、03</b>；糊面 <b>01</b>；後角 <b>04、05</b>"),
 ("7", "AOI → 相機設定", "跑紙後「最近收到的字串」要像 <code>RT,01234,OK,…</code>"),
]) + grid(("sw2.png", "②AOI 連線"), ("sw3.png", "③取樣週期"), ("sw5.png", "⑤拍照時機＋每張紙紀錄"), ("sw6.png", "⑥位置 → 工具"))

warn = G.BOX("warn", "400 張/分來不來得及", "一張紙拍幾張 × IV4 處理時間 ≤ 150 ms × 0.8 ＝ 120 ms。糊面 350：6 張 × 14 ms ＝ 84 ms 可以；糊面 700：10 張 × 14 ms ＝ 140 ms <b>來不及</b>。軟體拍照時機頁會直接算（紅字＝來不及）。")
body = ("<h1>快速設定（IV4 端＋AOI 端）</h1><div class=\"meta\">AOI生產優化系統 v4.4.8　·　順序：PLC → IV4 → AOI 軟體　·　細節與手冊頁碼見另外三份　·　紅框＝要動的位置</div>" + warn +
        "<h2>A. IV4 端（在 IV4 上改）</h2>" + iv + "<h2>B. AOI 端（工業電腦軟體，用廠商帳號登入）</h2>" + sw)
G.DOCS.clear(); G.DOCS["快速設定"] = body
G.build()
