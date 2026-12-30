# -*- coding: utf-8 -*-
"""《PLC 修改說明》內容（給 產生設定說明.py 用）"""
import glob, os, html

A = "《FX5 用戶手冊(應用篇)》PDF"
I = "《FX5 程式設計手冊(指令篇)》PDF"


def body(G, mark, fig, step, todo, SRC):
    here = os.path.dirname(os.path.abspath(__file__))
    fs = sorted(glob.glob(os.path.join(here, "..", "PLC", "[1-6]_*.txt")))
    s = []
    s.append("<h1>PLC 修改說明（AOI FX5U）</h1><div class=\"meta\">AOI生產優化系統 %s　·　用你原本的程式改　·　程式檔：PLC 資料夾，一個程式一個檔</div>" % G.VER)
    s.append(G.BOX("bad", "先講清楚", "<ul><li><b>還沒上機。</b>已在 GX Works3 編譯、灌進空的 FX5U（什麼都沒接，最大掃描 0.691 ms）。我另外寫了一個模擬器直接執行這份 ST 檔：30～400 張/分、變速、停車再起動、糊面 60～900 mm、"
                   "紙屑、同一張紙再亮一次，都有拍滿，位置也對。</li><li>改之前先把原本的 GX Works3 專案另存一份。</li></ul>"))
    s.append('<h2>為什麼第一張會跟著車速偏</h2><table><tr><th style="width:34%">原本</th><th>問題</th><th>現在</th></tr>'
             '<tr><td>掃描裡比較 <code>EabBeltNowSeat &gt;= …</code> 才 ON Y0</td><td>要等掃到那一行才拍。400 張/分每 1 ms 走 6.35 mm；掃描約 0.7 ms 時差 4～5 mm（影響小）</td>'
             '<td>DHSCS／DHSCR：計數一到就直接 ON／OFF Y0，跟掃描無關 ' + G.R(I + " 1044、1046") + '</td></tr>'
             '<tr><td>下一張 ＝ 拍的當下位置＋間距（<code>rNextFilmSeat</code>）</td><td>第一張偏了，後面每一張都跟著偏，愈偏愈多</td><td>每一張都從紙邊算：前角＋間距×1、×2、×3…，不會累積</td></tr>'
             '<tr><td>等 BUSY OFF 才拍</td><td><b>可能主因：</b>IV4 忙多久就晚多久（14 ms 約 89 mm），或整張漏掉</td><td>不看 BUSY；IV4 要開後台拍攝</td></tr>'
             '<tr><td>沒有補償</td><td><b>可能主因：</b>光電反應時間出廠 10 ms，400 張/分約 64 mm，車愈快偏愈多</td><td>光電改 1.5 ms（第 1 步），剩下的用「車速 × 補償時間」提早拍（D408）</td></tr>'
             '<tr><td>掃描裡抓 X5 下降沿算糊面長度</td><td>長度差一個掃描，後角就偏</td><td>I5 裡抓下降沿；後角 ＝ 相機距離＋這張量到的糊面長度</td></tr></table>')
    s.append(step(1, "X5 中斷改成上升沿＋下降沿", "GX Works3：參數 → 模組參數 → 高速 I/O → 輸入功能 → 通用／中斷／脈衝捕捉",
        fig("圖/plc2.png", "手冊上的設定畫面（" + A + " 316）") +
        todo([("1", "X5：<b>中斷(上升沿+下降沿)</b>（現在是上升沿）。MAIN1 的中斷 I5 不用改"), ("2", "X5 輸入響應時間維持 50 µs"),
              ("3", "光電 LR-ZB250 的反應時間選 <b>1.5 ms</b>（hSP）。出廠 10 ms 在 400 張/分等於晚 64 mm" + G.R("《LR-ZB250 說明書》PDF 1、3"))]) , A + " 316"))
    s.append(step(2, "加全域標籤", "Global_EAB、Global",
        '<table><tr><th>軟元件</th><th>標籤</th><th>內容</th><th>誰寫</th></tr>'
        '<tr><td>D400</td><td>EabSenAndCamera</td><td>光電到相機 mm（<b>原本就有</b>）</td><td>人機／軟體</td></tr><tr><td>D402</td><td>EabCameraSize</td><td>拍攝間距 mm（<b>原本就有</b>）</td><td>人機／軟體</td></tr>'
        '<tr><td>D408</td><td>EabCompMs</td><td>車速補償時間 ms</td><td>軟體</td></tr><tr><td>D410</td><td>EabGlueMinOn</td><td>光電最短 ON mm</td><td>軟體</td></tr>'
        '<tr><td>D412</td><td>EabGlueTol</td><td>糊面長度容許誤差 mm</td><td>軟體</td></tr><tr><td>D414</td><td>EabTrgWidth</td><td>觸發寬度 mm</td><td>軟體</td></tr>'
        '<tr><td>D416</td><td>EabGlueSet</td><td>糊面長度基準 mm（光電學好後軟體自動寫；0＝還在學，先不判）</td><td>軟體</td></tr><tr><td>D418</td><td>EabPitchLearn</td><td>學到的紙距 mm</td><td>PLC</td></tr><tr><td>D420</td><td>EabLsGain</td><td>線速度校正係數。<b>灌完先寫 1.0</b>，0 的話線速度會一直是 0</td><td>軟體</td></tr>'
        '<tr><td>D1100</td><td>EabRecCnt</td><td>已寫紀錄筆數</td><td>PLC</td></tr><tr><td>D1101</td><td>EabTrgCnt</td><td>累計拍照次數</td><td>PLC</td></tr>'
        '<tr><td>D1103</td><td>EabNoiseCnt</td><td>紙屑次數</td><td>PLC</td></tr><tr><td>D1104</td><td>EabLostCnt</td><td>來不及拍的張數</td><td>PLC</td></tr>'
        '<tr><td>D1108～D1111</td><td>EabRecNo…Flag</td><td>最新一張：紙號、第一張照片序號、拍幾張、旗標（1 太長、2 太短、4 有少拍）</td><td>PLC</td></tr>'
        '<tr><td>D1112～D1235</td><td>—</td><td>前 31 張（同樣 4 個字一筆，BMOV 往後移）' + G.R(I + " 398") + '</td><td>PLC</td></tr></table>'
        '<p>紀錄放 D1100 是因為 <b>D1000 已經是你的 EabAOICheck</b>。完整清單：<code>1_全域標籤_Global_EAB.txt</code>、<code>2_全域標籤_Global.txt</code>，欄位用 Tab 分開。D404、D406（提早量）不再使用。</p>', "你給的標籤表"))
    s.append(step(3, "換程式", "PLC 資料夾，檔名就是程式名稱",
        todo([("3_程式_BeltSeat", "<b>BeltSeat</b>：設定值換成計數、學紙距、寫紀錄"),
              ("4_程式_AoiFilmingTrg", "<b>AoiFilmingTrg</b>：算位置，16 組 DHSCS／DHSCR。執行順序要在 BeltSeat 後面"), ("5_程式_EncOrigin", "<b>EncOrigin</b>（I5）：上升沿歸零；下降沿量糊面長度、太短就當紙屑"),
              ("6_程式_BeltNowSeat", "<b>BeltNowSeat</b>（FB）：線速度乘校正係數"),
              ("—", "Alarm 不用改"),
              ("—", "拿掉 <b>CheckNg</b>、LsSpeed 的 Save／Catch。人機上的 EabTotalOkCnt 這些計數就不會再動，改看軟體")]) +
        G.BOX("warn", "Y0 只能給 DHSCS／DHSCR 用", "其他地方不要再寫 opAOICamraTrg。DHSCS＋DHSCR 最多同時 32 個，這裡剛好用滿，不能再加 " + G.R(A + " 289") +
              "。32 個需要 CPU 韌體 1.015 以上 " + G.R(A + " 938") + "；你有用數據記錄功能，那個要 1.040 以上，所以應該沒問題，上機前還是看一下韌體版本。"), I + " 1043～1046"))
    s.append(step(4, "上機驗證（照順序）", "現場",
        todo([("1", "IV4 先不接，手轉計長輪讓紙過光電：D1100 每張 +1、D1110＝這張拍幾張、Y0 燈閃一樣的次數。糊面 350、間距 75 是 6 次"),
              ("2", "SM4982 要一直是 OFF（ON＝比較指令超過數量）" + G.R(A + " 272")), ("3", "拿 3 mm 紙片晃光電：D1103 加 1，D1100 不加"),
              ("4", "接 IV4 跑慢車，看前角位置；不在中間就改 D400"), ("5", "<b>調補償時間：</b>慢車、快車各拍一次前角，量兩張照片裡角落差幾 mm。補償時間要加 ＝ 差的 mm ÷（快車 − 慢車的 m/min）× 60。快車時角落往前跑（拍晚了）就加，相反就減"),
              ("6", "慢慢加到 400 張/分，看軟體的「未檢查」有沒有增加")]) +
        G.BOX("tip", "已知的限制", "<ul><li>剛啟動、糊面長度又沒設定時，第一張只拍前角和後角，會判「未檢查」，第二張開始正常。</li>"
              "<li>車速每 1 秒更新一次（CH2 設定），急加減速時補償會慢 1 秒：約 20 張內從 60 拉到 400 張/分，模擬最多偏 5.5 mm；急停再起動最多偏 16 mm。穩定車速在 0.5 mm 內。</li>"
              "<li>糊面大於約 1160 mm（間距 75 時）拍照點不夠，會標「有少拍」。</li></ul>"), "模擬結果"))
    s.append(step(5, "線速度校正（已改成乘係數）", "BeltNowSeat 的「通道二讀目前速度」",
        "<p>舊寫法把校正值寫進 <code>SD4538</code>，但它是 PLC 每次測定都會重寫的<b>量測結果</b> " + G.R(A + " 277") + "，所以沒有作用。現在 SD4538 只讀，讀出來再乘 <code>EabLsGain</code>：車速即時、停車就是 0。</p>"
        "<p>測試：停車約 2 秒 EabNowLs 要是 0；等速轉，係數 1.0 改 2.0，EabNowLs 要變 2 倍，測完改回 1.0。</p>", A + " 277"))
    for f in fs:
        s.append("<h2 style=\"break-before:page\">附錄　%s</h2><pre style=\"font-size:7.6pt;break-inside:auto\">%s</pre>" % (os.path.basename(f)[:-4], html.escape(open(f, encoding="utf-8-sig").read())))
    return "".join(s)
