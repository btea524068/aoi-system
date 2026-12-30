# -*- coding: utf-8 -*-
"""操作員手冊：HTML → Chromium 列印 A4 PDF（封面無頁碼＋內文有頁碼），目錄頁碼兩次排版取得"""
import os, re, json, subprocess, unicodedata
from playwright.sync_api import sync_playwright
from pypdf import PdfReader, PdfWriter

D = os.path.dirname(os.path.abspath(__file__))
VER = "v4.3.0"
DATE = "2026 年 12 月"

CSS = """
@page { size: A4; margin: 18mm 17mm 20mm 17mm; }
* { box-sizing: border-box; }
body { font-family: "Noto Sans CJK TC", "Microsoft JhengHei", sans-serif; color: #1d2733; font-size: 11pt; line-height: 1.65; margin: 0; }
h1.ch { font-size: 21pt; margin: 0 0 4mm; padding-bottom: 3mm; border-bottom: 3px solid #1f5fbf; color: #12305f; break-before: page; }
h1.ch .no { color: #1f5fbf; margin-right: 4mm; }
h2 { font-size: 14pt; margin: 7mm 0 2mm; color: #12305f; break-after: avoid; }
p { margin: 1.5mm 0 2.5mm; }
.lead { font-size: 11.5pt; color: #3a4556; }
figure { margin: 3mm 0 4mm; break-inside: avoid; text-align: center; }
figure img { max-width: 86%; border: 1px solid #c9d1dc; border-radius: 2mm; }
figure img.small { max-width: 62%; } figure img.tiny { max-width: 42%; } figure img.mid { max-width: 74%; }
.keep { break-inside: avoid; }
.side { display: flex; gap: 5mm; align-items: flex-start; break-inside: avoid; } .side p { flex: 1; } .side figure { flex: 1; margin: 0; } figure img.full { max-width: 100%; }
figcaption { font-size: 9.5pt; color: #5a6678; margin-top: 1.5mm; }
table { width: 100%; border-collapse: collapse; margin: 2mm 0 4mm; font-size: 10.5pt; break-inside: avoid; }
.pair { display: flex; gap: 5mm; break-inside: avoid; } .pair figure { flex: 1; margin: 2mm 0; } .pair figure img { max-width: 100%; }
tr { break-inside: avoid; }
th, td { border: 1px solid #c9d1dc; padding: 1.6mm 2.4mm; vertical-align: top; }
th { white-space: nowrap; background: #eaf1fb; color: #12305f; font-weight: 700; text-align: left; }
td.n { width: 13mm; text-align: center; font-weight: 700; color: #c0392b; }
ol, ul { margin: 1.5mm 0 3mm; padding-left: 7mm; }
li { margin: 1mm 0; }
.box { border-radius: 2mm; padding: 3mm 4mm; margin: 3mm 0; break-inside: avoid; }
.tip { background: #eaf1fb; border-left: 4px solid #1f5fbf; }
.warn { background: #fff4e5; border-left: 4px solid #e8890c; }
.box b.t { display: block; margin-bottom: 1mm; }
.btn { display: inline-block; padding: 0 2.2mm; border-radius: 1.2mm; font-size: 9.5pt; font-weight: 700; color: #fff; line-height: 1.6; }
.b-green { background: #1f8a4c; } .b-red { background: #c23b32; } .b-orange { background: #e8890c; } .b-blue { background: #1f5fbf; } .b-gray { background: #6a7688; }
.lamp { display: inline-block; width: 3.2mm; height: 3.2mm; border-radius: 50%; vertical-align: -0.4mm; margin-right: 1mm; }
/* 封面 */
.cover { height: 257mm; display: flex; flex-direction: column; justify-content: space-between; padding: 10mm 6mm 6mm; }
.cover .logo { width: 78mm; }
.cover .mid { border-left: 6px solid #1f5fbf; padding-left: 8mm; }
.cover h1 { font-size: 36pt; margin: 0; color: #12305f; letter-spacing: 1mm; }
.cover .sub { font-size: 18pt; color: #1f5fbf; margin-top: 3mm; }
.cover .ver { font-size: 13pt; color: #3a4556; margin-top: 10mm; }
.cover .foot { border-top: 1px solid #c9d1dc; padding-top: 4mm; font-size: 11pt; color: #3a4556; display: flex; justify-content: space-between; }
/* 大綱與目錄 */
h1.plain { font-size: 21pt; margin: 0 0 5mm; padding-bottom: 3mm; border-bottom: 3px solid #1f5fbf; color: #12305f; }
.flow { display: flex; align-items: stretch; gap: 2mm; margin: 4mm 0 6mm; break-inside: avoid; }
.flow .s { flex: 1; border: 1.5px solid #1f5fbf; border-radius: 2mm; padding: 2.5mm 2mm; text-align: center; background: #f4f8fd; font-size: 10pt; }
.flow .s b { display: block; color: #1f5fbf; font-size: 13pt; }
.flow .ar { align-self: center; color: #6a7688; font-size: 14pt; }
.toc { width: 100%; border: 0; margin-top: 2mm; break-inside: auto; }
.toc td { border: 0; padding: 1.6mm 0; font-size: 11.5pt; }
.toc td.dots { border-bottom: 1px dotted #8a96a8; width: auto; }
.toc td.pg { width: 12mm; text-align: right; font-weight: 700; }
.toc tr.ch td { font-weight: 700; font-size: 12.5pt; padding-top: 4mm; color: #12305f; }
.toc tr.sec td.t { padding-left: 8mm; }
.toc td.t { white-space: nowrap; padding-right: 2mm; }
.book .page { break-before: page; }
"""

