# -*- coding: utf-8 -*-
"""產生三份說明文件（HTML＋PDF）：IV4 設定說明、PLC 修改說明、拍照流程說明。用 Chrome 轉 PDF。"""
import os
from playwright.sync_api import sync_playwright
D = os.path.dirname(os.path.abspath(__file__))
VER = "v4.3.0"
CSS = """
@page { size: A4; margin: 15mm 15mm 16mm 15mm; }
body { font-family: "Noto Sans CJK TC","Microsoft JhengHei",sans-serif; color:#1d2733; font-size:10.5pt; line-height:1.65; margin:0; }
h1 { font-size:20pt; color:#12305f; border-bottom:3px solid #1f5fbf; padding-bottom:2mm; margin:0 0 3mm; }
h2 { font-size:14pt; color:#12305f; margin:6mm 0 2mm; break-after:avoid; border-left:5px solid #1f5fbf; padding-left:3mm; }
h3 { font-size:11.5pt; color:#1f5fbf; margin:4mm 0 1mm; break-after:avoid; }
p { margin:1.2mm 0 2mm; } ul,ol { margin:1mm 0 2.5mm; padding-left:6mm; } li { margin:.7mm 0; }
table { width:100%; border-collapse:collapse; margin:2mm 0 3mm; font-size:9.6pt; } tr { break-inside:avoid; }
th,td { border:1px solid #c9d1dc; padding:1.3mm 2mm; vertical-align:top; text-align:left; } th { background:#eaf1fb; color:#12305f; white-space:nowrap; }
code, pre { font-family: Consolas, "Noto Sans Mono CJK TC", monospace; font-size:9pt; }
pre { background:#f4f7fa; border:1px solid #d5dce6; border-radius:2mm; padding:2.5mm 3mm; white-space:pre-wrap; break-inside:avoid; margin:2mm 0 3mm; }
.box { border-radius:2mm; padding:2.5mm 3.5mm; margin:2.5mm 0; break-inside:avoid; }
.tip { background:#eaf1fb; border-left:4px solid #1f5fbf; } .warn { background:#fff4e5; border-left:4px solid #e8890c; } .bad { background:#fdeceb; border-left:4px solid #c23b32; }
.box b.t { display:block; margin-bottom:.6mm; }
.ref { color:#6a2fb0; font-size:9pt; white-space:nowrap; }
.meta { color:#5b6678; font-size:9.5pt; margin-bottom:4mm; }
.step { counter-increment: s; } .chk { font-size:12pt; }
svg text { font-family: "Noto Sans CJK TC","Microsoft JhengHei",sans-serif; }
"""
R = lambda t: '<span class="ref">［%s］</span>' % t
BOX = lambda k, t, b: '<div class="box %s"><b class="t">%s</b>%s</div>' % (k, t, b)

DOCS = {}

