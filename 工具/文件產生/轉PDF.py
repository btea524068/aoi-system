# -*- coding: utf-8 -*-
import os,sys
from playwright.sync_api import sync_playwright
T="/home/claude/w/pkg448/AOI生產優化系統_v4.4.8"
new='''v4.4.8（2026-12-31）
  依 243 項功能清單重新完整測試，找到並修正下面這些錯誤（v4.4.7 和更早的版本都有）。每一項都有測試證據，見「完整測試報告」。
  修正：照片和判定
  - 照片對到別張紙，而且沒有任何提示：糊面較長（約 600 mm 以上），或車速快、IV4 判定較慢時會發生。
    以前把「判定還沒回來」當成「漏觸發」一直重新對位。改成看紙和紙中間的空檔來確認對位。
  - 人工複判「判為 OK／判為 NG／還原」按了沒有作用。
  - 改判成 OK 的紙，換批後又算回 NG；本班、當日張數沒有跟著改。
  - 沒有紙在跑時收到的 NG 照片會不見，改放「_IV4其他檔案\\對不到紙」。
  - 容量滿時照資料夾名稱刪，會刪到新的。改成照日期刪最舊的。
  修正：紀錄和報告
  - 停止檢查後 5 秒內開下一批，上一批報告的張數變 0。
  - 停機中關程式，那一筆停機紀錄不見；重開程式後，本月停機清單是空的。
  - 停機開始的前 60 秒沒算進班別和 OEE；事後補「計畫停機」原因時算錯。
  - 採集中切換分頁，速度陣列和曲線會多出重複的點、漏掉後面的點，匯出的速度陣列也跟著錯（記錄檔本身沒有錯）。
  - AOI 和糊箱機用同一個軟元件號碼（例如都是 D500）時，被當成同一點。
  修正：設定和操作
  - 同一分鐘內備份再還原，會蓋掉原來的備份；還原「帳號與權限」沒有生效。
  - 沒勾「自動連線」的 PLC，按「連線」也連不上。
  - 配方的界定值、基準文字按「刪除」沒有作用；含紙長的舊配方，在開了拍照時機配方時套用會出錯。
  - 密碼有中文時登不進去；調整帳戶順序後，已登入的人可能變成別人的權限。
  - 在公共頁的停機、剔除、報告、通知這幾張卡片改欄位，還沒按儲存就顯示「設定已儲存」。
  - 版號搜尋找不到備註的字。
  - IV4 切換程式後馬上改名稱，會記到上一個程式。
  - 照片牆在跑車中按「下一頁」有時會跳回第 1 頁；資料管理「全選」後不能全部取消。
  - 照片是 .png 時，「只看 NG」和「匯出本批 NG 照片」會把 OK 的也算進去。
  - 換設定分頁時停在上一頁捲到的位置，設定頁尾還有一大段空白，看起來像沒有內容。改成每次從最上面開始。
  - 1366 寬的螢幕：訂單管理、PLC 清單、權限表右邊的按鈕被切到要往右捲。改排版，不用捲就看得完。
  - 資料管理左邊的資料夾清單超出卡片，長的資料夾名稱被切。
  要知道的事
  - 真的漏觸發時，大約 10 張內會抓到並寫事件，抓到之前的約 10 張照片可能對錯張。
  - 剛好少掉一整張紙的觸發，跑車中看不出來；按「停止檢查」並停 2 秒時會核對並提醒。
  - 機台已經在跑才開程式，而且糊面很長時，會先判「未檢查」並提示：按「停止檢查」，停 2 秒再「開始檢查」。
  設定檔不用改，PLC 程式沒有改，同 v4.4.2。

'''
p=T+"/更新紀錄.txt"; s=open(p,encoding="utf-8-sig").read()
if "v4.4.8（" not in s:
    s=s.replace("v4.4.7（2026-12-23）",new+"v4.4.7（2026-12-23）",1); open(p,"w",encoding="utf-8-sig",newline="").write(s.replace("\r\n","\n").replace("\n","\r\n"))
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"]); g=b.new_page()
    for n in ("IV4 相機設定","PLC 修改說明","快速設定","軟體設定"):
        h=T+"/說明文件/%s v4.4.8.html"%n; g.goto("file://"+h); g.wait_for_timeout(500); g.pdf(path=h[:-5]+".pdf",format="A4",print_background=True,prefer_css_page_size=True,display_header_footer=True,header_template="<div></div>",footer_template='<div style="width:100%%;font-size:8pt;color:#6a7688;padding:0 15mm;display:flex;justify-content:space-between"><span>AOI生產優化系統 v4.4.8　%s</span><span>第 <span class="pageNumber"></span> / <span class="totalPages"></span> 頁</span></div>'%n)