def img(f, cap, cls=""):
    return '<figure><img class="%s" src="file://%s/圖/%s"><figcaption>%s</figcaption></figure>' % (cls, D, f, cap)

def tip(t, body, kind="tip"):
    return '<div class="box %s"><b class="t">%s</b>%s</div>' % (kind, t, body)

B = lambda t, c: '<span class="btn b-%s">%s</span>' % (c, t)
L = lambda c: '<span class="lamp" style="background:%s"></span>' % c

# ---------------------------------------------------------------- 內容（v4.3）
CH = []  # (編號, 標題, [(節id, 節標題)], html)

def chapter(no, title, secs, html):
    CH.append((no, title, secs, html))

chapter(1, "認識畫面", [("1-1", "畫面各區域"), ("1-2", "指示燈的意思"), ("1-3", "畫面太大或太小時")], f"""
<p class="lead">畫面最上方是狀態列，下面是五個主分頁：即時監控、AOI、資料管理、機台異常、設定。操作人員主要看「即時監控」「AOI」「機台異常」三頁，不用登入就能做日常操作。</p>
<h2 id="1-1">1-1　畫面各區域</h2>
{img("m_main.png", "圖 1-1　主畫面（紅色編號對照下表）")}
<table><tr><th>編號</th><th>名稱</th><th>用途</th></tr>
<tr><td class="n">1</td><td>機台連線</td><td>綠燈＝所有使用中的 PLC 都連上；紅燈＝有一台斷線，旁邊寫出是哪一台。<b>點一下燈</b>可看每台 PLC 的狀態（圖 1-2）。開程式會自動連線，不用按。</td></tr>
<tr><td class="n">2</td><td>AOI 狀態</td><td>相機（IV4）有沒有連上、照片有沒有在收（FTP 接收中）</td></tr>
<tr><td class="n">3</td><td>客戶 → 廠 → 版號</td><td>現在生產哪一張單。三個選單都可以打字搜尋（第 3 章）。採集中不能換。</td></tr>
<tr><td class="n">4</td><td>車速</td><td>設定車速（PLC）與當前車速（張/分）</td></tr>
<tr><td class="n">5</td><td>硬碟剩餘</td><td>存照片的硬碟還剩多少</td></tr>
<tr><td class="n">6</td><td>機台異常</td><td>平常灰色「無」；有異常變<b>紅色並寫幾筆</b>，點一下到「機台異常」頁（第 7 章）</td></tr>
<tr><td class="n">7</td><td>班別</td><td>現在是哪一班；時間到了還沒換班會<b>閃黃色</b>，點一下換班（第 8 章）</td></tr>
<tr><td class="n">8</td><td>主分頁</td><td>即時監控、AOI、資料管理、機台異常、設定</td></tr>
<tr><td class="n">9</td><td>子分頁</td><td>這一頁底下的小頁</td></tr>
<tr><td class="n">10、11</td><td>開始採集／停止採集</td><td>開始記錄車速和數據、停止並存檔（第 4 章）</td></tr></table>
{img("m_plcpop.png", "圖 1-2　點「機台連線」燈看每台 PLC：已連線、斷線（幾秒後重試）、不使用", "small")}
<h2 id="1-2">1-2　指示燈的意思</h2>
<table><tr><th style="width:34%">燈號</th><th>亮燈代表</th></tr>
<tr><td>{L("#16a34a")}機台連線</td><td>使用中的 PLC 全部連上（紅色＝有斷線）</td></tr>
<tr><td>{L("#f5c518")}觸發</td><td>每記一筆數據閃一下（軟體自己亮）</td></tr>
<tr><td>{L("#2563eb")}採集</td><td>正在記錄（按了開始採集）</td></tr>
<tr><td>{L("#dc2626")}異常</td><td>PLC 的異常燈亮</td></tr>
<tr><td>{L("#dc2626")}ALARM（AOI 頁）</td><td>AOI 有問題：連續 NG、NG 率太高、有紙「未檢查」</td></tr>
<tr><td>{L("#2563eb")}BUSY</td><td>相機正在判斷照片</td></tr>
<tr><td>{L("#f08c00")}前角NG、糊面NG、後角NG</td><td>那個位置判 NG</td></tr>
<tr><td>{L("#16a34a")}啟動</td><td>AOI 檢查中</td></tr></table>
<h2 id="1-3">1-3　畫面太大或太小時</h2>
<div class="side"><p>在畫面任何地方按<b>滑鼠右鍵</b>（觸控螢幕長按），選「自適應畫面大小」，整個畫面會縮到剛好一頁。再選一次取消。也可以放大、縮小或回到原始大小。</p>{img("m_ctx.png", "圖 1-3　右鍵選單", "full")}</div>
""")