# =====================================================================================================
DOCS["IV4 設定說明"] = f"""
<h1>IV4 設定說明（AOI 相機）</h1>
<div class="meta">AOI生產優化系統 {VER}　·　給阿量（設定相機的人）　·　手冊頁碼都是《IV4 系列使用者手冊 K80TW》的 PDF 實際頁碼</div>
{BOX("warn","先講清楚：哪些我沒辦法在雲端驗證","<ul><li>IV4 自動傳送時送出的字串格式（特別是「各工具判定」那一段）手冊沒寫死範例，軟體目前接受 <code>01:NG</code>、<code>T02=OK</code> 這兩種寫法。<b>請到現場在「AOI › 相機設定 › 最近收到的自動傳送字串」看實際字串</b>，不一樣就拍給我改。</li><li>IV4 處理時間 14 ms、視野 93 mm 都是推算值，以現場讀到的為準（6. 怎麼看處理時間）。</li></ul>")}

<h2>1. 要改的地方一覽</h2>
<table><tr><th style="width:5%">#</th><th style="width:24%">項目</th><th style="width:33%">改成</th><th>為什麼</th><th style="width:14%">頁碼</th></tr>
<tr><td>1</td><td>FTP 輸出位置</td><td>FTP，IP＝工業電腦，埠 21，帳號密碼同軟體「設定 › 連線」</td><td>照片傳到軟體，軟體依紙張分資料夾</td><td>PDF 280–289</td></tr>
<tr><td>2</td><td>FTP 傳送條件</td><td>條件 2 選「NG」（只傳 NG 照片）</td><td>IV4 的 FTP 暫存只有 20 張，車速快全部傳會塞住、傳送失敗</td><td>PDF 280–289</td></tr>
<tr><td>3</td><td>檔案格式</td><td>JPEG；「附加綜合判定條件」有效、「時間戳記」有效</td><td>檔名才會有 OK／NG 和時間；JPEG 一張約 154 KB（BMP 3.6 MB）</td><td>PDF 280–289</td></tr>
<tr><td>4</td><td>自動傳送判定結果</td><td>不用在 IV4 上設；軟體連上會送 <code>OE,1</code> 開啟（設定 › 連線 › 每張判定結果＝IV4 自動傳送）</td><td>每一張照片的 OK／NG 走 TCP 8500 送來，OK 照片不用傳 FTP 也能計數</td><td>PDF 424–444（指令表 427）</td></tr>
<tr><td>5</td><td>自動傳送的輸出內容</td><td>加入「各工具判定」</td><td>「位置 → 看哪幾個工具」要知道是哪個工具 NG，才不會一次三個 alarm</td><td>PDF 424–444</td></tr>
<tr><td>6</td><td>觸發延遲</td><td>0</td><td>拍照時機由 PLC 算好，IV4 不要再延遲</td><td>PDF 458–461</td></tr>
<tr><td>7</td><td>縮短處理時間</td><td>先試「高速化處理」、縮小「拍攝範圍」</td><td>400 張/分時拍攝間距下限 95 mm 大於上限 80 mm，糊面會漏拍</td><td>PDF 101、222–224</td></tr>
<tr><td>8</td><td>程式切換方法</td><td>「面板/PC/通訊/自動切換」</td><td>配方換版號時要用通訊切換程式（PW 指令）</td><td>PDF 226–232</td></tr>
<tr><td>9</td><td>SD 卡自動備份</td><td>保持有效（現在有插 SD 卡）</td><td>換 IV4 時用 SD 卡還原基準圖像和工具位置（軟體讀不到這兩樣）</td><td>PDF 277–278</td></tr></table>

<h2>2. FTP 設定（照片傳給軟體）</h2>
<ol><li>IV4 畫面：<b>設定中 → 感測器擴充設定 → 連線工具程式 → 輸出圖像／結果</b> → 輸出位置選 <b>FTP</b>。 {R("PDF 280")}<br>注意：輸出位置只能選一個（FTP／SFTP／SD 卡），所以 SD 卡不能同時當 FTP 的備份。</li>
<li>連接位置：IP＝工業電腦的 IP；通訊埠 21（跟軟體「設定 › 連線 › FTP 埠」一樣）；使用者名稱、密碼跟軟體一樣（使用者名稱最多 48 字、密碼最多 16 字）；PASV「有效」。</li>
<li>按「連接測試」：成功的話軟體事件紀錄會寫「IV4 FTP 連線測試成功」。 {R("PDF 280–289")}</li>
<li>檔案格式 <b>JPEG</b>；「附加綜合判定條件」有效、「時間戳記」有效。檔名用「標準」：<code>名稱_連號_程式號_OK或NG_日期_時間.jpeg</code>。名稱只能英數字（中文資料夾由軟體自己建）。</li>
<li>傳送條件：條件 1「綜合判定」，條件 2「<b>NG</b>」。軟體「設定 › 連線」勾「IV4 只用 FTP 傳 NG 照片」。</li></ol>
{BOX("tip","為什麼只傳 NG","IV4 內部 FTP 暫存只有 20 張，來不及傳就丟掉（傳送失敗）。400 張/分、每張紙 3～5 張照片，全部傳一定塞住。只傳 NG＋自動傳送計數，OK 的紙一樣算得到。"+R("PDF 280–289"))}

<h2>3. 自動傳送判定結果（TCP 8500）</h2>
<ul><li>軟體「設定 › 連線」：IV4 IP、通訊埠 8500、每張判定結果選「IV4 自動傳送」。軟體連上後自己送 <code>OE,1</code>，IV4 不用另外設。 {R("PDF 427 指令表")}</li>
<li>IV4 無協議通訊最多同時 2 個連線，Port 8500，ASCII、CR 結尾。不要再開別的軟體連同一台 IV4 佔掉連線。 {R("PDF 424–444")}</li>
<li>自動傳送時，如果上一筆還在送又產生下一筆，那一筆會被丟掉 → 軟體會判那張紙「未檢查」（照片數不對），不會當 OK。</li>
<li><b>輸出內容加「各工具判定」</b>：在 IV4 自動傳送的輸出格式裡把工具 01～05 的判定都勾進去。到「AOI › 相機設定 › 最近收到的自動傳送字串」確認有看到 <code>01:OK,02:NG…</code> 這類內容。</li></ul>

<h2>4. 位置 → 看哪幾個工具（解決「一次三個 alarm」）</h2>
<p>同一個程式 P006 每拍一張，01～05 五個工具都會判斷，所以前角照片的糊面、後角工具也會 NG。軟體「設定 › AOI › 位置 → 看哪幾個工具」打開後，照同一張紙的拍照順序判斷位置：</p>
<table><tr><th>位置</th><th>拍照順序</th><th>建議勾的工具</th></tr>
<tr><td>前角</td><td>每張紙第 1 張</td><td>02 F_Edge、03 F_Area</td></tr>
<tr><td>糊面</td><td>第 2 張～倒數第 2 張</td><td>01 M_Area</td></tr>
<tr><td>後角</td><td>每張紙最後 1 張</td><td>04 B_Edge、05 B_Area</td></tr></table>
<p>照片數不對（例如只收到 2 張）→ 那張紙判「未檢查」，不算 OK，亮 ALARM（可改成剔除或只計數）。IV4 的綜合判定輸出（OUT1～OUT5 給 PLC）不受影響，PLC 的 CheckNg 照舊。</p>

<h2>5. 拍攝間距的上下限（400 張/分的問題）</h2>
<table><tr><th>項目</th><th>算法</th><th>250 張/分</th><th>400 張/分</th></tr>
<tr><td>下限</td><td>車速 ×（IV4 處理時間 14 ms＋1 ms）</td><td>約 60 mm</td><td>約 95 mm</td></tr>
<tr><td>上限</td><td>送紙方向視野 − 重疊 10 mm（230 mm 高時視野約 93 mm）</td><td>約 80 mm</td><td>約 80 mm</td></tr></table>
<p>400 張/分時下限 &gt; 上限 → 糊面會漏拍。軟體「設定 › AOI › 拍照時機」會依目前車速算出上下限，超出會紅字。照順序試：</p>
<ol><li><b>縮短處理時間</b>：拍攝條件裡開「高速化處理」、把「拍攝範圍」縮小到只框糊面需要的範圍。 {R("PDF 101、222–224")}</li>
<li><b>後台拍攝</b>（緩衝 2 張或 10 張）：前一張還在判斷就能觸發下一張。開了之後 PLC 不能再等 BUSY OFF 才觸發，PLC 程式要改（見《PLC 修改說明》P8）。 {R("PDF 101")}</li>
<li>調整位置補正、工具的搜尋範圍和旋轉範圍（範圍越大越慢）。 {R("PDF 222–224")}</li>
<li>相機裝高（現在約 23 cm，最多再加約 10 cm；33 cm 時視野約 130 mm，解析度從約 0.073 降到約 0.094 mm/px，要現場確認還看得出瑕疵）。</li></ol>
<p>動態模糊 ＝ 車速 × 曝光時間：400 張/分、曝光 0.1 ms 會糊 0.64 mm。曝光盡量短，不夠亮就加光。</p>

<h2>6. 怎麼看 IV4 處理時間</h2>
<p>IV4 運轉畫面（［運轉中］）<b>右上角</b>會顯示「處理時間」。用實際的紙跑一段，記下最大值，填到軟體「設定 › AOI › 拍照時機 › IV4 處理時間」。 {R("PDF 183–190、222")}</p>

<h2>7. 程式切換與配方</h2>
<ul><li>每個程式的「切換方法」要設「面板/PC/通訊/自動切換」，軟體才能用 PW 指令切換。 {R("PDF 226–232")}</li>
<li>每拍一張就切換程式不能用：讀取程式要 500 ms 以上。 {R("PDF 477")}</li>
<li>配方存的是：程式編號、工具界定值、OCR 基準文字（無協議指令讀得到的）。基準圖像、工具位置讀不出來，換 IV4 要先用 SD 卡還原。 {R("PDF 277–278")}</li></ul>

<h2>8. 現場檢查表</h2>
<table><tr><th style="width:6%">✔</th><th>項目</th></tr>
<tr><td class="chk">□</td><td>軟體頂部「AOI 已連線」、AOI 狀態寫「FTP 接收中」</td></tr>
<tr><td class="chk">□</td><td>IV4「連接測試」成功（事件紀錄有「FTP 連線測試成功」）</td></tr>
<tr><td class="chk">□</td><td>「相機設定 › 最近收到的自動傳送字串」有東西，而且有各工具判定</td></tr>
<tr><td class="chk">□</td><td>跑一段：AOI 首頁每張紙張數對（前角＋糊面＋後角），「未檢查」不增加</td></tr>
<tr><td class="chk">□</td><td>故意放一張壞的：只有對應位置 NG，不會一次三個</td></tr>
<tr><td class="chk">□</td><td>IV4 運轉畫面處理時間，填進軟體</td></tr>
<tr><td class="chk">□</td><td>慢車（250）、快車（400）各拍一段，看拍照位置有沒有跑掉（調「車速補償時間」）</td></tr></table>
"""

