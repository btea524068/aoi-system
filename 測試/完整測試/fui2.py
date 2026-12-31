# -*- coding: utf-8 -*-
"""畫面出錯測試：每一頁的每個按鈕，在「連不到程式」「伺服器回錯誤」「回空資料」三種情況各按一次。
要求：不能有 JS 錯誤、不能沒反應（有送出要求就一定要看得到訊息）。送出的要求都在瀏覽器端攔下，不會改到資料。"""
import os, sys
os.environ["ONLY"] = "無"; os.environ["UTAG"] = "2" + os.environ.get("UT", "")
MSG = {"abort": "程式沒有回應", "error": "測試用錯誤", "empty": ""}
BTN = """()=>{const c={};document.querySelectorAll("[data-t2]").forEach(e=>delete e.dataset.t2);return [...document.querySelectorAll('main button, main [data-open], .top button, .foot button, #setFoot button, main a[href="#"], main [data-ph], main tr[data-id]')].filter(e=>e.offsetParent&&!e.disabled&&!e.closest('#tabs,.pills')).map(e=>{const k=(e.id?'#'+e.id:([...e.attributes].filter(a=>a.name.startsWith('data-')&&a.name!=='data-t2').map(a=>a.name+'='+a.value).join(' ')||e.textContent.trim()||e.className).slice(0,60)),n=(c[k]=(c[k]||0)+1);return e.dataset.t2=k+(n>1?' ('+n+')':'')})}"""
def u_err(br, u0):
    global SUBS
    from playwright.sync_api import Error as PE
    for mode in [x for x in ("abort", "error", "empty") if x in os.environ.get("MODES", "abort,error,empty")]:
        u = UI(br); u.login("siong", VPW()); p = u.p; st = {"on": False, "n": []}
        def hook(r):
            path = r.request.url.split(str(E.port), 1)[-1].split("?")[0]
            if not st["on"] or path in ("/api/state", "/api/me") or not path.startswith("/api/"): return r.continue_()
            if not (path == "/api/iv4/cmd" and '"scan"' in (r.request.post_data or "") and st.get("btn") not in ("#btnCamScan", "#btnCamReload", "#btnToolsRead")): st["n"].append(r.request.method + " " + path)      # 相機頁背景自動重讀工具不算
            if mode == "abort": return r.abort()
            r.fulfill(status=500 if mode == "error" and r.request.method == "GET" else 200, content_type="application/json", body=('{"error":"測試用錯誤"}' if r.request.method == "GET" else '{"ok":false,"error":"測試用錯誤","errors":["測試用錯誤"]}') if mode == "error" else "{}")
        p.route("**/*", hook); pages = p.evaluate("[...document.querySelectorAll('#tabs a')].flatMap(a=>{const s=[...document.querySelectorAll('#sub-'+a.dataset.tab+' .pills a')];return s.length?s.map(x=>[a.dataset.tab,x.dataset.sub]):[[a.dataset.tab,null]]})"); n0 = len(ERR); fake = {}; silent = {}; tot = pressed = 0; miss = []
        for tab, sub in pages:
            st["on"] = False; e0 = len(ERR); u.reload()
            try: u.go(tab, sub, 700)
            except PE as x: ck("T01", "%s：%s／%s 開得起來" % (mode, tab, sub), False, str(x)[:200]); continue
            names = p.evaluate(BTN); st["on"] = True
            for i, nm in enumerate(names):
                if nm in ("#btnQuit",): continue
                p.evaluate("()=>{const t=document.getElementById('toast');t.textContent='';t.hidden=true;window.__t=[];if(window.__o)window.__o.disconnect();window.__o=new MutationObserver(()=>window.__t.push(t.textContent));window.__o.observe(t,{childList:true})}"); st["n"].clear(); st["btn"] = nm; tot += 1
                click = lambda: p.evaluate(BTN) and p.evaluate("k=>{const e=[...document.querySelectorAll('[data-t2]')].find(x=>x.dataset.t2===k);if(!e||!e.offsetParent||e.disabled)return false;e.click();return true}", nm)
                if not click():      # 上一顆把畫面帶走了：回到這一頁再按
                    st["on"] = False; u.reload(); u.go(tab, sub, 700); st["on"] = True
                    if not click(): miss.append("%s／%s %s" % (tab, sub, nm)); continue
                pressed += 1
                u.wait(110)
                for _ in range(3):      # 視窗裡的「確定」也按下去
                    if not p.evaluate("""()=>{const m=document.getElementById('modal');if(m.hidden)return false;for(const x of m.querySelectorAll('#modalBody input,#modalBody textarea')){if(!x.offsetParent)continue;if(x.type==='checkbox'||x.type==='radio'||x.type==='file'){continue}if(!x.value){x.value=x.type==='password'?'abcd1234':x.type==='number'?'5':'測試1';x.dispatchEvent(new Event('input',{bubbles:true}));x.dispatchEvent(new Event('change',{bubbles:true}))}}
const b=[...m.querySelectorAll('#modalBtns button')].filter(x=>!x.disabled&&!/取消|關閉/.test(x.textContent));if(!b.length)return false;b[b.length-1].click();return true}"""): break
                    u.wait(110)
                if st["n"] and mode != "empty" and MSG[mode] not in p.evaluate("(window.__t||[]).join('｜')+document.body.innerText"):
                    u.wait(300)
                    if MSG[mode] not in p.evaluate("(window.__t||[]).join('｜')+document.body.innerText"): silent["%s／%s %s" % (tab, sub, nm)] = sorted(set(st["n"]))
                if mode != "empty" and st["n"]:
                    good = [x for x in p.evaluate("window.__t||[]") if x.startswith("已") and "還沒" not in x]
                    if good: fake["%s／%s %s" % (tab, sub, nm)] = (good, sorted(set(st["n"])))
                p.evaluate("()=>{const m=document.getElementById('modal');if(!m.hidden){const b=[...m.querySelectorAll('#modalBtns button')].filter(x=>/取消|關閉/.test(x.textContent))[0];b?b.click():m.hidden=true}document.querySelectorAll('.imgbox,#cbPop,#ctx').forEach(e=>e.hidden=true)}")
            ck("T01", "%s：%s／%s 每個按鈕按過，沒有 JS 錯誤" % ({"abort": "連不到程式", "error": "伺服器回錯", "empty": "回空資料"}[mode], tab, sub or "-"), len(ERR) == e0, ERR[e0:e0 + 3] or "%d 個按鈕" % len(names))
        json.dump(silent, open(os.path.join(OUT, "沒反應_%s.json" % mode), "w"), ensure_ascii=False)
        st["on"] = False; ck("T01", "%s：按了沒反應的按鈕（有送出要求，畫面卻沒有訊息）" % {"abort": "連不到程式", "error": "伺服器回錯", "empty": "回空資料"}[mode], not silent, silent or "真的按到 %d 次" % pressed); ck("T01", "%s：列出來的按鈕全部真的按到" % mode, not miss and pressed == tot, (pressed, tot, miss[:20])); ck("T01", "%s：失敗的時候沒有冒出成功訊息" % mode, not fake, fake); json.dump(fake, open(os.path.join(OUT, "假成功_%s.json" % mode), "w"), ensure_ascii=False); print(mode, pressed, tot, len(miss)); u.cov(); u.ctx.close()
EXTRA_UI = (u_err,)
__file__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fui.py")
exec(compile(open(__file__, encoding="utf-8").read(), __file__, "exec"))