chapter(2, "每天開工與收工", [("2-1", "開工"), ("2-2", "收工"), ("2-3", "要密碼時")], f"""
<p class="lead">照下面的順序做就好。開程式後 PLC 和相機會自動連線。</p>
<div class="flow"><div class="s"><b>1</b>開程式<br>看機台連線綠燈</div><div class="ar">→</div><div class="s"><b>2</b>選客戶、廠、版號</div><div class="ar">→</div><div class="s"><b>3</b>確認班別</div><div class="ar">→</div><div class="s"><b>4</b>開始採集<br>開始檢查</div><div class="ar">→</div><div class="s"><b>5</b>生產中<br>看照片、處理異常</div><div class="ar">→</div><div class="s"><b>6</b>停止檢查<br>停止採集</div></div>
<h2 id="2-1">2-1　開工</h2>
<ol><li>雙擊桌面「AOI生產優化系統」捷徑。</li>
<li>看左上角「機台連線」是<b>綠燈</b>、「AOI 已連線」。紅燈時點一下燈看是哪一台沒連上（見第 9 章）。</li>
<li>上方選<b>客戶 → 廠 → 版號</b>（第 3 章）。這個版號有「配方」時會跳出視窗問要不要套用，按 {B("套用配方","blue")}。</li>
<li>看右上「班別」是不是現在這一班。不是的話點一下換班（第 8 章）。</li>
<li>「即時監控」按 {B("開始採集","green")}；「AOI」按 {B("開始檢查","green")}，按鈕會變成亮綠色「● 檢查中」。</li></ol>
<h2 id="2-2">2-2　收工</h2>
<ol><li>「AOI」按 {B("停止檢查","red")}：這一批的照片資料夾結束，品質報告會自動產生。</li>
<li>「即時監控」按 {B("停止採集","red")}：記錄檔存檔。</li>
<li>要關電腦時按右上角「結束程式」（記錄中的檔案會自動存檔）。</li></ol>
{tip("換單時", "停止採集 → 換版號（會問要不要套用配方）→ 開始採集。AOI 檢查可以不用停。")}
<h2 id="2-3">2-3　要密碼時</h2>
<div class="side"><p>有些按鈕（例如紙張計數歸零、進入設定）會跳出登入視窗，輸入<b>帳號</b>和<b>密碼</b>。密碼旁的「顯示」可以看自己打了什麼。沒有權限請找主管。一段時間沒操作會自動登出。</p>{img("m_login.png", "圖 2-1　登入視窗", "full")}</div>
""")