# =====================================================================================================
SVG_TIMING = """<svg viewBox="0 0 720 210" width="100%" style="max-width:180mm;display:block;margin:2mm auto">
<rect x="0" y="0" width="720" height="210" fill="#fff"/>
<text x="10" y="22" font-size="13" fill="#12305f" font-weight="700">一張紙經過 AOI 的時間（橫軸＝皮帶走的距離，CH1 計數）</text>
<line x1="40" y1="60" x2="700" y2="60" stroke="#8a95a5"/><text x="10" y="64" font-size="11">X5</text>
<polyline points="40,80 120,80 120,50 520,50 520,80 700,80" fill="none" stroke="#1f5fbf" stroke-width="2.5"/>
<text x="122" y="44" font-size="10" fill="#1f5fbf">紙邊到（I5 上升沿）記原點</text><text x="470" y="44" font-size="10" fill="#1f5fbf">紙尾（X6 下降沿）</text>
<line x1="120" y1="88" x2="150" y2="88" stroke="#c23b32" stroke-width="3"/><text x="122" y="102" font-size="10" fill="#c23b32">最短 ON 5 mm</text>
<line x1="40" y1="140" x2="700" y2="140" stroke="#8a95a5"/><text x="10" y="144" font-size="11">Y0</text>
<g fill="#1f8a4c"><rect x="300" y="122" width="6" height="18"/><rect x="345" y="122" width="6" height="18"/><rect x="390" y="122" width="6" height="18"/><rect x="435" y="122" width="6" height="18"/><rect x="480" y="122" width="6" height="18"/><rect x="660" y="122" width="6" height="18"/></g>
<text x="270" y="116" font-size="10">前角</text><text x="380" y="116" font-size="10">糊面（每隔拍攝間距）</text><text x="640" y="116" font-size="10">後角</text>
<line x1="120" y1="165" x2="300" y2="165" stroke="#333" marker-end="url(#a)"/><text x="150" y="180" font-size="10">光電到相機距離 − 車速×補償時間</text>
<line x1="300" y1="190" x2="345" y2="190" stroke="#333"/><text x="300" y="204" font-size="10">拍攝間距</text>
<defs><marker id="a" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6" fill="#333"/></marker></defs>
</svg>"""