chapter(3, "選客戶、廠、版號", [("3-1", "用選單選"), ("3-2", "新增客戶、廠、版號"), ("3-3", "配方")], f"""
<p class="lead">每張單都要選對「客戶 → 廠 → 版號」，記錄檔名、照片資料夾、報告都會用它；版號的紙幅也用來算「第幾捆第幾張」。</p>
<h2 id="3-1">3-1　用選單選</h2>
<div class="side"><p>點「客戶」→ 在搜尋框打字（例如打「大成」）→ 點選。廠會自動帶這個客戶最近用的廠；只有一個廠時直接帶入。再點「版號」，打版號的一部分（例如「2412」）就會列出符合的。沒打字時先列最近存入的 30 個，往下捲會載入更多。<br><b>採集中三個選單都不能點</b>，要先停止採集。</p>{img("m_combo.png", "圖 3-1　版號選單打「2412」", "full")}</div>
<h2 id="3-2">3-2　新增客戶、廠、版號</h2>
<div class="side"><p>按選單右邊的 {B("新增","blue")}，填客戶、廠、版號（客戶和廠可以選現有的或打新的），紙幅（送紙方向 mm）知道就填。下面會寫出「會存哪些新的」，按「儲存並選用」就換好了。</p>{img("m_add.png", "圖 3-2　新增視窗", "full")}</div>
<h2 id="3-3">3-3　配方</h2>
<p>主管可以替版號存「配方」（IV4 程式、判定界定值、設定車速、拍照時機）。選到有配方的版號時，會跳出「套用配方？」列出要改哪些，按 {B("套用配方","blue")} 會寫進相機和 PLC，寫完讀回核對，結果會列出來。有「失敗」的項目請通知主管。只想換版號不改設定，按「只換版號，不套用」。</p>
""")

chapter(4, "即時監控與數據記錄", [("4-1", "速度曲線圖"), ("4-2", "記錄檔案"), ("4-3", "事件紀錄")], f"""
<h2 id="4-1">4-1　速度曲線圖</h2>
{img("m_chart.png", "圖 4-1　速度曲線圖")}
<table><tr><th>編號</th><th>說明</th></tr>
<tr><td class="n">1</td><td>車速曲線。可以用滑鼠拖拉回看，按「回到最新」跳回現在</td></tr>
<tr><td class="n">2</td><td>目前車速（大字）、上次數值、誤差</td></tr>
<tr><td class="n">3</td><td>取樣週期：軟體每幾秒記一筆（設定裡改）</td></tr>
<tr><td class="n">4</td><td>即時數值：每個點位現在的值</td></tr>
<tr><td class="n">5、6</td><td>速度陣列：每一筆的時間與車速；可匯出 CSV</td></tr></table>
<p>按 {B("開始採集","green")} 會清掉上一次的曲線，開始記新的一筆筆數據；按 {B("停止採集","red")} 存檔，曲線保留在畫面上可以回看，下次按開始才清空。右上「切換單位」可以在線速度（m/min）和車速（張/分）之間切換。</p>
<h2 id="4-2">4-2　記錄檔案</h2>
{img("m_rec.png", "圖 4-2　記錄檔案：上面可以用客戶、廠、版號篩選；點「檢視」看內容，「另存新檔」存到隨身碟", "mid")}
<h2 id="4-3">4-3　事件紀錄</h2>
<p>程式做了什麼、哪台斷線、誰換班、哪張紙未檢查……都寫在這裡，新的在最上面。可以用日期、類別、文字搜尋，也能匯出 CSV。發生問題時先來這裡看。</p>
""")

chapter(5, "AOI 檢查", [("5-1", "AOI 首頁"), ("5-2", "數量統計"), ("5-3", "人工複判"), ("5-4", "NG 分析與瑕疵照片牆")], f"""
<p class="lead">相機每張紙拍前角、糊面、後角，軟體把照片照紙張分好，一張紙只要有一個位置 NG 就是 NG。</p>
<h2 id="5-1">5-1　AOI 首頁</h2>
{img("m_aoi.png", "圖 5-1　AOI 首頁")}
<table><tr><th>編號</th><th>說明</th></tr>
<tr><td class="n">1</td><td>最新照片。勾「自動跳到最新照片」會一直跟著最新的</td></tr>
<tr><td class="n">2</td><td>這張紙的所有照片（綠框 OK、紅框 NG），點一下看大圖</td></tr>
<tr><td class="n">3、4</td><td>上一張／下一張照片、上個／下個 NG；上方也有「上張 NG 紙／下張 NG 紙」</td></tr>
<tr><td class="n">5</td><td>照片容量：可用空間（設定上限和硬碟剩餘取小的）、還能拍幾張</td></tr>
<tr><td class="n">6</td><td>本張照片、本張紙的判定（OK 綠／NG 紅）</td></tr>
<tr><td class="n">7</td><td>人工複判（5-3）</td></tr>
<tr><td class="n">8</td><td>數量統計（5-2）</td></tr>
<tr><td class="n">9、10</td><td>開始檢查（檢查中亮綠色）、停止檢查（白底紅字）</td></tr>
<tr><td class="n">11</td><td>AOI 指示燈（1-2 節）</td></tr></table>
<h2 id="5-2">5-2　數量統計</h2>
<div class="side"><div style="flex:1"><table><tr><th>列</th><th>從什麼時候算</th></tr>
<tr><td>本批</td><td>按「開始檢查」歸零</td></tr><tr><td>本班</td><td>按「換班」那一刻開始</td></tr><tr><td>當日總計</td><td>每天 00:00 自動歸零</td></tr></table>
<table><tr><th>欄</th><th>意思</th></tr>
<tr><td>漏觸發</td><td>光電沒等到紙邊，<b>那張紙沒拍</b></td></tr>
<tr><td>未檢查</td><td>照片張數或順序不對，<b>不能確定是好的</b>，不算 OK，ALARM 燈會亮</td></tr></table></div>{img("m_counts.png", "圖 5-2　數量統計", "full")}</div>
{tip("漏觸發、未檢查一直增加時", "代表拍照有問題，這些紙沒有真的被檢查到。請通知主管（可能是光電髒了、紙屑、車速太快）。", "warn")}
<p>「紙張計數」是 PLC 數的紙張數，{B("歸零","red")} 要密碼並會先問一次。</p>
<h2 id="5-3">5-3　人工複判</h2>
<p>看照片覺得相機判錯時，按「判為 OK」或「判為 NG」，數量和 NG 率會馬上重算，並記下誰在什麼時間改的。按「還原 IV4 判定」改回相機的判定。只能改這一批的紙。</p>
<h2 id="5-4">5-4　NG 分析與瑕疵照片牆</h2>
<p><b>NG 分析</b>列出每張 NG 紙當下的車速與各點位數據，按「看照片」跳回 AOI 首頁看那張紙。可以匯出 CSV。</p>
{img("m_wall.png", "圖 5-3　瑕疵照片牆：1 位置篩選（全部／前角／糊面／後角）、2 本批或當日、3 點照片跳到那張紙", "mid")}
""")