DOCS["PLC 修改說明"] = f"""
<h1>AOI 的 PLC 修改說明（FX5U-32MT/ES）</h1>
<div class="meta">AOI生產優化系統 {VER}　·　PLC 程式「AOI檢測+線速度捕捉」　·　每一項都寫：怎麼改、為什麼、依據哪本手冊第幾頁</div>
{BOX("bad","沒有上機測過","下面的 ST 是<b>草稿</b>，照交接記錄的接線（X0/X1 編碼器、X5 光電、Y0 觸發 IV4…）和手冊寫的，沒有在你的 PLC 上跑過。特殊暫存器編號（例如 CH1 目前值）、指令在 ST 裡的寫法，請用 GX Works3 的說明（F1）或手冊確認後再下載。建議先在不接 IV4 的情況下用手轉計長輪測試。")}
{BOX("warn","禮拜一先確認（會影響下面的寫法）","<ol><li>PLC 裡實際的中斷是 <b>X5＋I5</b> 還是 X6＋I6（匯出的參數 PDF 第 27、39 頁寫的是 X6／I6，你說改過 X5）。MAIN1 的中斷設定、X5 的輸入響應時間要一起看。</li><li>X6 現在接什麼。P4 建議把光電同時接到 X5、X6（一個抓上升、一個抓下降）。</li><li>IV4 處理時間（運轉畫面右上角），決定要不要做 P8 後台拍攝。</li></ol>")}

<h2>總表</h2>
<table><tr><th style="width:6%">#</th><th style="width:26%">改什麼</th><th>為什麼</th><th style="width:20%">依據</th></tr>
<tr><td>P1</td><td>LR-Z 反應時間 SPd → hSP（1.5 ms）</td><td>出廠 10 ms，400 張/分時 1 ms 走 6.35 mm → 光是感測器就延遲約 63 mm</td><td>LR-Z 說明書 第 1、3 頁</td></tr>
<tr><td>P2</td><td>X5（和 X6）輸入響應時間 10 ms → 10 µs</td><td>實際響應時間＝數位濾波＋硬體濾波；10 ms 又是 63 mm 的誤差</td><td>FX5 應用篇 PDF 323；匯出參數 PDF 55</td></tr>
<tr><td>P3</td><td>PLC 時區 UTC+9 → UTC+8</td><td>台灣是 UTC+8，事件時間才對得上</td><td>匯出參數 PDF 14</td></tr>
<tr><td>P4</td><td>原點：I5 記紙邊計數值＋最短 ON 長度確認（X6 下降沿）</td><td>紙屑、角刀毛邊太短的 ON 不當紙邊；同一張紙不重複歸零</td><td>交接 H 節；FX5 應用篇（中斷）</td></tr>
<tr><td>P5</td><td>紙距自動學習、最小紙距自動＝紙距×0.75</td><td>dMinPitchPulse 不用手動設；印刷段固定 953 mm，糊箱段會因速比改變</td><td>交接 G、H 節</td></tr>
<tr><td>P6</td><td>車速：I31 每 10 ms 用 CH1 算 mm/ms</td><td>CH2 轉速每 1000 ms 才更新一次，補償會慢一秒；CH2 照舊保留 1000 ms</td><td>交接 G 節（CH2 測定單位 1000 ms）</td></tr>
<tr><td>P7</td><td>拍照改用 DHSCS（計數一到立即 ON Y0）＋車速補償</td><td>不在掃描裡比較，拍照位置不跟著掃描時間和車速跑</td><td>FX5 編程手冊 PDF 1043–1044；應用篇 PDF 288、289</td></tr>
<tr><td>P8</td><td>BUSY 與後台拍攝</td><td>處理時間 14 ms＋拍攝間距 75 mm 在 400 張/分時會一直等 BUSY</td><td>IV4 手冊 PDF 101</td></tr>
<tr><td>P9</td><td>漏觸發、紙屑、光電長 ON 計數，給軟體讀</td><td>沒拍到的紙不能當 OK；軟體顯示「漏觸發」「未檢查」</td><td>交接 H 節</td></tr>
<tr><td>P10</td><td>給軟體讀寫的 D／M 區（SLMP）</td><td>拍照時機由軟體寫入、可放配方；異常、復歸、燈號給軟體</td><td>FX5 通訊篇 PDF 92（SLMP 連接設備）</td></tr>
<tr><td>P11</td><td>拿掉 LsSpeed 的 Save／Catch、SM1312 觸發；EabFKnif／EabBKnifAdvSeatSet 拿掉</td><td>車速記錄改由軟體做；角落微調不用了，程式簡單</td><td>交接 G 7-4、H 節</td></tr></table>

<h2>P1　LR-Z 反應時間</h2>
<p><b>怎麼改：</b>LR-Z 本體選單「SPd」（反應時間）選 <b>hSP</b>（1.5 ms；另外兩個是 10 ms、50 ms）。dLY（延遲）維持 OFF。<br><b>為什麼：</b>400 張/分時線速度 381 m/min ＝ 6.35 mm/ms，10 ms 反應時間等於拍照位置晚 63.5 mm，而且車速一變位置就跑。 {R("LR-Z 說明書 第 1、3 頁")}</p>

<h2>P2　輸入響應時間</h2>
<p><b>怎麼改：</b>GX Works3 → 參數 → FX5UCPU → 模組參數 → 輸入響應時間：X5（和 P4 用的 X6）從 10 ms 改 <b>10 µs</b>。X0～X3 是高速計數器輸入，照現在設定。<br><b>為什麼：</b>手冊寫明實際響應時間＝數位濾波＋硬體濾波，10 ms 的數位濾波會讓中斷晚 10 ms。 {R("FX5 應用篇 PDF 323")}{R("匯出參數 PDF 55")}</p>

<h2>P3　時區</h2>
<p>參數 → CPU 參數 → 時間設定 → 時區 <b>UTC+8</b>。 {R("匯出參數 PDF 14")}</p>

<h2>P4　原點（紙邊）判斷</h2>
<p><b>規則（2026-12-19 定案）：</b>每一張紙都一定要等光電觸發才拍，不用預測位置拍照。</p>
<ol><li><b>I5（X5 上升沿）</b>：讀 CH1 目前值存 <code>dRise</code>。如果離上一個原點不到「最小紙距」→ 這是同一張紙上的毛邊，不理它（<code>dNoiseCnt</code>+1）。否則當「候選原點」。</li>
<li><b>I6（X6 下降沿）</b>：讀 CH1 存 <code>dFall</code>。ON 長度＝dFall−dRise：<ul><li>短於最短 ON 長度（D3006，預設 5 mm）→ 紙屑，取消候選，等下一次上升沿。</li><li>比學到的紙長多出 D3008（預設 10 mm）以上 → 紙屑黏在紙邊（光電一直 ON），<b>照常拍，這張判 NG</b>（M1005 ON 一下，<code>dLongCnt</code>+1）。</li></ul></li>
<li>候選原點走過最短 ON 長度還是 ON → 確認原點，排這張紙的拍照（P7）。</li></ol>
{BOX("tip","為什麼用 X6 抓下降沿","FX5 一個輸入只能設一種中斷沿。光電輸出並接到 X5（上升沿 I5）和 X6（下降沿 I6），兩個邊都是硬體中斷，量 ON 長度不受掃描時間影響。接之前確認 LR-Z 輸出電流夠推兩個輸入（FX5U 輸入約 4 mA／點）。<br>如果不想改接線：只用 I5，最短 ON 確認改成「排第一個拍照點時檢查 X5 還是 ON」，精度變差但可以用。")}
{BOX("warn","單一光電的極限（要跟你講清楚）","紙屑跟紙邊黏在一起（光電一直 ON）時，原點會提早，PLC 分不出來。P4 只能做到：這張照拍、判 NG、計數。要更準要靠 IV4 看前角位置偏多少（之後可以做：前角工具的位置補正量超過範圍就判 NG）。")}

<h2>P5　紙距學習</h2>
<p>每確認一個原點，算跟上一個原點的距離；跟目前平均差 ±10% 以內才拿來平均（最近 8 張）。學到的紙距寫到 D3010（×0.1 mm），軟體讀回來顯示、算「路上幾張紙」，跟版號紙幅差 5% 以上會提醒。最小紙距＝學到的紙距 × 0.75（還沒學到時用 D3002 拍攝間距的 5 倍當下限，避免一開始全部被擋）。</p>

<h2>P6　車速（10 ms 固定週期中斷）</h2>
<p>I31 已經設 10 ms。每次讀 CH1，跟上次相減 → 10 ms 走了幾個計數 → <code>rMmPerMs</code>。CH2（每轉 400 pulse、測定單位 1000 ms）照舊保留給畫面顯示，不用改。 {R("交接 G 節")}</p>

<h2>P7　拍照：DHSCS＋車速補償</h2>
<p><b>怎麼改：</b>每張紙排好拍照點（距離，從原點算起）：前角＝光電到相機距離；糊面＝前角＋拍攝間距×n（到紙尾前）；後角＝原點＋紙長＋光電到相機距離（紙長＝學到的紙距−紙間隙，或 ON 長度）。每個點的比較值：</p>
<pre>比較值 ＝（原點 ＋ 目標距離 − 車速(mm/ms) × 補償時間(ms)）× 4      ← 2 相 4 倍頻，1 mm ＝ 4 計數</pre>
<p>用 <b>DHSCS</b> 把比較值設給 CH1，計數一到硬體立刻 ON Y0（不等掃描）。Y0 ON 後在掃描裡 RST、載入下一個點的比較值。 {R("FX5 編程手冊 PDF 1043–1044")}</p>
{BOX("warn","注意兩件事", "<ol><li>比較值改了以後，要等那一次掃描的 END 才生效。兩個拍照點最近 75 mm ÷ 6.35 ＝ 11.8 ms，掃描時間要遠小於這個（看 SD524 掃描時間）。 "+R("FX5 應用篇 PDF 288")+"</li><li>DHSCS 同時最多 32 個。這裡同時只用 1 個（下一個拍照點）。 "+R("FX5 應用篇 PDF 289")+"</li><li>IV4 觸發輸入要的最短 ON 時間看 IV4 手冊；Y0 至少 ON 1 ms 再關。 "+R("IV4 PDF 477")+"</li></ol>")}
<p><b>補償時間怎麼量：</b>慢車（250）和快車（400）各拍一段，看前角在照片裡的位置差多少 mm，補償時間（ms）＝ 位置差 ÷（快車 mm/ms − 慢車 mm/ms）。填到軟體「設定 › AOI › 拍照時機」，按「寫入 PLC」。</p>
{SVG_TIMING}

<h2>P8　BUSY 與後台拍攝</h2>
<p>現在 PLC 等 X11（BUSY）OFF 才觸發下一張。IV4 處理 14 ms 時，400 張/分、間距 75 mm（11.8 ms）一定會等，位置就漂掉。<br><b>如果 IV4 開了「後台拍攝」（緩衝 2 或 10 張）：</b>PLC 不再等 BUSY，照 DHSCS 時間直接觸發；改成「X12（AOI 異常）或 BUSY 持續太久（例如 &gt;100 ms）才停止並報 M1000」。 {R("IV4 PDF 101")}<br><b>沒開的話：</b>觸發時 BUSY 還 ON → 這一拍不打，<code>dSkipCnt</code>+1，那張紙照片數會少 → 軟體判「未檢查」，不會當 OK。</p>

<h2>P9　計數給軟體</h2>
<table><tr><th>軟元件</th><th>內容</th><th>軟體在哪裡用</th></tr>
<tr><td>D3020</td><td>漏觸發：兩個原點距離 &gt; 紙距×1.5 → 中間少了幾張就加幾</td><td>設定 › AOI › 漏觸發計數（填 AOI:D3020）→ AOI 首頁「漏觸發」</td></tr>
<tr><td>D3022</td><td>紙屑濾掉（太短的 ON、最小紙距內的上升沿）</td><td>點位表加一點即可看</td></tr>
<tr><td>D3024</td><td>光電 ON 太長（照拍、判 NG）</td><td>同上</td></tr>
<tr><td>D3026</td><td>BUSY 沒拍（P8）</td><td>同上</td></tr></table>

<h2>P10　給軟體的 D／M 區（照軟體預設值，要改兩邊一起改）</h2>
<table><tr><th>軟元件</th><th>讀／寫</th><th>內容</th></tr>
<tr><td>D100（32 位元浮點）</td><td>讀</td><td>線速度 m/min（曲線、車速）</td></tr>
<tr><td>D200</td><td>讀</td><td>紙張計數（每張紙 +1，照片分張用）；M58 ON 1 秒＝歸零</td></tr>
<tr><td>D3000／D3002／D3004／D3006／D3008</td><td>軟體寫</td><td>光電到相機距離、拍攝間距、補償時間、最短 ON、長 ON 判 NG（16 位元整數，×0.1，例 850.0 mm 寫 8500）</td></tr>
<tr><td>D3010</td><td>讀</td><td>學到的紙距（×0.1 mm）</td></tr>
<tr><td>D3020～D3026</td><td>讀</td><td>P9 計數</td></tr>
<tr><td>D310</td><td>讀</td><td>紙幅（印刷機經人機轉傳，可不用）</td></tr>
<tr><td>M40／M41</td><td>讀</td><td>資料夾開始／結束（開始檢查、停止檢查）</td></tr>
<tr><td>M50／M51</td><td>軟體寫（位反轉）</td><td>開始檢查／停止檢查按鈕</td></tr>
<tr><td>M52～M57</td><td>讀</td><td>ALARM、BUSY、前角 NG、糊面 NG、後角 NG、啟動 燈</td></tr>
<tr><td>M60／M61／M62</td><td>軟體寫</td><td>剔除這一捆、警報輸出、停機要求</td></tr>
<tr><td>M1000～M1031</td><td>讀</td><td>AOI 自己的異常（M1000 IV4 觸發逾時、M1005 光電長 ON…）→ 機台異常頁</td></tr>
<tr><td>M2000～M2255</td><td>讀</td><td>印刷機（力士樂）異常，人機轉傳</td></tr>
<tr><td>M3</td><td>軟體寫（點動 500 ms）</td><td>AOI 異常復歸</td></tr>
<tr><td>M110</td><td>軟體寫（點動）</td><td>印刷機異常復歸，人機轉傳過去</td></tr></table>
<p><b>SLMP 設定：</b>GX Works3 → 參數 → 模組參數 → 乙太網路埠 → 基本設定 → <b>對象設備連接配置設置</b>，加一個「SLMP 連接設備」，協定 TCP、埠號 5000（跟軟體「設定 › 連線 › PLC 清單」一樣）。FX5 乙太網路總共 8 個連線，人機、GX Works3 也會佔。 {R("FX5 通訊篇 PDF 92")}{R("通訊篇 PDF 480")}</p>
<p><b>糊箱機（R04EN）：</b>一樣加 SLMP 連接設備（埠號 5001），開放 D400（每捆張數）、D402（目前張數）、D404（總捆數）、M410（強制排出）、D500（異常碼）、M100（異常復歸）。CPU 內建網口最多 16 個連線。 {R("iQ-R 乙太網路應用篇 PDF 21、29–31")}</p>
<p><b>現有客戶用 RS-485（MC 4C 格式 5）：</b>軟體支援，送出的封包已和手冊範例逐 byte 比對一致（MELSEC 通訊協議篇 PDF 23 頁範例）。GX Works3 → 參數 → FX5UCPU → 模組參數 → 485 序列埠：協定格式「MC 協定」、傳文格式「格式 5」、站號、傳送速度、資料長度 <b>8 位元</b>、同位元、停止位元、和校驗，要跟軟體「新增 PLC」視窗一樣；寫入後要 <b>重新上電或復位</b> 才生效。 {R("MELSEC 通訊協議篇 PDF 13、19、21–23、30")}<br>格式 5 的回應前面有「回應識別碼 FFFFH＋結束碼」，舊版軟體少算這 2 byte，已修正。 {R("同上 PDF 19")}<br>先用 RS485測試工具 讀 D0～D9 確認通了，再接到本軟體。</p>

<h2>P11　拿掉的東西</h2>
<ul><li>LsSpeed 的 Save／Catch、mCatchStart／mCatchStop、SM1312 觸發記錄軟體：車速紀錄改由軟體自己取樣、存檔。</li>
<li>EabFKnifAdvSeatSet、EabBKnifAdvSeatSet：拍照時機準了以後不用角落微調。</li>
<li>CheckNg 第 17 行（前刀拍過才允許糊面確認）是故意的，<b>保留</b>；fbGlueCheckR_Trig 沒用到可以刪。</li></ul>

<h2>ST 草稿（沒上機，請對照手冊確認後再用）</h2>
<pre>(* ===== 全域變數（GX Works3 標籤）=====
   dRise, dFall, dOrigin, dLastOrigin, dCand : DINT   計數值（4 倍頻，1 mm = 4）
   dPitchAvg : DINT  學到的紙距（計數）     bCand : BOOL
   rMmPerMs : REAL   車速                    dPrevCnt : DINT
   dShot : ARRAY[0..15] OF DINT  這張紙的拍照點（計數）  iShot, nShot : INT
   D3000~D3010, D3020~D3026 見 P10 *)

(* ===== I5：X5 上升沿（紙邊到）===== *)
DHCMOV(TRUE, SD4500, 0, dRise);              (* 讀 CH1 目前值；SD4500 是否為 CH1 目前值請查應用篇高速計數器章節 *)
IF bCand THEN RETURN; END_IF;                (* 上一個候選還沒確認 *)
IF (dRise - dLastOrigin) &lt; (dPitchAvg * 3 / 4) AND dPitchAvg &gt; 0 THEN
    D3022 := D3022 + 1;                      (* 同一張紙上的毛邊、紙屑 *)
ELSE
    dCand := dRise;  bCand := TRUE;
END_IF;

(* ===== I6：X6 下降沿（紙尾，或紙屑結束）===== *)
DHCMOV(TRUE, SD4500, 0, dFall);
IF bCand AND (dFall - dCand) &lt; INT_TO_DINT(D3006) * 4 / 10 THEN
    bCand := FALSE;  D3022 := D3022 + 1;     (* 太短：紙屑 *)
ELSIF (dFall - dOrigin) &gt; dPitchAvg - INT_TO_DINT(D3012) * 4 / 10 + INT_TO_DINT(D3008) * 4 / 10 AND dPitchAvg &gt; 0 THEN
    M1005 := TRUE;  D3024 := D3024 + 1;      (* ON 太長：照拍、這張判 NG（D3012＝紙間隙，可不用） *)
END_IF;

(* ===== 主程式（每次掃描）：確認原點、排拍照點 ===== *)
DHCMOV(TRUE, SD4500, 0, dNow);
IF bCand AND X5 AND (dNow - dCand) &gt;= INT_TO_DINT(D3006) * 4 / 10 THEN
    bCand := FALSE;
    IF dLastOrigin &gt; 0 THEN                  (* 紙距學習＋漏觸發 *)
        dDist := dCand - dLastOrigin;
        IF dPitchAvg = 0 THEN dPitchAvg := dDist;
        ELSIF ABS(dDist - dPitchAvg) * 10 &lt; dPitchAvg THEN dPitchAvg := (dPitchAvg * 7 + dDist) / 8;
        ELSIF dDist * 2 &gt; dPitchAvg * 3 THEN D3020 := D3020 + DINT_TO_INT((dDist + dPitchAvg / 2) / dPitchAvg) - 1;
        END_IF;
        D3010 := DINT_TO_INT(dPitchAvg * 10 / 4);
    END_IF;
    dLastOrigin := dCand;  dOrigin := dCand;
    (* 排拍照點：前角、糊面（每隔拍攝間距）、後角 *)
    nShot := 0;  dCam := INT_TO_DINT(D3000) * 4 / 10;
    dShot[0] := dOrigin + dCam;  nShot := 1;
    dPos := dCam + INT_TO_DINT(D3002) * 4 / 10;
    WHILE (dPos &lt; dCam + dPaper - INT_TO_DINT(D3002) * 4 / 10) AND (nShot &lt; 15) DO
        dShot[nShot] := dOrigin + dPos;  nShot := nShot + 1;  dPos := dPos + INT_TO_DINT(D3002) * 4 / 10;
    END_WHILE;
    dShot[nShot] := dOrigin + dCam + dPaper;  nShot := nShot + 1;      (* 後角；dPaper＝紙長（計數） *)
    iShot := 0;  bArm := TRUE;
END_IF;
IF bArm THEN                                   (* 載入下一個拍照點：比較值在這次 END 才生效（應用篇 PDF 288） *)
    dCmp := dShot[iShot] - REAL_TO_DINT(rMmPerMs * INT_TO_REAL(D3004) / 10.0 * 4.0);
    DHSCS(TRUE, dCmp, CH1, Y0);              (* 計數到 dCmp 立刻 ON Y0；寫法請查編程手冊 PDF 1043–1044 *)
    bArm := FALSE;
END_IF;
IF Y0 THEN                                     (* 觸發過了：1 ms 後關、排下一點 *)
    tY0(IN := TRUE, PT := T#1MS);
    IF tY0.Q THEN RST(TRUE, Y0); tY0(IN := FALSE); iShot := iShot + 1; bArm := iShot &lt; nShot; END_IF;
END_IF;

(* ===== I31：10 ms 固定週期 → 車速 ===== *)
DHCMOV(TRUE, SD4500, 0, dCnt10);
rMmPerMs := DINT_TO_REAL(dCnt10 - dPrevCnt) / 4.0 / 10.0;  dPrevCnt := dCnt10;</pre>
"""