chapter(6, "剔除與捆數", [("6-1", "第幾捆第幾張"), ("6-2", "警報與復歸")], f"""
{img("m_reject.png", "圖 6-1　剔除與警報頁", "mid")}
<h2 id="6-1">6-1　第幾捆第幾張</h2>
<p>捆數和張數是從<b>糊箱機</b>讀來的（1）。AOI 判 NG 的紙要經過一段皮帶才到糊箱機，軟體已經自動扣掉路上的張數，所以會直接告訴你「<b>第 37 捆的第 23 張</b>可能有問題」（2）。照這個到那一捆數第幾張抽出來看。</p>
<p>下面的表（4）是最近完成的捆：「有問題的張」就是捆裡的第幾張（從 1 算起）；黃底是按了強制排出、張數比較少的捆。糊箱機的總捆數歸零時（換單、換班、誤按），會另開新的一批。</p>
<h2 id="6-2">6-2　警報與復歸</h2>
<p>連續 NG 太多張、或最近 N 張 NG 率太高，會亮 ALARM 燈、可能要求停機。檢查並排除原因後，按 {B("警報復歸","orange")}（3）。</p>
""")

chapter(7, "機台異常與停機", [("7-1", "機台異常頁"), ("7-2", "停機原因")], f"""
{img("m_alarm.png", "圖 7-1　機台異常頁")}
<h2 id="7-1">7-1　機台異常頁</h2>
<p>頂部「機台異常」變紅時點它，或點主分頁「機台異常」。</p>
<ol><li><b>目前異常</b>：哪台機台、什麼異常、<b>處理方式</b>、發生多久。紅底＝停機等級，黃底＝警告。</li>
<li>照「處理方式」排除後，按 {B("異常復歸","orange")}：會同時送給 AOI（和設定好的印刷機、糊箱機）。PLC 那邊的異常點變 OFF，這筆就自動移到歷史。</li>
<li><b>異常歷史</b>：今天發生過的，可以依機台、停機原因篩選、匯出 CSV。</li>
<li><b>本班停機原因</b>：這一班停了多久、為什麼。</li></ol>
<h2 id="7-2">7-2　停機原因</h2>
<div class="side"><p>車速為 0 超過設定秒數就算停機。當下如果有「停機」等級的機台異常，原因會<b>自動帶入</b>，不用選。沒有的話會跳出這個視窗，<b>點一個原因</b>就好。忙的時候可以按「稍後再填」，主管之後可以補。原因會用在班別統計和 OEE。</p>{img("m_dt.png", "圖 7-2　停機原因視窗", "full")}</div>
""")

chapter(8, "換班與班別統計", [("8-1", "換班"), ("8-2", "班別統計與 OEE")], f"""
<h2 id="8-1">8-1　換班</h2>
<div class="side"><p>接班時點右上「班別」→ 預設選好照時間該接的班 → 按 {B("確認換班","blue")}。上一班的數字會存起來，本班從 0 開始算。<br>時間到了還沒換班，「班別」會<b>閃黃色</b>提醒（不會擋任何操作）。選了跟時間不符的班會問一次，可以選「仍用這一班」。</p>{img("m_shift.png", "圖 8-1　換班視窗", "full")}</div>
<h2 id="8-2">8-2　班別統計與 OEE</h2>
{img("m_oee.png", "圖 8-2　即時監控 › 班別統計／OEE")}
<p>1 今天各班的張數、NG、未檢查、停機分鐘、OEE；2 本班 OEE ＝ 稼動率 × 性能 × 良率；3 本班時間分配（運轉、停機、計畫停機）；4 最近 7 天。</p>
""")