# =====================================================================================================
DOCS["拍照流程說明"] = f"""
<h1>拍照流程說明：一張紙從進來到判定、剔除</h1>
<div class="meta">AOI生產優化系統 {VER}　·　說明 v4.3 軟體和 PLC 怎麼處理每一張紙　·　PLC 的部分要等《PLC 修改說明》改完才會完全照這樣跑</div>
<h2>1. 整體流程</h2>
<table><tr><th style="width:6%">#</th><th style="width:18%">誰</th><th>做什麼</th></tr>
<tr><td>1</td><td>PLC（I5 中斷）</td><td>光電看到紙邊 → 記下 CH1 計數值當候選原點；離上一個原點太近（&lt; 紙距×0.75）是毛邊，不理。</td></tr>
<tr><td>2</td><td>PLC</td><td>光電 ON 超過最短長度（5 mm）→ 確認原點、學紙距、算漏觸發；太短 → 紙屑。</td></tr>
<tr><td>3</td><td>PLC（DHSCS）</td><td>照「光電到相機距離、拍攝間距、紙長」排拍照點，扣掉車速×補償時間；計數一到硬體直接 ON Y0 觸發 IV4。</td></tr>
<tr><td>4</td><td>PLC</td><td>紙張計數 D200 +1（照片分張用）。</td></tr>
<tr><td>5</td><td>IV4</td><td>拍照、判斷（01～05 五個工具都判）；OUT1～OUT5 給 PLC（CheckNg 照舊）。</td></tr>
<tr><td>6</td><td>IV4 → 軟體（TCP 8500）</td><td>自動傳送：每張照片的 OK／NG、各工具判定、數值。</td></tr>
<tr><td>7</td><td>IV4 → 軟體（FTP）</td><td>只傳 NG 照片（JPEG）。</td></tr>
<tr><td>8</td><td>軟體</td><td>用 D200 把照片和判定結果歸到「哪一張紙」（有傳送延遲補償）。</td></tr>
<tr><td>9</td><td>軟體</td><td>下一張紙開始超過（延遲補償＋2 秒）→ 結算上一張：<br>・<b>位置 → 工具</b>：第 1 張＝前角、最後 1 張＝後角、中間＝糊面，只看那個位置勾的工具。<br>・照片數不夠 → <b>未檢查</b>（不算 OK、亮 ALARM、可剔除）。<br>・有一個位置 NG → 這張紙 NG。</td></tr>
<tr><td>10</td><td>軟體</td><td>計數：本批、本班、當日；NG 寫進 NG 分析（帶 NG 當下的車速和點位）；照片牆。</td></tr>
<tr><td>11</td><td>軟體</td><td>剔除：這張紙排進「路上」佇列（AOI 到糊箱機計數光電約 6 張），糊箱機每數一張就拿一張出來 → 知道是<b>第幾捆第幾張</b>。</td></tr>
<tr><td>12</td><td>軟體 → PLC</td><td>捆裡有 NG：整捆剔除（M60）、只警報（M61）或停機（M62），照「設定 › 公共 › 剔除與警報」。</td></tr>
<tr><td>13</td><td>軟體</td><td>停止檢查（一批結束）→ 自動產生給客戶的品質報告（HTML＋PDF）。</td></tr></table>

<h2>2. 時間軸（400 張/分）</h2>
{SVG_TIMING}
<ul><li>400 張/分：線速度 381 m/min ＝ 6.35 mm/ms；一張紙（953 mm）150 ms。</li>
<li>拍攝間距 75 mm ＝ 11.8 ms 一拍；IV4 處理 14 ms → 沒開後台拍攝就會等 BUSY（見 IV4 設定說明第 5 節）。</li>
<li>光電 10 ms＋輸入濾波 10 ms 原本會讓位置晚約 127 mm，而且跟著車速變；P1、P2 改完剩不到 10 mm，再用補償時間扣掉。</li></ul>

<h2>3. 一張紙的判定規則</h2>
<table><tr><th style="width:28%">狀況</th><th>結果</th><th style="width:22%">畫面</th></tr>
<tr><td>照片數對、位置工具都 OK</td><td>OK</td><td>本張紙 OK（綠）</td></tr>
<tr><td>某位置勾的工具 NG</td><td>NG，NG 位置寫出前角／糊面／後角</td><td>紅、照片牆、NG 分析</td></tr>
<tr><td>其他位置的工具 NG（例：前角照片的糊面工具）</td><td>不算（這就是「一次三個 alarm」的解法）</td><td>—</td></tr>
<tr><td>照片數不夠、順序不對</td><td><b>未檢查</b>，不算 OK</td><td>數量統計「未檢查」＋ALARM</td></tr>
<tr><td>光電沒等到紙邊</td><td>那張沒拍，PLC 記<b>漏觸發</b></td><td>數量統計「漏觸發」</td></tr>
<tr><td>光電一直 ON（紙屑黏在紙邊）</td><td>照拍、這張判 NG（PLC M1005）</td><td>機台異常頁</td></tr>
<tr><td>人工複判</td><td>照人判的算，記誰、什麼時候、原判定</td><td>AOI 首頁</td></tr></table>

<h2>4. 第幾捆第幾張怎麼算</h2>
<ul><li>糊箱機（R04EN，SLMP 直接讀）：每捆張數 D400、目前捆內張數 D402、總捆數 D404、強制排出 M410。</li>
<li>路上張數 ＝ AOI 到計數光電距離 ÷（紙幅＋紙間隙）。例：5600 ÷（830＋123.2）＝ 5.9 → 約 6 張。紙幅跟著版號；沒設就用 AOI 量到的紙距。</li>
<li>AOI 判完的紙排進佇列；糊箱機「目前張數」每 +1 拿一張 → 這張在第幾捆第幾張。</li>
<li>目前張數變小（滿捆、強制排出）＝這捆結束；總捆數變小（歸零）＝上一批存檔、另開新批。</li></ul>

<h2>5. 斷線、異常時怎麼辦（穩定運作的設計）</h2>
<table><tr><th style="width:28%">狀況</th><th>軟體怎麼處理</th></tr>
<tr><td>某台 PLC 斷線</td><td>只有那台的點顯示「-」，其他照常；事件紀錄只寫一筆；5→10→30→60 秒自動重試；不跳視窗。AOI 按鈕只看 AOI 那台有沒有連上。</td></tr>
<tr><td>開程式</td><td>照上次的選擇自動連 PLC 和 IV4（預設連線），不用按。</td></tr>
<tr><td>IV4 斷線</td><td>2 秒後自動重連，重連後自動送 OE,1。</td></tr>
<tr><td>照片晚到</td><td>延遲補償＋2 秒才結算，晚到的照片還是歸到對的紙。</td></tr>
<tr><td>硬碟快滿</td><td>可用＝設定上限和硬碟剩餘取小的；超過自動刪最舊的資料夾（或停止存並警報）。</td></tr>
<tr><td>設定檔有錯</td><td>先另存原檔（config_有錯誤_時間.json）再暫用預設值，不會蓋掉客戶的設定。</td></tr>
<tr><td>每天</td><td>自動備份設定、帳號、客戶與配方（時間、保留天數可設）。</td></tr></table>
"""


def build():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
        for name, body in DOCS.items():
            html = '<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>%s</title><style>%s</style></head><body>%s</body></html>' % (name, CSS, body)
            hp = os.path.join(D, "%s %s.html" % (name, VER))
            open(hp, "w", encoding="utf-8").write(html)
            pg = b.new_page(); pg.goto("file://" + hp); pg.wait_for_load_state("networkidle")
            pg.pdf(path=os.path.join(D, "%s %s.pdf" % (name, VER)), format="A4", print_background=True, prefer_css_page_size=True,
                   display_header_footer=True, header_template="<div></div>",
                   footer_template='<div style="width:100%%;font-size:8pt;color:#6a7688;padding:0 15mm;display:flex;justify-content:space-between"><span>AOI生產優化系統 %s　%s</span><span>第 <span class="pageNumber"></span> / <span class="totalPages"></span> 頁</span></div>' % (VER, name))
            pg.close()
            print("完成", name)
        b.close()


if __name__ == "__main__":
    build()