chapter(9, "發生問題時", [("9-1", "常見狀況"), ("9-2", "手機與人機")], f"""
<h2 id="9-1">9-1　常見狀況</h2>
<table><tr><th style="width:30%">看到什麼</th><th>怎麼辦</th></tr>
<tr><td>機台連線紅燈「斷線：糊箱機」</td><td>點燈看是哪台、幾秒後重試。軟體會自己一直重試（5、10、30、60 秒），不用一直按。很久都連不上：檢查那台的網路線、電源；通知主管。</td></tr>
<tr><td>AOI 離線</td><td>檢查相機電源和網路線，按 AOI 狀態旁的「連線」。</td></tr>
<tr><td>照片沒有進來</td><td>看「AOI 狀態」是不是「FTP 接收中」、相機有沒有在拍（BUSY 燈會閃）、有沒有按「開始檢查」。</td></tr>
<tr><td>未檢查、漏觸發一直增加</td><td>光電或相機拍照有問題，這些紙沒檢查到。通知主管。</td></tr>
<tr><td>硬碟剩餘很少</td><td>通知主管清理或換硬碟；設定好時會自動刪最舊的照片資料夾。</td></tr>
<tr><td>選單不能點（灰色）</td><td>採集中不能換客戶、廠、版號，先停止採集。</td></tr>
<tr><td>班別一直閃黃</td><td>點「班別」換成現在這一班。</td></tr>
<tr><td>跳出「停機中，請選擇原因」</td><td>點一個原因；忙的話按「稍後再填」。</td></tr>
<tr><td>畫面卡住、數字不動</td><td>先看「機台連線」；按 F5 重新整理畫面；還是不行就結束程式再開。</td></tr></table>
{tip("回報問題時", "請把畫面最上方的版本號（例如 v4.3.0）一起拍進去，並說明發生的時間。事件紀錄頁可以匯出 CSV 給祥展自動化。")}
<h2 id="9-2">9-2　手機與人機</h2>
<div class="side"><p>同一個網路的手機或人機（威綸 cMT），用瀏覽器打開主管給的網址，用帳號密碼登入，就可以看即時監控、AOI、機台異常。網頁預設<b>只能看</b>，不能按按鈕；設定只能在工業電腦上改。</p>{img("m_phone.png", "圖 9-1　手機畫面", "tiny")}</div>
""")

# ---------------------------------------------------------------- 組合
def toc_html(pages):
    rows = []
    for no, title, secs, _ in CH:
        rows.append('<tr class="ch"><td class="t">第 %d 章　%s</td><td class="dots"></td><td class="pg">%s</td></tr>' % (no, title, pages.get("ch%d" % no, "")))
        for sid, st in secs:
            rows.append('<tr class="sec"><td class="t">%s　%s</td><td class="dots"></td><td class="pg">%s</td></tr>' % (sid, st, pages.get(sid, "")))
    return '<table class="toc">%s</table>' % "".join(rows)

OUTLINE = f"""
<h1 class="plain">大綱</h1>
<p class="lead">本手冊說明「AOI生產優化系統」v4.3 的日常操作，給現場操作人員使用。系統做三件事：</p>
<ul><li><b>數據記錄</b>：軟體自己每隔一段時間記一筆車速和 PLC 數據，畫成曲線，存成 Excel 可開的 CSV 檔。</li>
<li><b>AOI 檢查</b>：接收相機拍的照片，依紙張判定 OK／NG，告訴你 NG 的紙在<b>第幾捆第幾張</b>。</li>
<li><b>生產管理</b>：機台異常、停機原因、班別統計和 OEE。</li></ul>
<h2>每天的操作流程</h2>
<div class="flow"><div class="s"><b>1</b>開程式<br>自動連線</div><div class="ar">→</div><div class="s"><b>2</b>選客戶<br>廠、版號</div><div class="ar">→</div><div class="s"><b>3</b>確認班別</div><div class="ar">→</div><div class="s"><b>4</b>開始採集<br>開始檢查</div><div class="ar">→</div><div class="s"><b>5</b>生產中</div><div class="ar">→</div><div class="s"><b>6</b>停止檢查<br>停止採集</div></div>
<h2>各章內容</h2>
<table><tr><th style="width:32%">章節</th><th>內容</th></tr>
<tr><td>第 1 章　認識畫面</td><td>畫面各區域、指示燈、畫面太大太小</td></tr>
<tr><td>第 2 章　每天開工與收工</td><td>開工、收工、換單、要密碼時</td></tr>
<tr><td>第 3 章　選客戶、廠、版號</td><td>打字搜尋、新增、配方</td></tr>
<tr><td>第 4 章　即時監控與數據記錄</td><td>曲線、記錄檔、事件紀錄</td></tr>
<tr><td>第 5 章　AOI 檢查</td><td>看照片、數量、漏觸發與未檢查、人工複判、照片牆</td></tr>
<tr><td>第 6 章　剔除與捆數</td><td>第幾捆第幾張、警報復歸</td></tr>
<tr><td>第 7 章　機台異常與停機</td><td>異常頁、異常復歸、停機原因</td></tr>
<tr><td>第 8 章　換班與班別統計</td><td>換班、OEE</td></tr>
<tr><td>第 9 章　發生問題時</td><td>常見狀況、手機與人機</td></tr></table>
{tip("設定請交給管理人員", "「設定」分頁和 AOI 的「相機設定」會影響記錄與判定，操作人員請勿修改。有問題請通知主管或祥展自動化。", "warn")}
"""

def body_html(pages):
    parts = [OUTLINE, '<div class="page"><h1 class="plain" id="toc">目錄</h1>%s</div>' % toc_html(pages)]
    for no, title, secs, html in CH:
        parts.append('<h1 class="ch" id="ch%d"><span class="no">第 %d 章</span>%s</h1>%s' % (no, no, title, html))
    return '<!doctype html><html><head><meta charset="utf-8"><style>%s</style></head><body class="book">%s</body></html>' % (CSS, "".join(parts))

COVER = f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="cover"><img class="logo" src="file://{D}/logo.png">
<div class="mid"><h1>AOI生產優化系統</h1><div class="sub">操作手冊（操作人員版）</div><div class="ver">版本 {VER}　·　{DATE}</div></div>
<div class="foot"><span><b>祥展自動化</b>　SIONG TECH AUTOMATION</span><span>AOI生產優化系統 {VER}</span></div></div></body></html>"""

FOOT = '<div style="width:100%;font-size:8pt;color:#6a7688;padding:0 17mm;display:flex;justify-content:space-between;font-family:Noto Sans CJK TC"><span>AOI生產優化系統 操作手冊（操作人員版）' + VER + '</span><span>第 <span class="pageNumber"></span> 頁</span></div>'

def render(html, out, footer):
    p = os.path.join(D, "_tmp.html")
    open(p, "w", encoding="utf-8").write(html)
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--no-sandbox"])
        pg = b.new_page()
        pg.goto("file://" + p)
        pg.wait_for_load_state("networkidle")
        kw = dict(path=out, format="A4", print_background=True, prefer_css_page_size=True)
        if footer:
            kw.update(display_header_footer=True, header_template="<div></div>", footer_template=FOOT)
        pg.pdf(**kw)
        b.close()

def find_pages(pdf):
    r = PdfReader(pdf)
    texts = [re.sub(r"\s+", "", unicodedata.normalize("NFKC", p.extract_text() or "")) for p in r.pages]
    out = {}
    keys = [re.sub(r"\s+", "", "第%d章%s" % (no, title)) for no, title, _, _ in CH]
    tocp = [i for i, t in enumerate(texts) if t.startswith("目錄") or t.startswith("大綱") or sum(1 for k in keys if re.search(re.escape(k) + r"\d", t)) >= 2]
    start = (max(tocp) + 1) if tocp else 2
    for no, title, secs, _ in CH:
        key = re.sub(r"\s+", "", "第%d章%s" % (no, title))
        for i, t in enumerate(texts):
            if i >= start and key in t:
                out["ch%d" % no] = i + 1
                start = i
                break
        for sid, st in secs:
            k = re.sub(r"\s+", "", unicodedata.normalize("NFKC", "%s%s" % (sid, st)))
            for i in range(start, len(texts)):
                if k in texts[i]:
                    out[sid] = i + 1
                    break
    return out, len(r.pages)

if __name__ == "__main__":
    body = os.path.join(D, "_body.pdf")
    pages = {}
    for _ in range(3):
        render(body_html(pages), body, True)
        newp, n = find_pages(body)
        if newp == pages:
            break
        pages = newp
    render(COVER, os.path.join(D, "_cover.pdf"), False)
    w = PdfWriter()
    for f in ("_cover.pdf", "_body.pdf"):
        for p in PdfReader(os.path.join(D, f)).pages:
            w.add_page(p)
    w.add_metadata({"/Title": "AOI生產優化系統 操作手冊（操作人員版）" + VER, "/Author": "祥展自動化 SIONG TECH AUTOMATION"})
    out = os.path.join(D, "AOI生產優化系統 操作手冊 操作人員版 " + VER + ".pdf")
    w.write(out)
    print(json.dumps(pages, ensure_ascii=False), n + 1, out)
