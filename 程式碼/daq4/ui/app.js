/* AOI生產優化系統 畫面程式 */
(function () {
  'use strict';
  var $ = function (s) { return document.querySelector(s); };
  var $$ = function (s) { return Array.prototype.slice.call(document.querySelectorAll(s)); };
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };

  var S = {
    role: 'none', tab: 'mon', sub: { mon: 'chart', aoi: 'home', files: 'rec', alarm: 'main', set: 'pub' }, since: 0, sess: '', points: [], tagsVersion: -1, tags: [],
    left: null, maxLeft: 0, dt: 1, last: null, files: [], viewName: null, recSig: '',
    cfg: null, form: null, editTag: -1, editMap: -1, typeLabels: {}, typeOrder: [], wordTypes: [], ioItems: [],
    logOpen: true, timer: null,
    pin: null, phIdx: 0, sheetKey: '', ngFolder: '', camTools: [], camLoaded: false,
    meGen: 0, me: { logged_in: false, levels: {}, can: {}, features: {}, buttons: {} }, auth: null, remainAt: 0
  };
  var isLocal = function () { return S.role === 'admin'; };
  var canOps = function () { return S.role === 'ops' || S.role === 'admin'; };
  var native = function () { return window.pywebview && window.pywebview.api; };

  // ---------------------------------------------------------------- 共用
  function api(path, opt) {
    opt = opt || {};
    var init = { method: opt.method || 'GET', credentials: 'same-origin', headers: {} };
    if (opt.json !== undefined) { init.method = 'POST'; init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opt.json); }
    if (opt.raw !== undefined) { init.method = 'POST'; init.body = opt.raw; }
    return fetch(path, init).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (r.status === 401) { if (S.role === 'admin') { setMe({ logged_in: false }); } else showLogin(); throw new Error(j.error || '請先登入'); }
        if (r.status === 403 && j.need_login) return j;
        if (!r.ok && !j.errors) throw new Error(j.error || ('HTTP ' + r.status));
        return j;
      });
    });
  }
  function toast(msg, bad) {
    var t = $('#toast'); t.textContent = msg; t.className = 'toast' + (bad ? ' bad' : ''); t.hidden = false;
    clearTimeout(toast.h); toast.h = setTimeout(function () { t.hidden = true; }, bad ? 4500 : 2500);
  }
  function modal(title, bodyHtml, buttons) {
    $('#modal .modal-card').classList.remove('wide');
    $('#modalTitle').textContent = title;
    $('#modalBody').innerHTML = bodyHtml;
    var box = $('#modalBtns'); box.innerHTML = '';
    buttons.forEach(function (b) {
      var el = document.createElement('button');
      el.className = 'btn ' + (b.cls || 'plain'); el.type = 'button'; el.textContent = b.text;
      el.onclick = function () { if (!b.onClick || b.onClick() !== false) closeModal(); };
      box.appendChild(el);
    });
    $('#modal').hidden = false;
    var f = $('#modalBody input'); if (f) f.focus();
  }
  function closeModal() { $('#modal').hidden = true; pwHideAll(); }

  // ---------------------------------------------------------------- 密碼欄：顯示／隱藏
  // 每個密碼欄右邊固定有「顯示」按鈕；點到別處或畫面重畫也保持顯示，按送出（確認、儲存、登入、變更）或取消後才恢復隱藏
  S.pwShow = {};
  function pwKey(i) {
    if (i.id) return '#' + i.id;
    var k = ['data-acc', 'data-vacc', 'data-f'].map(function (a) { return i.hasAttribute(a) ? a + '=' + i.getAttribute(a) : ''; }).join('|');
    return k.replace(/\|/g, '') ? k : '';
  }
  function pwSet(i, show) {
    i.type = show ? 'text' : 'password';
    var b = i.nextElementSibling;
    if (b && b.classList.contains('pweye')) { b.textContent = show ? '隱藏' : '顯示'; b.classList.toggle('on', show); b.setAttribute('aria-pressed', show ? 'true' : 'false'); }
  }
  function pwEnhance() {
    $$('input[type=password]:not([data-pw])').forEach(function (i) {
      i.setAttribute('data-pw', '1');
      var w = document.createElement('span'); w.className = 'pwwrap';
      i.parentNode.insertBefore(w, i); w.appendChild(i);
      var b = document.createElement('button'); b.type = 'button'; b.className = 'pweye'; b.setAttribute('aria-label', '顯示或隱藏密碼');
      b.addEventListener('mousedown', function (e) { e.preventDefault(); });
      b.onclick = function () {
        var show = i.type === 'password', k = pwKey(i);
        if (k) { if (show) S.pwShow[k] = 1; else delete S.pwShow[k]; }
        pwSet(i, show);
      };
      w.appendChild(b);
      pwSet(i, !!S.pwShow[pwKey(i)]);
    });
  }
  function pwHideAll() { S.pwShow = {}; $$('input[data-pw]').forEach(function (i) { pwSet(i, false); }); }
  if (window.MutationObserver) new MutationObserver(pwEnhance).observe(document.body, { childList: true, subtree: true });
  pwEnhance();
  function confirmBox(title, text, ok) {
    modal(title, '<p class="note" style="font-size:14px;color:#1d2733">' + esc(text) + '</p>', [{ text: '取消' }, { text: '確定', cls: 'pri', onClick: ok }]);
  }
  function fmtNum(x, d) { return (x === null || x === undefined) ? '-' : Number(x).toFixed(d); }
  function signed(x, d) { var s = Number(x).toFixed(d); if (parseFloat(s) === 0) s = Number(0).toFixed(d); return (s.charAt(0) === '-' ? '' : '+') + s; }
  function tickLabel(v, dt) {
    if (Math.abs(dt - Math.round(dt)) < 1e-9) return String(Math.round(v));
    if (Math.abs(dt * 10 - Math.round(dt * 10)) < 1e-9) return v.toFixed(1);
    return v.toFixed(2);
  }
  function chartAxis(tLast, dt, left) {
    if (!(dt > 0)) dt = 1;
    var n = (tLast > 0) ? Math.floor(tLast / dt + 1e-6) : 0;
    if (tLast > 0 && tLast / dt - n > 1e-6) n += 1;
    var maxLeft = Math.max(0, n - 10);
    if (left === null || left === undefined) return [maxLeft, maxLeft];
    return [Math.max(0, Math.min(left, maxLeft)), maxLeft];
  }

  // ---------------------------------------------------------------- 登入
  function showLogin() {
    $('#app').hidden = true; $('#login').hidden = false; S.role = 'none';
    setTimeout(function () { $('#lgUser').focus(); }, 50);
  }
  $('#loginForm').addEventListener('submit', function (ev) {
    ev.preventDefault();
    pwHideAll();
    $('#loginErr').textContent = '';
    fetch('/api/login', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user: $('#lgUser').value, password: $('#pw').value }) })
      .then(function (r) { return r.json().then(function (j) { return [r.ok, j]; }); })
      .then(function (a) { if (a[0]) { $('#pw').value = ''; $('#lgUser').value = ''; start(); } else { $('#loginErr').textContent = a[1].error || '登入失敗'; } })
      .catch(function () { $('#loginErr').textContent = '無法連線到AOI生產優化系統'; });
  });
  $('#btnLogout').onclick = function () {
    api('/api/logout', { json: {} }).then(function () {
      if (S.role === 'admin') { setMe({ logged_in: false }, true); toast('已登出'); } else showLogin();
    });
  };
  $('#btnLogin').onclick = function () { loginBox('', function () { toast('已登入：' + S.me.name); }); };

  function start() {
    api('/api/whoami').then(function (w) {
      var vt = 'v' + w.version;
      $('#verTop').textContent = vt; $('#lgVer').textContent = vt + (w.build ? '（' + w.build + '）' : '');
      $('#abVer').textContent = vt; $('#abBuild').textContent = w.build || '-';
      if (w.role === 'none') { showLogin(); if (!w.web_enabled) $('#loginErr').textContent = '網頁功能未開啟'; return; }
      setRole(w.role);
      setMe(w.me);
      setLog(w.log_open !== false, false);
      loadView(w);
      $('#login').hidden = true; $('#app').hidden = false;
      S.since = 0; S.sess = ''; S.points = []; S.tagsVersion = -1;
      S.evs = []; S.evSig = '';
      if (!S.timer) loop();
      if (S.role === 'admin') loadTypes();
    }).catch(function () { setTimeout(start, 2000); });
  }
  function setRole(r) {
    S.role = r;
    document.body.classList.remove('role-view', 'role-ops', 'role-admin');
    document.body.classList.add('role-' + r);
    $('#roleChip').textContent = r === 'view' ? '網頁觀看（唯讀）' : (r === 'ops' ? '網頁（可操作）' : '');
    if ((!canOps() && S.tab === 'set') || (r !== 'admin' && S.tab === 'files')) showTab('mon');
    $$('.admin-edit').forEach(function (el) { el.disabled = r !== 'admin'; });
  }
  function loadTypes() {
    return api('/api/config').then(function (j) {
      S.cfg = j.config; S.typeLabels = j.type_labels; S.typeOrder = j.type_order; S.wordTypes = j.word_types; S.ioItems = j.io_items;
      $$('select[data-types]').forEach(function (sel) {
        var list = sel.getAttribute('data-types') === 'word' ? S.wordTypes : S.typeOrder;
        sel.innerHTML = list.map(function (t) { return '<option value="' + t + '">' + esc(S.typeLabels[t]) + '</option>'; }).join('');
      });
      return j;
    });
  }

  // ---------------------------------------------------------------- 分頁
  $$('#tabs a').forEach(function (a) { a.onclick = function () { showTab(a.getAttribute('data-tab')); }; });
  (function () {
    var t = $('#tabFiles'), k = 'aoi_seen_files_v42', seen = false;
    try { seen = localStorage.getItem(k) === '1'; } catch (e) {}
    if (!t || seen) return;
    t.insertAdjacentHTML('beforeend', ' <span class="newtag">新</span>');
    t.addEventListener('click', function () { var n = t.querySelector('.newtag'); if (n) n.remove(); try { localStorage.setItem(k, '1'); } catch (e) {} });
  })();
  ['mon', 'aoi', 'files', 'alarm', 'set'].forEach(function (m) {
    $$('#sub-' + m + ' .pills a').forEach(function (a) { a.onclick = function () { showSub(m, a.getAttribute('data-sub')); }; });
  });
  function showTab(t) {
    if (t === 'set' && !S.me.logged_in) { loginBox('', function () { showTab('set'); }); return; }
    if (t === 'files' && S.role !== 'admin') t = 'mon';
    var enterSet = t === 'set' && S.tab !== 'set';
    if (enterSet && !subAllowed(S.sub.set)) S.sub.set = 'pub';
    S.tab = t;
    $$('#tabs a').forEach(function (a) { a.classList.toggle('on', a.getAttribute('data-tab') === t); });
    ['mon', 'aoi', 'files', 'alarm', 'set'].forEach(function (x) { $('#sub-' + x).hidden = x !== t; });
    $('#plcPop').hidden = true; cbClose();
    $('#setFoot').hidden = t !== 'set';
    if (enterSet) loadSettings();
    showSub(t, S.sub[t]);
  }
  function showSub(m, sub) {
    S.sub[m] = sub;
    if (S.pageOn !== page()) { S.pageOn = page(); $('main').scrollTop = 0; }   // 換頁從最上面開始，不留上一頁捲到的位置
    $$('#sub-' + m + ' .pills a').forEach(function (a) { a.classList.toggle('on', a.getAttribute('data-sub') === sub); });
    $$('main > section').forEach(function (p) { p.hidden = p.id !== (S.tab === 'files' ? 'pg-files' : 'pg-' + S.tab + '-' + S.sub[S.tab]); });
    if (m !== S.tab) return;
    var k = m + '-' + sub;
    if (k === 'mon-rec') loadFiles();
    if (k === 'mon-chart') drawChart(true);
    if (k === 'mon-chart') S.arrSig = '';
    if (k === 'mon-log') { S.evSig = ''; renderEvents(); }
    if (k === 'aoi-ng') loadNg();
    if (k === 'aoi-cam') camEnter();
    if (k === 'aoi-home') S.sheetKey = '';
    if (k === 'set-order') loadOrders();
    if (k === 'set-fac') loadFac();
    if (k === 'aoi-spc') loadSpc();
    if (k === 'aoi-wall') loadWall(true);
    if (k === 'mon-shift') S.shSig = '';
    if (m === 'alarm') loadMalarm();
    if (k === 'set-pub' && meFeat('report') && lvl('data.report') > 0) loadReports();
    if (m === 'files') { $('#fmPrev').hidden = true; fmEnter(); }
    if (m === 'set') { setTimeout(buildToc, 0); $('#setFoot').hidden = !setNeedsSave(sub); if (sub === 'perm' || sub === 'vendor' || sub === 'pub') loadAuth(); }
    if (S.last) update(S.last);
  }
  function page() { return S.tab + '-' + S.sub[S.tab]; }

  // ---------------------------------------------------------------- 週期更新
  function loop() {
    if (S.stopped) return;
    var q = '/api/state?since=' + S.since + '&sess=' + encodeURIComponent(S.sess) + '&have=' + S.points.length;
    var gen = S.meGen;
    api(q).then(function (st) { if (st && st.me && gen === S.meGen) setMe(st.me); update(st); }).catch(function () { setConn('程式未回應', 'st-bad'); })
      .then(function () { if (!S.stopped) S.timer = setTimeout(loop, isLocal() ? 250 : 1000); });
  }
  function clock() {
    if (!$('#clockDate')) return;
    var d = new Date(), p = function (n) { return (n < 10 ? '0' : '') + n; };
    $('#clockDate').textContent = d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
    $('#clockTime').textContent = p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  }
  setInterval(clock, 500); clock();
  function setConn(text, cls) { var c = $('#connState'); if (!c) return; c.textContent = text; c.className = cls; }
  function lamp(id, on) { $(id).classList.toggle('on', !!on); }

  // 某台 PLC（沒給就看全部使用中的）是不是連上
  function plcOk(s, pid) {
    if (!s || !s.want_connected) return false;
    var pl = (s.plcs && s.plcs.list) || [];
    if (!pid) return pl.some(function (p) { return p.state === '已連線'; });
    var p = pl.filter(function (x) { return x.id === pid; })[0];
    return !!(p && p.state === '已連線');
  }
  function aoiCheckState(running) {
    var on = !!running;
    $('#btnAStart').classList.toggle('running', on); $('#btnAStart').textContent = on ? '● 檢查中' : '開始檢查';
    $('#btnAStop').classList.toggle('outline', on);
  }
  function drawPlcPop(s) {
    var pl = (s.plcs && s.plcs.list) || [];
    $('#plcPopBody').innerHTML = pl.map(function (p) {
      var st = p.state, cls = st === '已連線' ? 'st-ok' : (st === '不使用' ? 'muted' : (st === '離線' ? 'st-off' : 'st-bad'));
      var note = st === '不使用' && /轉傳/.test(p.note || '') ? '人機轉傳' : st;
      return '<tr><td class="l">' + esc(p.name) + '<span class="muted small">（' + esc({ fx5: 'FX5U', iqr: 'R04EN', modbus: 'MODBUS' }[p.model] || p.model) + '）</span></td><td><b class="' + cls + '">● ' + esc(note) + '</b>' +
        (p.err && st !== '已連線' && st !== '不使用' ? '<br><span class="muted small">' + esc(p.err) + '</span>' : '') + '</td><td class="mono">' + (p.retry_s != null && st !== '已連線' && st !== '不使用' ? Math.ceil(p.retry_s) + ' 秒後' : '—') + '</td><td class="mono small">' + (st === '已連線' ? p.cycle_ms + ' ms' : '—') + '</td></tr>';
    }).join('');
  }
  function update(s) {
    if (S.stopped || !s) return;
    S.last = s;
    if (s.role && s.role !== S.role) { setRole(s.role); if (S.role === 'admin' && !S.typeOrder.length) loadTypes(); }
    var con = plcOk(s), pl = (s.plcs && s.plcs.list) || [];
    S.aoiCon = plcOk(s, s.aoi_plc || 'aoi');
    var used = pl.filter(function (p) { return p.state !== '不使用'; }), bad = (s.plcs && s.plcs.bad) || [];
    var stTxt = !s.want_connected ? '離線' : (bad.length ? '斷線：' + bad.join('、') : (s.state === '已連線' ? '已連線' : '連線中'));
    setConn(stTxt, !s.want_connected ? 'st-off' : (bad.length ? 'st-bad' : (s.state === '已連線' ? 'st-ok' : 'st-wait')));
    $('#connIp').textContent = used.map(function (p) { return p.name; }).join('・') || '沒有使用中的 PLC';
    $('#boxPlc').classList.toggle('bad', !!(s.want_connected && bad.length));
    $('#btnConnect').disabled = s.want_connected; $('#btnDisconnect').disabled = !s.want_connected;
    ['#btnAStart', '#btnAStop'].forEach(function (b) { $(b).disabled = !S.aoiCon; });
    $('#btnStart').disabled = !s.want_connected; $('#btnStop').disabled = !(s.recording || {}).collecting;
    updateHeaderOrder(s, con);
    var rc = s.recording || {};
    pressedState('#btnStart', rc.collecting && !rc.stopping);
    pressedState('#btnStop', rc.stopping);
    var ai = s.aoi_io || {}, acon = S.aoiCon;
    aoiCheckState(acon && ai.start_btn);
    $('#lgSpeed').textContent = (s.chart || {}).live == null ? '-' : Number(s.chart.live).toFixed(1);
    lamp('#lampPlc', s.want_connected && s.state === '已連線'); $('#lampPlc').classList.toggle('bad', !!(s.want_connected && bad.length));
    lamp('#lampTrig', rc.collecting && S.lastPtN !== (s.chart || {}).count);
    S.lastPtN = (s.chart || {}).count;
    lamp('#lampCollect', rc.collecting); lamp('#lampAlarm', con && s.io.alarm_lamp);
    lamp('#lampAAlarm', acon && ai.lamp_alarm); lamp('#lampARun', acon && ai.start_btn);
    if (!$('#plcPop').hidden) drawPlcPop(s);
    updateHeaderAoi(s);
    extUpdate(s, con);

    // 點位表
    if (s.config_version !== S.tagsVersion) { S.tagsVersion = s.config_version; loadTags(); }
    var pg = page();
    var bodies = [];
    if (pg === 'mon-chart') bodies.push($('#tagBody'));
    if (pg === 'aoi-home') bodies.push($('#aoiTagBody'));
    bodies.forEach(function (body) {
      var rows = body.rows;
      for (var i = 0; i < rows.length && i < S.tags.length; i++) {
        var v = dispVal(s.values[i], S.tags[i]);
        var cell = rows[i].cells[2];
        if (cell.textContent !== v) cell.textContent = v;
        cell.style.color = con ? '' : '#9aa5b3';
      }
    });
    if (pg === 'mon-data' || pg === 'aoi-data') renderCards(pg === 'mon-data' ? '#monCards' : '#aoiCards', s, con);
    if (pg === 'mon-chart') renderArray(s);
    if (S.tab === 'aoi') updateAoi(s, con);

    // 事件
    if (s.events.length) {
      S.evs = S.evs || [];
      s.events.forEach(function (e) { S.evs.unshift(e); S.since = e.seq; });
      if (S.evs.length > 1000) S.evs.length = 1000;
      if (pg === 'mon-log') renderEvents();
    }

    // 取樣週期（軟體採集）
    var pm = (s.plc && s.plc.poll_ms) || 1000;
    $('#pollInfo').textContent = (pm / 1000).toFixed(2);
    $('#pollLast').textContent = S.points.length && rc.collecting ? '上一筆 ' + (s.now || '').slice(11) : '';
    // 曲線
    var ch = s.chart;
    if (ch.reset || String(ch.session) !== S.sess) { S.points = ch.points.slice(); S.sess = String(ch.session); if (ch.reset) S.left = (S.left === null ? null : S.left); }
    else if (ch.points.length) S.points = S.points.concat(ch.points);
    ch.points = []; ch.reset = false;   // 用過就清掉：切換分頁會拿同一份再畫一次，不清的話同一點會加兩次
    S.dt = pm / 1000;
    var sp = s.speed || {}, pcs = !!(sp.pcs_mode && sp.circ);
    S.factor = pcs ? 1000 / sp.circ : 1;  // 線速度 m/min → Pcs/min
    S.unit = pcs ? 'Pcs/min' : s.unit; S.ymin = Number(s.y_min); S.ymax = Number(s.y_max); S.cdec = ch.cfg.decimals;
    $('#btnUnit').textContent = '切換單位（' + (pcs ? 'Pcs/min' : s.unit) + '）';
    S.chartT0 = ch.t0;
    drawChart(false);
    var F = S.factor, cv = function (v) { return v === null || v === undefined ? null : v * F; };
    $('#cName').textContent = pcs ? '車速（線速度 ' + (ch.cur === null ? '-' : fmtNum(ch.cur, ch.cfg.decimals)) + ' ' + s.unit + ' 換算）'
      : (ch.cfg.name || ch.cfg.device);
    $('#cCur').textContent = ch.cur === null ? '-' : fmtNum(cv(ch.cur), S.cdec);
    $('#cUnit').textContent = S.unit;
    $('#cLast').textContent = ch.last === null ? '-' : fmtNum(cv(ch.last), S.cdec);
    // 誤差用畫面上顯示的數值計算（與看到的上次、當前一致）
    $('#cDiff').textContent = (ch.cur !== null && ch.last !== null) ? signed(parseFloat(fmtNum(cv(ch.last), S.cdec)) - parseFloat(fmtNum(cv(ch.cur), S.cdec)), S.cdec) : '-';
    $('#cLive').textContent = '本次採樣值（每筆更新）　即時值 ' + (con && ch.live !== null ? fmtNum(cv(ch.live), S.cdec) : '-');
    var rec = s.recording, cf = $('#chartFile');
    var stTxt2 = rec.stopping ? '存檔中…' : (rec.collecting ? '採樣中' : '已停止　可拖拉回看、匯出');
    cf.textContent = rec.name ? (rec.name + '　' + stTxt2) : (rec.collecting ? (rec.stopping ? stTxt2 : '採集中，等待第一筆') :
      ((s.last_saved && S.points.length) ? (s.last_saved.name + '　已停止　可拖拉回看、匯出') : (S.points.length ? '已停止' : '')));
    cf.className = 'small rstate ' + (rec.collecting ? (rec.stopping ? 'wait' : 'run') : 'stop');
    cf.title = rec.collecting ? '' : '保留上一次的曲線和速度陣列，可拖拉回看；下次按開始時清空';
    $('#chartAxis').textContent = '縱軸 ' + S.ymin + '～' + S.ymax + ' ' + S.unit + (pcs ? '（切換車速：開）' : '') + '　橫軸 秒，每格 = 取樣週期 ' + tickLabel(S.dt, S.dt) + ' 秒';
    if ($('#chartSel').dataset.dev !== (ch.cfg.plc || '') + ':' + ch.cfg.device) fillChartSel(ch.cfg);

    // 記錄檔案頁
    var sig = (rec.name || '') + '|' + rec.rows + '|' + (s.last_saved ? s.last_saved.name : '');
    if (page() === 'mon-rec' && sig !== S.recSig) { S.recSig = sig; loadFiles(); }
  }

  function dispVal(v, t) {
    if (v === undefined || v === null || v === '') return '-';
    if (t && t.type === 'bit') return v === '1' ? 'ON' : 'OFF';
    return v;
  }
  function loadTags() {
    api('/api/tags').then(function (j) {
      S.tags = j.tags;
      var html = j.tags.map(function (t, i) {
        return '<tr><td class="seq">' + (i + 1) + '</td><td>' + esc(t.name || t.device) + '</td><td class="v">-</td></tr>';
      }).join('');
      $('#tagBody').innerHTML = html; $('#aoiTagBody').innerHTML = html;
      S.cardSig = {};
      $('#tagCount').textContent = '共 ' + j.tags.length + ' 點' + (window.innerWidth > 900 ? '，一次顯示 10 列，可拖拉或滾輪捲動' : '');
      $('#aoiTagCount').textContent = '共 ' + j.tags.length + ' 點，可捲動';
      if (S.last && S.last.chart) fillChartSel(S.last.chart.cfg);
    });
  }
  function fillChartSel(c) {
    var sel = $('#chartSel'), opts = [], found = false, ck = (c.plc || '') + ':' + c.device;   // 兩台 PLC 可能有同一個號碼，要連哪一台一起比
    S.tags.forEach(function (t) { if (t.type !== 'bit') { opts.push(t); if (t.key === ck) found = true; } });
    if (!found) opts.unshift({ device: c.device, key: ck, name: c.name || '' });
    sel.innerHTML = opts.map(function (t) { return '<option value="' + esc(t.key) + '">' + esc(t.name || t.device) + '</option>'; }).join('');
    sel.value = ck; sel.dataset.dev = ck;
    sel.disabled = !canOps();
  }
  $('#chartSel').onchange = function () {
    var dev = this.value;
    api('/api/config').then(function (j) {
      var c = j.config, t = null;
      c.tags.forEach(function (x) { var a = splitDev(x.device); if ((a[0] || (c.plcs[0] || {}).id || '') + ':' + String(a[1]).toUpperCase() === dev) t = x; });
      if (!t) return;
      c.chart.device = t.device; c.chart.name = t.name; c.chart.type = t.type; c.chart.decimals = t.decimals;
      return api('/api/config', { json: { config: c } }).then(function (r) { if (r.ok) { S.left = null; toast('曲線軟元件改為 ' + (t.name || splitDev(dev)[1])); } else toast((r.errors || []).join('；'), true); });
    }).catch(function (e) { toast(e.message, true); });
  };

  // ---------------------------------------------------------------- 曲線圖
  var NS = 'http://www.w3.org/2000/svg';
  function drawChart(force) {
    var wrap = $('#chartWrap'), svg = $('#chart');
    if (page() !== 'mon-chart' || !wrap.offsetWidth) return;
    var W = wrap.clientWidth, H = wrap.clientHeight;
    var pts = S.points, dt = S.dt || 1;
    var tLast = pts.length ? pts[pts.length - 1][0] : 0;
    var ax = chartAxis(tLast, dt, S.left), left = ax[0];
    S.maxLeft = ax[1];
    if (S.left !== null && S.left >= S.maxLeft) S.left = null;
    var sig = [W, H, pts.length, tLast, dt, left, S.maxLeft, S.sess, S.ymin, S.ymax, S.unit, S.factor].join('|');
    if (!force && sig === S.chartSig) return;
    S.chartSig = sig;
    var L = 52, R = 16, T = 12, B = 28, pw = W - L - R, ph = H - T - B, y0 = S.ymin || 0, y1 = S.ymax || 400;
    var h = [];
    for (var k = 0; k <= 8; k++) {
      var y = T + ph * k / 8, v = y1 - (y1 - y0) * k / 8;
      h.push('<line x1="' + L + '" y1="' + y + '" x2="' + (L + pw) + '" y2="' + y + '" stroke="' + (k === 0 || k === 8 ? '#c9d1dc' : '#e3e8ef') + '"/>');
      h.push('<text x="' + (L - 8) + '" y="' + (y + 4) + '" text-anchor="end" font-size="12" fill="#5b6678">' + (+v.toFixed(2)) + '</text>');
    }
    for (k = 0; k <= 10; k++) {
      var x = L + pw * k / 10;
      h.push('<line x1="' + x + '" y1="' + T + '" x2="' + x + '" y2="' + (T + ph) + '" stroke="' + (k === 0 || k === 10 ? '#c9d1dc' : '#e3e8ef') + '"/>');
      h.push('<text x="' + x + '" y="' + (T + ph + 18) + '" text-anchor="middle" font-size="12" fill="#5b6678">' + tickLabel((left + k) * dt, dt) + '</text>');
    }
    h.push('<text x="4" y="' + (T + ph + 18) + '" text-anchor="start" font-size="11" fill="#8a96a6">秒</text>');
    var tFrom = left * dt, span = 10 * dt, line = [], dots = [];
    for (var i = 0; i < pts.length; i++) {
      var t = pts[i][0];
      if (t < tFrom - dt || t > tFrom + span + dt) continue;
      var vv = Math.min(Math.max(pts[i][1] * (S.factor || 1), y0), y1);
      var px = L + (t - tFrom) / span * pw, py = T + ph * (1 - (vv - y0) / (y1 - y0));
      line.push(px.toFixed(1) + ',' + py.toFixed(1));
      if (px >= L - 1 && px <= L + pw + 1) dots.push('<circle cx="' + px.toFixed(1) + '" cy="' + py.toFixed(1) + '" r="3.5" fill="#fff" stroke="#1f5fbf" stroke-width="2"/>');
    }
    h.push('<clipPath id="clip"><rect x="' + L + '" y="' + (T - 4) + '" width="' + pw + '" height="' + (ph + 8) + '"/></clipPath>');
    if (line.length > 1) h.push('<polyline clip-path="url(#clip)" points="' + line.join(' ') + '" fill="none" stroke="#1f5fbf" stroke-width="2.5"/>');
    h.push(dots.join(''));
    if (!pts.length) h.push('<text x="' + (L + pw / 2) + '" y="' + (T + ph / 2) + '" text-anchor="middle" font-size="14" fill="#9aa5b3">尚無採樣資料（按「開始採集」後開始畫點）</text>');
    h.push('<text x="4" y="' + (T - 2 > 10 ? T - 2 : 10) + '" font-size="11" fill="#8a96a6" dy="-1"></text>');
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    svg.innerHTML = h.join('');
    var r = $('#chartRange');
    r.max = S.maxLeft; r.value = left; r.disabled = S.maxLeft === 0;
    $('#chartRangeText').textContent = '顯示 ' + tickLabel(tFrom, dt) + '～' + tickLabel(tFrom + span, dt) + ' 秒' + (S.left === null ? '' : '（回看中）');
    S.geo = { cell: pw / 10 };
  }
  function setLeft(v) {
    if (v === null || v >= S.maxLeft) S.left = null; else S.left = Math.max(0, Math.round(v));
    drawChart(true);
  }
  $('#chartRange').oninput = function () { setLeft(parseInt(this.value, 10)); };
  $('#btnLatest').onclick = function () { setLeft(null); };
  (function () {
    var w = $('#chartWrap'), drag = null;
    w.addEventListener('pointerdown', function (e) { if (e.button !== 0) return; drag = { x: e.clientX, left: S.left === null ? S.maxLeft : S.left, cell: w.getBoundingClientRect().width * (S.geo ? S.geo.cell * 10 / w.clientWidth : 1) / 10 }; w.setPointerCapture(e.pointerId); });
    w.addEventListener('pointermove', function (e) {
      if (!drag || !S.geo) return;
      var steps = Math.round((drag.x - e.clientX) / drag.cell);
      setLeft(drag.left + steps);
    });
    var end = function () { drag = null; };
    w.addEventListener('pointerup', end); w.addEventListener('pointercancel', end);
    w.addEventListener('wheel', function (e) { e.preventDefault(); var cur = S.left === null ? S.maxLeft : S.left; setLeft(cur + (e.deltaY < 0 ? -1 : 1)); }, { passive: false });
  })();
  window.addEventListener('resize', function () { applyView(); drawChart(true); });

  // ---------------------------------------------------------------- 畫面縮放（右鍵選單）
  var BASE_W = 1440, BASE_H = 900;
  var V = { fit: false, zoom: 1 };
  function narrow() { return window.innerWidth <= 900 && !V.fit && V.zoom === 1; }
  function curScale() {
    if (V.fit) return Math.max(0.4, Math.min(2, Math.min(window.innerWidth / BASE_W, window.innerHeight / BASE_H)));
    return V.zoom;
  }
  function applyView() {
    var app = $('#app'), s = curScale();
    if (s === 1) {
      app.style.transform = ''; app.style.width = ''; app.style.height = '';
      document.body.style.overflow = '';
    } else {
      // 以縮放後剛好填滿視窗的尺寸排版，再整體縮放
      app.style.width = (window.innerWidth / s) + 'px';
      app.style.height = (window.innerHeight / s) + 'px';
      app.style.transform = 'scale(' + s + ')';
      document.body.style.overflow = 'hidden';
    }
    document.body.classList.toggle('scaled', s !== 1);
    S.scale = s;
    $('#ctxFit').textContent = V.fit ? '✓' : '';
    $('#ctxInfo').textContent = '目前大小 ' + Math.round(s * 100) + '%' + (V.fit ? '（自適應）' : '');
  }
  function saveView() {
    if (isLocal()) post('/api/ui', { view_fit: V.fit, view_zoom: V.zoom });
    else { try { localStorage.setItem('daq_view', JSON.stringify(V)); } catch (x) {} }
  }
  function loadView(w) {
    if (w.role === 'admin') { V.fit = !!w.view_fit; V.zoom = Number(w.view_zoom) || 1; }
    else { try { var v = JSON.parse(localStorage.getItem('daq_view') || 'null'); if (v) { V.fit = !!v.fit; V.zoom = Number(v.zoom) || 1; } } catch (x) {} }
    applyView(); drawChart(true);
  }
  function setView(fit, zoom) {
    V.fit = fit; V.zoom = Math.round(Math.max(0.5, Math.min(2, zoom)) * 100) / 100;
    applyView(); saveView(); drawChart(true);
    toast(V.fit ? '已開啟自適應畫面大小' : ('畫面大小 ' + Math.round(V.zoom * 100) + '%'));
  }
  function viewAct(a) {
    var base = V.fit ? curScale() : V.zoom;
    if (a === 'fit') setView(!V.fit, 1);
    else if (a === 'in') setView(false, base + 0.1);
    else if (a === 'out') setView(false, base - 0.1);
    else if (a === 'reset') setView(false, 1);
    else if (a === 'reload') location.reload();
  }
  var ctx = $('#ctx');
  document.addEventListener('contextmenu', function (e) {
    var t = e.target;
    if (t.closest && t.closest('input, textarea, select')) return;  // 輸入框保留複製貼上
    e.preventDefault();
    ctx.hidden = false;
    var mw = ctx.offsetWidth, mh = ctx.offsetHeight;
    ctx.style.left = Math.min(e.clientX, window.innerWidth - mw - 4) + 'px';
    ctx.style.top = Math.min(e.clientY, window.innerHeight - mh - 4) + 'px';
  });
  ctx.addEventListener('click', function (e) { var b = e.target.closest('button'); if (!b) return; ctx.hidden = true; viewAct(b.getAttribute('data-act')); });
  document.addEventListener('mousedown', function (e) { if (!ctx.hidden && !ctx.contains(e.target)) ctx.hidden = true; });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') ctx.hidden = true;
    if (e.ctrlKey && (e.key === '+' || e.key === '=')) { e.preventDefault(); viewAct('in'); }
    else if (e.ctrlKey && (e.key === '-' || e.key === '_')) { e.preventDefault(); viewAct('out'); }
    else if (e.ctrlKey && e.key === '0') { e.preventDefault(); viewAct('reset'); }
  });
  window.addEventListener('blur', function () { ctx.hidden = true; });

  // 即時數值表：滑鼠拖拉捲動
  (function () {
    var box = $('#tagBox'), d = null;
    box.addEventListener('mousedown', function (e) { d = { y: e.clientY, top: box.scrollTop }; });
    window.addEventListener('mousemove', function (e) { if (d) box.scrollTop = d.top - (e.clientY - d.y); });
    window.addEventListener('mouseup', function () { d = null; });
  })();

  // ---------------------------------------------------------------- 按鈕
  function post(path, body) {
    return api(path, { json: body || {} }).then(function (r) {
      if (r && r.need_login) {
        return new Promise(function (res) { loginBox(r.error, function () { post(path, body).then(res); }, function () { res(r); }); });
      }
      if (r && r.ok === false) toast(r.error || '失敗', true);
      return r;
    }).catch(function (e) { toast(e.message, true); });
  }
  $('#btnConnect').onclick = function () { post('/api/connect'); };
  $('#btnDisconnect').onclick = function () { post('/api/disconnect'); };
  // 按下後按鈕變深色（表示已按下）；之後依 PLC 狀態／採集狀態保持
  S.hold = {};
  function pressedState(id, on) {
    var b = $(id); if (!b) return;
    b.classList.toggle('on', !!on || (S.hold[id] || 0) > Date.now());
  }
  function holdPress(id) { S.hold[id] = Date.now() + 1500; pressedState(id, true); }
  $('#btnStart').onclick = function () { holdPress('#btnStart'); post('/api/press', { key: 'start_btn', action: 'toggle' }).then(function (r) { if (!r || !r.ok) S.hold['#btnStart'] = 0; }); };
  $('#btnStop').onclick = function () { holdPress('#btnStop'); post('/api/press', { key: 'stop_btn', action: 'toggle' }).then(function (r) { if (!r || !r.ok) S.hold['#btnStop'] = 0; }); };
  $('#btnUnit').onclick = function () {
    var on = !(S.last && S.last.speed && S.last.speed.pcs_mode);
    api('/api/ui', { json: { speed_pcs: on } }).then(function () { if (S.last && S.last.speed) { S.last.speed.pcs_mode = on; update(S.last); } toast('單位：' + (on ? 'Pcs/min（車速）' : '線速度')); });
  };

  // ---------------------------------------------------------------- 客戶 → 廠 → 版號（v4.3）
  S.ord = { customers: [], current: { cid: '', fid: '', customer: '', factory: '', version: '' } }; S.ordRev = -1; S.ordEdit = {};
  S.ordView = { cid: '', fid: '' }; S.vl = { fid: '', q: '', sort: 'new', items: [], total: 0, loading: false };
  var NOFAC = '（不分廠）';
  function custById(id) { var r = null; S.ord.customers.forEach(function (c) { if (c.id === id) r = c; }); return r; }
  function facOf(fid) { var r = null; S.ord.customers.forEach(function (c) { (c.factories || []).forEach(function (f) { if (f.id === fid) r = { c: c, f: f }; }); }); return r; }
  function facName(f) { return f ? f.name : ''; }
  function facLabel(fid) { var x = facOf(fid); return x ? x.c.name + (x.f.name && x.f.name !== NOFAC ? ' ' + x.f.name : '') : ''; }
  function custLabel(c) { return c ? c.name : ''; }
  function loadOrders() {
    return api('/api/orders').then(function (j) { S.ord = j; S.ordRev = j.rev; fillOrderSel(); renderOrders(); }).catch(function () {});
  }
  function ordBusy(st) { var rc = ((st || S.last) && (st || S.last).recording) || {}; return rc.collecting || !!rc.name; }
  function verUrl(fid, q, sort, off, lim) {
    return '/api/orders/versions?fid=' + encodeURIComponent(fid) + '&q=' + encodeURIComponent(q || '') + '&sort=' + (sort || 'new') + '&offset=' + (off || 0) + '&limit=' + (lim || 30);
  }
  // ---- 頂部三個選單（都能打字搜尋）
  function fillOrderSel() {
    var cur = S.ord.current || {}, c = custById(cur.cid), x = facOf(cur.fid);
    var set = function (id, txt, empty) { var t = $(id + ' .cbtxt'); t.textContent = txt || empty; $(id).classList.toggle('empty', !txt); };
    set('#cbCust', c ? c.name : '', '請選擇客戶');
    set('#cbFac', x ? x.f.name : '', c ? (c.factories.length ? '選廠' : '沒有廠') : '未選');
    set('#cbVer', cur.version || '', x ? '選版號' : (c ? '先選廠' : '先選客戶'));
    ordSelState();
  }
  function ordSelState(st) {
    var busy = ordBusy(st), cur = S.ord.current || {}, hasC = !!custById(cur.cid), hasF = !!facOf(cur.fid);
    var tip = busy ? '採集中不能切換，請先停止採集' : '';
    [['#cbCust', true], ['#cbFac', hasC], ['#cbVer', hasF]].forEach(function (a) {
      var b = $(a[0] + ' .cbbtn'); b.disabled = !canOps() || busy || !a[1]; b.title = tip || (a[1] ? '' : (a[0] === '#cbFac' ? '先選客戶' : '先選廠'));
    });
    $('#btnOrdAdd').disabled = busy;
    $('#btnOrdAdd').title = busy ? '採集中不能新增或切換客戶、廠、版號' : '';
  }
  function updateHeaderOrder(s, con) {
    var o = s.order || {};
    if (o.rev !== undefined && o.rev !== S.ordRev) { S.ordRev = o.rev; loadOrders(); }
    ordSelState(s);
    var sp = s.speed || {};
    $('#spSetRow').hidden = false;
    $('#spSet').textContent = con && sp.set !== null && sp.set !== undefined ? fmtNum(sp.set, sp.set_dec || 0) : '-';
    $('#spCur').textContent = con && sp.pcs_live !== null && sp.pcs_live !== undefined ? fmtNum(sp.pcs_live, s.chart.cfg.decimals) : '-';
  }
  function orderPost(body) {
    return post('/api/orders', body).then(function (r) {
      if (r && r.ok) { S.ord = r.orders; S.ordRev = r.orders.rev; fillOrderSel(); S.vl.fid = ''; renderOrders(); }
      else if (r && r.error) { fillOrderSel(); }
      return r;
    });
  }
  // 共用：可打字搜尋的下拉清單
  var CB = { kind: '', items: [], total: 0, more: false, loading: false, seq: 0 };
  function cbFetch(reset) {
    var k = CB.kind, q = $('#cbQ').value.trim(), cur = S.ord.current || {}, my = ++CB.seq;
    if (reset) { CB.items = []; $('#cbList').scrollTop = 0; }
    if (k === 'cust') {
      var ql = q.toLowerCase();
      CB.items = S.ord.customers.filter(function (c) { return !ql || c.name.toLowerCase().indexOf(ql) >= 0; })
        .map(function (c) { var n = 0; c.factories.forEach(function (f) { n += f.versions; }); return { id: c.id, label: c.name, right: c.factories.length + ' 廠', sel: c.id === cur.cid }; });
      CB.total = S.ord.customers.length; CB.more = false;
      $('#cbFoot').textContent = q ? S.ord.customers.length + ' 個客戶裡找到 ' + CB.items.length + ' 個' : '共 ' + S.ord.customers.length + ' 個客戶';
      cbDraw(); return;
    }
    if (k === 'fac') {
      var c = custById(cur.cid), ql2 = q.toLowerCase();
      var fs = c ? c.factories : [];
      CB.items = fs.filter(function (f) { return !ql2 || f.name.toLowerCase().indexOf(ql2) >= 0; })
        .map(function (f) { return { id: f.id, label: f.name, right: f.versions, sel: f.id === cur.fid }; });
      $('#cbFoot').textContent = (c ? c.name + ' 共 ' + fs.length + ' 個廠' : '') + '　右邊數字是版號數';
      cbDraw(); return;
    }
    if (CB.loading && !reset) return;
    CB.loading = true;
    api(verUrl(cur.fid, q, $('#cbSort').value, reset ? 0 : CB.items.length, 30)).then(function (j) {
      if (my !== CB.seq) return;
      CB.loading = false;
      var add = j.items.map(function (v) { return { id: v.name, label: v.name, right: (v.created || '').slice(5, 10), sel: v.name === cur.version, note: v.note }; });
      CB.items = (reset ? [] : CB.items).concat(add); CB.total = j.total; CB.more = CB.items.length < j.total;
      $('#cbFoot').textContent = (q ? j.total + ' 個符合' : '共 ' + j.total + ' 個') + (CB.more ? '，已列 ' + CB.items.length + ' 個，往下捲載入更多' : '');
      cbDraw();
    }).catch(function () { CB.loading = false; });
  }
  function cbDraw() {
    var pre = CB.kind === 'ver' ? [{ id: '', label: '（不選版號）', right: '' }] : (CB.kind === 'fac' ? [] : [{ id: '', label: '（不選客戶）', right: '' }]);
    var list = (($('#cbQ').value.trim()) ? [] : pre).concat(CB.items);
    $('#cbList').innerHTML = list.map(function (x, i) {
      return '<button type="button" class="cbitem' + (x.sel ? ' sel' : '') + (i === 0 ? ' first' : '') + '" data-cbi="' + esc(x.id) + '" title="' + esc(x.note || '') + '"><span>' + esc(x.label) + '</span><em>' + esc(x.right) + '</em></button>';
    }).join('') || '<div class="muted small" style="padding:10px">' + (CB.kind === 'fac' ? '這個客戶還沒有廠，按「新增」建立' : '找不到') + '</div>';
    $$('#cbList [data-cbi]').forEach(function (b) { b.onclick = function () { cbPick(b.getAttribute('data-cbi')); }; });
  }
  function cbPick(id) {
    var k = CB.kind; cbClose();
    if (k === 'cust') orderPost({ op: 'select_customer', cid: id }).then(function (r) { if (r && r.ok) { var c = custById(id), cur = r.orders.current; toast(c ? '已切換客戶：' + c.name + (cur.fid ? '（' + facLabel(cur.fid).replace(c.name, '').trim() + '）' : '，請選廠') : '已清除客戶'); } });
    else if (k === 'fac') orderPost({ op: 'select_factory', fid: id }).then(function (r) { if (r && r.ok) toast('已切換廠：' + facLabel(id) + '，請選版號'); });
    else orderPost({ op: 'select_version', name: id }).then(function (r) { if (r && r.ok) { toast('已切換版號：' + (id || '（不選）')); recOffer((S.ord.current || {}).fid, id); } });
  }
  function cbOpen(kind, anchor) {
    if (CB.kind === kind && !$('#cbPop').hidden) { cbClose(); return; }
    CB.kind = kind; var p = $('#cbPop'), r = anchor.getBoundingClientRect();
    $('#cbQ').value = ''; $('#cbQ').placeholder = { cust: '打字搜尋客戶', fac: '打字搜尋廠', ver: '打字搜尋版號（版號和備註）' }[kind];
    $('#cbSort').hidden = kind !== 'ver';
    p.hidden = false; p.style.left = Math.max(4, Math.min(r.left, window.innerWidth - 330)) + 'px'; p.style.top = (r.bottom + 4) + 'px';
    p.style.minWidth = Math.max(r.width, 300) + 'px';
    cbFetch(true);
    setTimeout(function () { $('#cbQ').focus(); }, 30);
  }
  function cbClose() { $('#cbPop').hidden = true; CB.kind = ''; }
  $('#cbQ').addEventListener('input', function () { clearTimeout(CB.t); CB.t = setTimeout(function () { cbFetch(true); }, CB.kind === 'ver' ? 220 : 0); });
  $('#cbQ').addEventListener('keydown', function (e) {
    if (e.key === 'Escape') cbClose();
    if (e.key === 'Enter') { var b = $('#cbList [data-cbi]:not([data-cbi=""])') || $('#cbList [data-cbi]'); if (b) b.click(); }
  });
  $('#cbSort').onchange = function () { cbFetch(true); };
  $('#cbList').addEventListener('scroll', function () { var l = this; if (CB.kind === 'ver' && CB.more && l.scrollTop + l.clientHeight > l.scrollHeight - 40) cbFetch(false); });
  document.addEventListener('mousedown', function (e) { if (!$('#cbPop').hidden && !e.target.closest('#cbPop') && !e.target.closest('.combo')) cbClose(); });
  [['#cbCust', 'cust'], ['#cbFac', 'fac'], ['#cbVer', 'ver']].forEach(function (a) { $(a[0] + ' .cbbtn').onclick = function () { cbOpen(a[1], $(a[0])); }; });
  $('#btnOrdAdd').onclick = function () {
    var cur = S.ord.current || {}, cc = custById(cur.cid), xf = facOf(cur.fid);
    var opts = function (a) { return a.map(function (x) { return '<option value="' + esc(x) + '">'; }).join(''); };
    modal('新增客戶 / 廠 / 版號', '<div class="form1">' +
      '<label>客戶（打字會列出現有客戶，也可以打新的）<input class="in" id="qaCust" list="qaCL" maxlength="40" value="' + esc(cc ? cc.name : '') + '"></label><datalist id="qaCL">' + opts(S.ord.customers.map(function (c) { return c.name; })) + '</datalist>' +
      '<label>廠（只列這個客戶的廠，或打新的；可空白）<input class="in" id="qaFac" list="qaFL" maxlength="40" value="' + esc(xf && xf.f.name !== NOFAC ? xf.f.name : '') + '"></label><datalist id="qaFL"></datalist>' +
      '<label>版號（同一個廠不能重複）<input class="in mono" id="qaVer" maxlength="40"></label>' +
      '<label>版號備註<input class="in" id="qaVNote" maxlength="100"></label>' +
      '<label>紙幅（送紙方向，mm，可空白）<input class="in mono" id="qaPaper" inputmode="decimal" style="width:140px"></label>' +
      '<p class="note" id="qaHint"></p><p class="err" id="qaErr"></p></div>',
      [{ text: '取消', cls: 'plain' }, { text: '儲存並選用', cls: 'pri', onClick: function () {
        var c = $('#qaCust').value.trim(), f = $('#qaFac').value.trim(), v = $('#qaVer').value.trim(), pa = $('#qaPaper').value.trim();
        if (!c) { $('#qaErr').textContent = '請填客戶'; return false; }
        if (pa && !(parseFloat(pa) > 0)) { $('#qaErr').textContent = '紙幅要是大於 0 的數字（mm）'; return false; }
        orderPost({ op: 'quick', customer: c, factory: f, version: v, vnote: $('#qaVNote').value.trim(), paper: pa ? parseFloat(pa) : null }).then(function (r) {
          if (r && r.ok) { closeModal(); toast('已選用 ' + [c, f, v].filter(Boolean).join(' / ')); }
          else if (r && $('#qaErr')) $('#qaErr').textContent = r.error || '';
        });
        return false;
      } }]);
    var findC = function () { var n = $('#qaCust').value.trim().toLowerCase(), r = null; S.ord.customers.forEach(function (x) { if (x.name.toLowerCase() === n) r = x; }); return r; };
    var refresh = function () {
      var c = findC(), n = $('#qaCust').value.trim(), f = $('#qaFac').value.trim(), fl = (f || NOFAC).toLowerCase(), v = $('#qaVer').value.trim();
      $('#qaFL').innerHTML = c ? opts(c.factories.map(function (x) { return x.name; }).filter(function (x) { return x !== NOFAC; })) : '';
      var fx = c ? c.factories.filter(function (x) { return x.name.toLowerCase() === fl; })[0] : null;
      $('#qaHint').textContent = !n ? '先填客戶。' : (c ? '現有客戶「' + c.name + '」' : '新客戶「' + n + '」') +
        (f ? (fx ? '＋ 現有廠「' + f + '」' : '＋ 新廠「' + f + '」') : (fx ? '' : '＋（不分廠）')) +
        (v ? '＋ 版號 ' + v : '（不選版號）') + ' → 新的會存起來，並設為目前選用。';
    };
    ['#qaCust', '#qaFac', '#qaVer'].forEach(function (id) { $(id).addEventListener('input', refresh); });
    refresh();
    setTimeout(function () { $(cc ? '#qaVer' : '#qaCust').focus(); }, 50);
  };

  // ---- 設定｜訂單管理（三欄）
  function renderOrders() {
    if (!$('#ordNow')) return;
    var cur = S.ord.current || {}, cc = custById(cur.cid), xf = facOf(cur.fid);
    $('#ordNow').innerHTML = '客戶 <b>' + esc(cc ? cc.name : '（不選）') + '</b>　廠 <b>' + esc(xf ? xf.f.name : '－') + '</b>　版號 <b class="mono">' + esc(cur.version || '（不選）') + '</b>';
    if (!custById(S.ordView.cid)) S.ordView.cid = cc ? cc.id : (S.ord.customers[0] ? S.ord.customers[0].id : '');
    var view = custById(S.ordView.cid);
    if (!view || !view.factories.some(function (f) { return f.id === S.ordView.fid; })) S.ordView.fid = view ? ((view.id === cur.cid && cur.fid) ? cur.fid : (view.factories[0] ? view.factories[0].id : '')) : '';
    var vf = facOf(S.ordView.fid);
    var can = lvl('order.cust') >= 2;
    var fq = ($('[data-ofind="customer"]').value || '').trim().toLowerCase();
    var list = S.ord.customers.filter(function (o) { return !fq || (o.name + ' ' + o.note).toLowerCase().indexOf(fq) >= 0; });
    $('#ordCnt-customer').textContent = '共 ' + S.ord.customers.length + ' 個';
    $('#ordBody-customer').innerHTML = list.map(function (o) {
      var nv = 0; o.factories.forEach(function (f) { nv += f.versions; });
      var cls = ['pick']; if (o.id === cur.cid) cls.push('hl'); if (o.id === S.ordView.cid) cls.push('view');
      return '<tr class="' + cls.join(' ') + '" data-ovc="' + esc(o.id) + '"><td class="l">' + esc(o.name) + (o.id === cur.cid ? ' <span class="tagnow">使用中</span>' : '') + '</td><td class="mono">' + o.factories.length + '</td><td class="mono">' + nv.toLocaleString('en-US') + '</td><td class="l">' + esc(o.note) + '</td>' +
        '<td>' + (can ? '<button class="btn plain small" data-oed="customer" data-n="' + esc(o.id) + '" type="button">修改</button> <button class="btn bad small" data-odelc="' + esc(o.id) + '" type="button"' + (o.id === cur.cid ? ' disabled title="目前選用中的客戶不能刪除"' : '') + '>刪除</button>' : '<span class="muted">—</span>') + '</td></tr>';
    }).join('') || '<tr><td colspan="5" class="muted">' + (fq ? '找不到符合的客戶' : '清單是空的，按「＋新增客戶」加入') + '</td></tr>';
    // 廠
    $('#ordFacTitle').textContent = '② 廠' + (view ? '｜' + view.name : '');
    $('#ordCnt-factory').textContent = view ? '共 ' + view.factories.length + ' 個廠' : '';
    $('#ordBody-factory').innerHTML = !view ? '<tr><td colspan="4" class="muted">先在左邊點選一個客戶</td></tr>' : (view.factories.map(function (f) {
      var cls = ['pick']; if (f.id === cur.fid) cls.push('hl'); if (f.id === S.ordView.fid) cls.push('view');
      return '<tr class="' + cls.join(' ') + '" data-ovf="' + esc(f.id) + '"><td class="l">' + esc(f.name) + (f.id === cur.fid ? ' <span class="tagnow">使用中</span>' : '') + '</td><td class="mono">' + f.versions.toLocaleString('en-US') + '</td><td class="mono">' + esc(f.last || '') + '</td>' +
        '<td>' + (can ? '<button class="btn plain small" data-oed="factory" data-n="' + esc(f.id) + '" type="button">修改</button> <button class="btn bad small" data-odelf="' + esc(f.id) + '" type="button"' + (f.id === cur.fid ? ' disabled title="目前選用中的廠不能刪除"' : '') + '>刪除</button>' : '<span class="muted">—</span>') + '</td></tr>';
    }).join('') || '<tr><td colspan="4" class="muted">這個客戶還沒有廠，按「＋新增廠」加入</td></tr>');
    $('#ordVerTitle').textContent = '③ 版號' + (vf ? '｜' + vf.c.name + '・' + vf.f.name : '');
    $$('[data-oadd="customer"]').forEach(function (b) { b.disabled = !can; });
    $$('[data-oadd="factory"]').forEach(function (b) { b.disabled = !can || !view; });
    $$('[data-oadd="version"]').forEach(function (b) { b.disabled = !can || !vf; });
    $$('[data-ovc]').forEach(function (tr) { tr.onclick = function (e) { if (e.target.closest('button,input')) return; S.ordView.cid = tr.getAttribute('data-ovc'); S.ordView.fid = ''; ['factory', 'version'].forEach(function (k) { $('#ordEdit-' + k).hidden = true; }); renderOrders(); }; });
    $$('[data-ovf]').forEach(function (tr) { tr.onclick = function (e) { if (e.target.closest('button,input')) return; S.ordView.fid = tr.getAttribute('data-ovf'); $('#ordEdit-version').hidden = true; renderOrders(); }; });
    $$('[data-oed]').forEach(function (b) { b.onclick = function () { ordEditOpen(b.getAttribute('data-oed'), b.getAttribute('data-n')); }; });
    $$('[data-odelc]').forEach(function (b) {
      b.onclick = function () {
        var c = custById(b.getAttribute('data-odelc')); if (!c) return;
        var nf = c.factories.length, nv = 0; c.factories.forEach(function (f) { nv += f.versions; });
        modal('刪除客戶？', '<p class="note" style="font-size:14px;color:#1d2733">將刪除客戶「' + esc(c.name) + '」，以及他底下的 ' + nf + ' 個廠、' + nv + ' 個版號。</p>' +
          '<p class="note">已存的記錄檔不受影響，檔名不會改。此動作無法復原。目前選用中或採集中的客戶不能刪除。</p>',
          [{ text: '取消' }, { text: '確認刪除（含 ' + nf + ' 個廠、' + nv + ' 個版號）', cls: 'bad', onClick: function () {
            orderPost({ op: 'delete_customer', cid: c.id }).then(function (r) { if (r && r.ok) toast('已刪除客戶 ' + c.name); });
          } }]);
      };
    });
    $$('[data-odelf]').forEach(function (b) {
      b.onclick = function () {
        var x = facOf(b.getAttribute('data-odelf')); if (!x) return;
        modal('刪除廠？', '<p class="note" style="font-size:14px;color:#1d2733">將刪除「' + esc(x.c.name) + '」的廠「' + esc(x.f.name) + '」，以及底下的 ' + x.f.versions + ' 個版號（含配方）。</p><p class="note">已存的記錄檔不受影響。此動作無法復原。</p>',
          [{ text: '取消' }, { text: '確認刪除（含 ' + x.f.versions + ' 個版號）', cls: 'bad', onClick: function () { orderPost({ op: 'delete_factory', fid: x.f.id }).then(function (r) { if (r && r.ok) toast('已刪除廠 ' + x.f.name); }); } }]);
      };
    });
    if (S.vl.fid !== S.ordView.fid || S.vl.dirty) loadVers(true); else drawVers();
    renderPhotoName(vf);
  }
  function loadVers(reset) {
    var fid = S.ordView.fid, q = ($('[data-ofind="version"]').value || '').trim(), my = (S.vl.seq = (S.vl.seq || 0) + 1);
    if (!fid) { S.vl = { fid: '', q: q, sort: S.vl.sort, items: [], total: 0 }; drawVers(); return; }
    if (S.vl.loading && !reset) return;
    S.vl.loading = true;
    api(verUrl(fid, q, S.vl.sort, reset ? 0 : S.vl.items.length, 30)).then(function (j) {
      if (my !== S.vl.seq) return;
      S.vl.items = (reset ? [] : S.vl.items).concat(j.items); S.vl.total = j.total; S.vl.fid = fid; S.vl.q = q; S.vl.loading = false; S.vl.dirty = false;
      drawVers();
    }).catch(function () { S.vl.loading = false; });
  }
  function drawVers() {
    var vf = facOf(S.ordView.fid), cur = S.ord.current || {}, can = lvl('order.cust') >= 2, canR = lvl('order.recipe') >= 1;
    $('#ordCnt-version').textContent = vf ? '共 ' + S.vl.total + ' 個' + (S.vl.items.length < S.vl.total ? '，顯示前 ' + S.vl.items.length + ' 個，往下捲載入更多' : '') : '';
    $$('#verSort button').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-s') === S.vl.sort); });
    $('#ordBody-version').innerHTML = !vf ? '<tr><td colspan="6" class="muted">先點選一個廠</td></tr>' : (S.vl.items.map(function (o) {
      var on = vf.f.id === cur.fid && o.name === cur.version, rc = (S.rec.fid === vf.f.id && S.rec.ver === o.name) ? ' recsel' : '';
      return '<tr class="' + (on ? 'hl' : '') + rc + '"><td class="l mono">' + esc(o.name) + (on ? ' <span class="tagnow">使用中</span>' : '') + '</td><td class="l">' + esc(o.note) + '</td><td class="mono">' + (o.paper == null ? '<span class="muted">—</span>' : Number(o.paper).toFixed(1)) + '</td><td class="mono">' + esc(o.created) + '</td>' +
        '<td class="small">' + (o.has_recipe ? '有' : '<span class="muted">—</span>') + '</td>' +
        '<td>' + (canR ? '<button class="btn plain small" data-orec="' + esc(o.name) + '" type="button">配方</button> ' : '') + (can ? '<button class="btn plain small" data-oedv="' + esc(o.name) + '" type="button">修改</button> <button class="btn bad small" data-odelv="' + esc(o.name) + '" type="button"' + (on ? ' disabled title="目前選用中的版號不能刪除"' : '') + '>刪除</button>' : '') + '</td></tr>';
    }).join('') || '<tr><td colspan="6" class="muted">' + (S.vl.q ? '找不到符合的版號' : '這個廠還沒有版號，按「＋新增版號」加入') + '</td></tr>');
    $$('[data-orec]').forEach(function (b) { b.onclick = function () { recOpen(vf.f.id, b.getAttribute('data-orec')); }; });
    $$('[data-oedv]').forEach(function (b) { b.onclick = function () { ordEditOpen('version', b.getAttribute('data-oedv')); }; });
    $$('[data-odelv]').forEach(function (b) {
      b.onclick = function () {
        var v = b.getAttribute('data-odelv'), fid = vf.f.id;
        confirmBox('刪除版號', '確定刪除「' + facLabel(fid) + '」的版號「' + v + '」（含配方）？已存的檔案不受影響。', function () { orderPost({ op: 'delete_version', fid: fid, name: v }); });
      };
    });
  }
  $('#ordVerBox').addEventListener('scroll', function () { var l = this; if (S.vl.items.length < S.vl.total && l.scrollTop + l.clientHeight > l.scrollHeight - 40) loadVers(false); });
  $$('#verSort button').forEach(function (b) { b.onclick = function () { S.vl.sort = b.getAttribute('data-s'); loadVers(true); }; });
  function ordEditOpen(k, key) {
    var o = null, vf = facOf(S.ordView.fid), view = custById(S.ordView.cid);
    if (k === 'customer') o = key ? custById(key) : null;
    else if (k === 'factory') o = key ? (facOf(key) || {}).f : null;
    else if (key) S.vl.items.forEach(function (x) { if (x.name === key) o = x; });
    S.ordEdit[k] = o ? (k === 'version' ? o.name : o.id) : null;
    $('#ordEditT-' + k).textContent = (o ? '修改' : '新增') + { customer: '客戶', factory: '廠｜' + (view ? view.name : ''), version: '版號｜' + (vf ? facLabel(vf.f.id) : '') }[k];
    $('#ordName-' + k).value = o ? o.name : '';
    if (k !== 'factory') $('#ordNote-' + k).value = o ? (o.note || '') : '';
    if (k === 'version') $('#ordPaper-version').value = o && o.paper != null ? o.paper : '';
    $('#ordEdit-' + k).hidden = false; $('#ordName-' + k).focus();
  }
  $$('[data-oadd]').forEach(function (b) { b.onclick = function () { ordEditOpen(b.getAttribute('data-oadd'), null); }; });
  $('[data-ofind="customer"]').oninput = renderOrders;
  $('[data-ofind="version"]').oninput = function () { clearTimeout(S.vlT); S.vlT = setTimeout(function () { loadVers(true); }, 220); };
  $$('[data-ocancel]').forEach(function (b) { b.onclick = function () { $('#ordEdit-' + b.getAttribute('data-ocancel')).hidden = true; }; });
  $$('[data-osave]').forEach(function (b) {
    b.onclick = function () {
      var k = b.getAttribute('data-osave'), old = S.ordEdit[k], body = { name: $('#ordName-' + k).value };
      if (k === 'customer') { body.note = $('#ordNote-customer').value; if (old) { body.op = 'edit_customer'; body.cid = old; } else body.op = 'add_customer'; }
      else if (k === 'factory') { body.cid = S.ordView.cid; if (old) { body.op = 'edit_factory'; body.fid = old; } else body.op = 'add_factory'; }
      else {
        var pa = $('#ordPaper-version').value.trim();
        if (pa && !(parseFloat(pa) > 0)) { toast('紙幅要是大於 0 的數字（mm），不知道可以空白', true); return; }
        body.note = $('#ordNote-version').value; body.paper = pa ? parseFloat(pa) : null; body.fid = S.ordView.fid;
        if (old) { body.op = 'edit_version'; body.old = old; } else body.op = 'add_version';
      }
      orderPost(body).then(function (r) {
        if (!r || !r.ok) return;
        $('#ordEdit-' + k).hidden = true; toast('已儲存');
        if (k === 'customer' && !old) { var n = r.orders.customers[0]; if (n) { S.ordView = { cid: n.id, fid: '' }; renderOrders(); } }
        if (k === 'factory' && !old) { var c = custById(S.ordView.cid); if (c && c.factories.length) { S.ordView.fid = c.factories[c.factories.length - 1].id; renderOrders(); } }
      });
    };
  });

  // ---------------------------------------------------------------- 配方（客戶＋廠＋版號一份）
  S.rec = { fid: '', ver: '', draft: null, progName: '' };
  var TIMING_LAB = { cam_dist: ['光電到相機距離', 'mm'], pitch: ['拍攝間距', 'mm'], comp_ms: ['車速補償時間', 'ms'], min_on: ['光電最短 ON 長度', 'mm'], long_on: ['糊面長度容許誤差', 'mm'] };
  function recEmpty() { return { program: null, tools: [], ocr: {}, speed_set: null, reject: null, timing: {} }; }
  function recClone(r) { var x = JSON.parse(JSON.stringify(r || recEmpty())); x.timing = x.timing || {}; return x; }
  function recOpen(fid, ver) {
    S.rec = { fid: fid, ver: ver, draft: recEmpty(), saved: null, progName: '', fresh: true, loading: true };
    renderRecipe();
    post('/api/recipe', { op: 'get', fid: fid, version: ver }).then(function (r) {
      if (!r || !r.ok || S.rec.fid !== fid || S.rec.ver !== ver) return;
      S.rec.saved = r.recipe || null; S.rec.draft = recClone(r.recipe); S.rec.loading = false; S.rec.fresh = true; renderRecipe(); drawVers();
      var c = $('#recCard'); if (c && c.scrollIntoView) c.scrollIntoView({ block: 'start', behavior: 'smooth' });
    });
  }
  function recNum(x) { x = String(x == null ? '' : x).trim(); return x === '' ? null : Number(x); }
  function recCollect(keepBlank) {
    var d = S.rec.draft || recEmpty(), out = { program: recNum($('#recProg').value), speed_set: recNum($('#recSpeed').value), tools: [], ocr: {}, timing: {} };
    $$('#recTools tr[data-i]').forEach(function (tr) {
      var t = tr.querySelector('[data-k=tool]').value, lo = tr.querySelector('[data-k=lower]').value, hi = tr.querySelector('[data-k=upper]').value;
      if (String(t).trim() !== '' && (keepBlank || String(lo).trim() !== '' || String(hi).trim() !== '')) out.tools.push({ tool: recNum(t), lower: recNum(lo), upper: recNum(hi) });
    });
    $$('#recOcr tr[data-i]').forEach(function (tr) {
      var t = tr.querySelector('[data-k=tool]').value, x = tr.querySelector('[data-k=text]').value;
      if (String(t).trim() !== '' && (keepBlank || x !== '')) out.ocr[('0' + parseInt(t, 10)).slice(-2)] = x;
    });
    $$('#recTiming [data-tk]').forEach(function (i) { var v = recNum(i.value); if (v !== null) out.timing[i.getAttribute('data-tk')] = v; });
    out.reject = $('#recRjOn').checked ? (d.reject || null) : null;
    return out;
  }
  function recKeep() { if (S.rec.draft && !$('#recBody').hidden && S.rec.domKey === S.rec.fid + '|' + S.rec.ver) { var keep = S.rec.draft.reject; S.rec.draft = recCollect(true); if (!S.rec.draft.reject && $('#recRjOn').checked) S.rec.draft.reject = keep; } }
  function renderRecipe() {
    if (!$('#recCard')) return;
    var on = !!(S.rec.fid && S.rec.ver && facOf(S.rec.fid));
    var can = lvl('order.recipe') >= 2, busy = ordBusy();
    $('#recBody').hidden = !on || S.rec.loading;
    $('#recTitle').textContent = '配方' + (on ? '｜' + facLabel(S.rec.fid) + ' / ' + S.rec.ver : '');
    var r = S.rec.saved;
    $('#recMeta').textContent = !on ? '' : (S.rec.loading ? '讀取中…' : (r ? '已存' + (r.saved ? ' ' + r.saved : '') + (r.by ? '（' + r.by + '）' : '') + (r.copied_from ? '，複製自 ' + r.copied_from : '') : '這個版號還沒有配方'));
    $('#recHint').hidden = on;
    ['#btnRecRead', '#btnRecCopy', '#btnRecSave', '#btnRecTool', '#btnRecOcr'].forEach(function (id) { $(id).disabled = !on || !can; });
    $('#btnRecDel').disabled = !on || !can || !r;
    $('#btnRecRead').title = busy ? '採集中也能讀，但讀取會佔用 IV4 通訊一下子' : '';
    if (!on || S.rec.loading) { S.rec.domKey = ''; return; }
    if (!S.rec.fresh) recKeep();
    S.rec.fresh = false; S.rec.domKey = S.rec.fid + '|' + S.rec.ver;
    var d = S.rec.draft || recEmpty();
    if (document.activeElement !== $('#recProg')) $('#recProg').value = d.program == null ? '' : d.program;
    if (document.activeElement !== $('#recSpeed')) $('#recSpeed').value = d.speed_set == null ? '' : d.speed_set;
    $('#recProgName').textContent = S.rec.progName ? '（' + S.rec.progName + '）' : '';
    $('#recProg').disabled = $('#recSpeed').disabled = !can;
    $('#recRjOn').checked = !!d.reject; $('#recRjOn').disabled = !can || !d.reject;
    $('#recRjOn').title = d.reject ? '' : '先按「從 IV4 讀取目前設定」，才會帶入目前的剔除與警報設定';
    $('#recRjText').textContent = d.reject ? '連續 NG ' + d.reject.consec_ng + ' 張、' + d.reject.rate_n + ' 張內 NG 率 ' + d.reject.rate_pct + '%' : '';
    var tmOn = !S.cfg || !S.cfg.timing || S.cfg.timing.recipe !== false;
    $('#recTimingBox').hidden = !tmOn;
    var dis = can ? '' : ' disabled';
    var act = document.activeElement && document.activeElement.closest && document.activeElement.closest('#recTools,#recOcr,#recTiming');
    if (!act) {
      $('#recTools').innerHTML = d.tools.map(function (t, i) {
        return '<tr data-i="' + i + '"><td><input class="in mono" data-k="tool" type="number" min="0" max="64" value="' + t.tool + '"' + dis + '></td>' +
          '<td><input class="in mono" data-k="lower" type="number" value="' + (t.lower == null ? '' : t.lower) + '" placeholder="不改"' + dis + '></td>' +
          '<td><input class="in mono" data-k="upper" type="number" value="' + (t.upper == null ? '' : t.upper) + '" placeholder="不改"' + dis + '></td>' +
          '<td><button class="btn plain small" data-recdel="tools" data-i="' + i + '" type="button"' + dis + '>刪除</button></td></tr>';
      }).join('') || '<tr><td colspan="4" class="muted">沒有界定值（不改）</td></tr>';
      var ok = Object.keys(d.ocr || {}).sort();
      $('#recOcr').innerHTML = ok.map(function (k, i) {
        return '<tr data-i="' + i + '"><td><input class="in mono" data-k="tool" type="number" min="0" max="64" value="' + parseInt(k, 10) + '"' + dis + '></td>' +
          '<td><input class="in" data-k="text" maxlength="32" value="' + esc(d.ocr[k]) + '"' + dis + '></td>' +
          '<td><button class="btn plain small" data-recdel="ocr" data-k2="' + esc(k) + '" type="button"' + dis + '>刪除</button></td></tr>';
      }).join('') || '<tr><td colspan="3" class="muted">沒有基準文字（不改）</td></tr>';
      var tm = d.timing || {};
      $('#recTiming').innerHTML = Object.keys(TIMING_LAB).map(function (k) {
        return '<tr><td class="l">' + TIMING_LAB[k][0] + '（' + TIMING_LAB[k][1] + '）</td><td><input class="in mono" data-tk="' + k + '" inputmode="decimal" style="width:110px" value="' + (tm[k] == null ? '' : tm[k]) + '" placeholder="不改"' + dis + '></td></tr>';
      }).join('');
      $$('[data-recdel]').forEach(function (b) {
        b.onclick = function () {
          recKeep(); b.blur(); var dd = S.rec.draft;   // 焦點留在表格裡會被當成「正在輸入」而不重畫
          if (b.getAttribute('data-recdel') === 'tools') dd.tools.splice(+b.getAttribute('data-i'), 1); else delete dd.ocr[b.getAttribute('data-k2')];
          S.rec.fresh = true; renderRecipe();
        };
      });
    }
  }
  function diffTable(rows) {
    return '<div class="scrollbox both" style="max-height:340px"><table class="t difft"><thead><tr><th class="l">項目</th><th class="l">原本</th><th class="l">改成</th></tr></thead><tbody>' +
      rows.map(function (x) { return '<tr><td class="l">' + esc(x.item) + '</td><td class="l mono">' + esc(x.old) + '</td><td class="l mono chg">' + esc(x.new) + (x.warn ? '<br><span class="muted small">' + esc(x.warn === true ? '' : x.warn) + '</span>' : '') + '</td></tr>'; }).join('') +
      '</tbody></table></div>';
  }
  function recPost(body) {
    return post('/api/recipe', body).then(function (r) {
      if (r && r.orders) { S.ord = r.orders; S.ordRev = r.orders.rev; fillOrderSel(); }
      return r;
    });
  }
  $('#btnRecTool').onclick = function () { recKeep(); var d = S.rec.draft, n = 1; d.tools.forEach(function (t) { if (t.tool >= n) n = t.tool + 1; }); d.tools.push({ tool: Math.min(n, 64), lower: null, upper: null }); S.rec.fresh = true; renderRecipe(); };
  $('#btnRecOcr').onclick = function () { recKeep(); var d = S.rec.draft, n = 1; while (d.ocr[('0' + n).slice(-2)] !== undefined && n < 64) n++; d.ocr[('0' + n).slice(-2)] = ''; S.rec.fresh = true; renderRecipe(); };
  $('#btnRecRead').onclick = function () {
    var b = this; b.disabled = true; b.textContent = '讀取中…';
    recPost({ op: 'read_iv4' }).then(function (r) {
      b.textContent = '從 IV4 讀取目前設定';
      if (r && r.ok) { S.rec.draft = recClone(r.draft); S.rec.progName = r.draft.program_name || ''; S.rec.fresh = true; renderRecipe(); toast('已讀取 IV4 和拍照時機目前設定，確認後按「儲存配方」'); } else renderRecipe();
    }).catch(function () { b.textContent = '從 IV4 讀取目前設定'; renderRecipe(); });
  };
  function recSaveFlow(recipe, label, doSave) {
    recPost({ op: 'diff', fid: S.rec.fid, version: S.rec.ver, recipe: recipe }).then(function (r) {
      if (!r || !r.ok) return;
      if (!r.rows.length) { toast('配方沒有改變，不用儲存'); return; }
      modal(label + '：這次會改這些', '<p class="note">配方「' + esc(facLabel(S.rec.fid) + ' / ' + S.rec.ver) + '」</p>' + diffTable(r.rows) +
        '<p class="note">只是存配方，現在不會寫進 IV4 和 PLC；之後選這個版號時才會套用。</p>',
        [{ text: '取消' }, { text: '確定儲存', cls: 'pri', onClick: function () { doSave(); } }]);
      $('#modal .modal-card').classList.add('wide');
    });
  }
  $('#btnRecSave').onclick = function () {
    var rec = recCollect(false); S.rec.draft = rec; S.rec.fresh = true;
    recSaveFlow(rec, '儲存配方', function () {
      recPost({ op: 'save', fid: S.rec.fid, version: S.rec.ver, recipe: rec }).then(function (r) {
        if (r && r.ok) { S.rec.saved = r.recipe; S.rec.draft = recClone(r.recipe); S.rec.fresh = true; S.vl.dirty = true; renderOrders(); renderRecipe(); toast('配方已儲存'); }
      });
    });
  };
  $('#btnRecDel').onclick = function () {
    confirmBox('刪除配方', '確定刪除「' + facLabel(S.rec.fid) + ' / ' + S.rec.ver + '」的配方？版號本身不會刪除。', function () {
      recPost({ op: 'delete', fid: S.rec.fid, version: S.rec.ver }).then(function (r) { if (r && r.ok) { S.rec.saved = null; S.rec.draft = recEmpty(); S.rec.fresh = true; S.vl.dirty = true; renderOrders(); renderRecipe(); toast('配方已刪除'); } });
    });
  };
  $('#btnRecCopy').onclick = function () {
    var fopts = [];
    S.ord.customers.forEach(function (c) { c.factories.forEach(function (f) { if (f.versions) fopts.push({ id: f.id, label: c.name + (f.name !== NOFAC ? ' ' + f.name : '') }); }); });
    modal('從其他版號複製配方', '<div class="form1"><label>來源的客戶・廠<select class="in" id="rcFac">' + fopts.map(function (x) { return '<option value="' + esc(x.id) + '"' + (x.id === S.rec.fid ? ' selected' : '') + '>' + esc(x.label) + '</option>'; }).join('') + '</select></label>' +
      '<label>來源版號（只列有配方的）<select class="in" id="rcVer"></select></label>' +
      '<p class="note">複製到「' + esc(facLabel(S.rec.fid) + ' / ' + S.rec.ver) + '」。複製後兩份各自獨立。下一步會先列出差異。</p></div>',
      [{ text: '取消' }, { text: '下一步', cls: 'pri', onClick: function () {
        var sf = $('#rcFac').value, sv = $('#rcVer').value; if (!sv) { toast('這個廠沒有可以複製的配方', true); return false; }
        var from = facLabel(sf) + ' / ' + sv;
        post('/api/recipe', { op: 'get', fid: sf, version: sv }).then(function (g) {
          if (!g || !g.ok || !g.recipe) return;
          recSaveFlow(g.recipe, '複製「' + from + '」的配方', function () {
            recPost({ op: 'copy', src_fid: sf, src_version: sv, fid: S.rec.fid, version: S.rec.ver, overwrite: true }).then(function (r) {
              if (r && r.ok) { S.rec.saved = r.recipe; S.rec.draft = recClone(r.recipe); S.rec.fresh = true; S.vl.dirty = true; renderOrders(); renderRecipe(); toast('已複製「' + from + '」的配方'); }
            });
          });
        });
      } }]);
    var fill = function () {
      api(verUrl($('#rcFac').value, '', 'new', 0, 500)).then(function (j) {
        var vs = j.items.filter(function (v) { return v.has_recipe && !($('#rcFac').value === S.rec.fid && v.name === S.rec.ver); });
        $('#rcVer').innerHTML = vs.map(function (v) { return '<option value="' + esc(v.name) + '">' + esc(v.name) + '</option>'; }).join('') || '<option value="">（這個廠沒有配方）</option>';
      });
    };
    $('#rcFac').onchange = fill; fill();
  };
  // 選版號時：這個版號有配方 → 先列出要改的項目，確認後才寫入
  function recOffer(fid, ver) {
    if (!ver || !meFeat('bind_iv4')) return;
    post('/api/recipe', { op: 'plan', fid: fid, version: ver }).then(function (r) {
      if (!r || !r.ok || !r.has) return;
      var name = facLabel(fid) + ' / ' + ver;
      if (!r.rows.length) { toast('「' + name + '」的配方和目前設定一樣，不用改'); return; }
      modal('套用配方？', '<p class="note">版號已切換成「' + esc(name) + '」。這個版號有配方，套用後會改這些：</p>' + diffTable(r.rows) +
        '<p class="note">寫入後會讀回確認。採集中不能套用。</p>',
        [{ text: '只換版號，不套用' }, { text: '套用配方', cls: 'pri', onClick: function () {
          post('/api/recipe', { op: 'apply', fid: fid, version: ver }).then(function (a) {
            if (!a || !a.ok) return;
            var bad = a.results.filter(function (x) { return !x.ok; }).length;
            modal(bad ? '配方套用完成，有 ' + bad + ' 項失敗' : '配方已套用', '<div class="scrollbox both" style="max-height:340px"><table class="t difft"><thead><tr><th style="width:60px">結果</th><th class="l">項目</th><th class="l">說明</th></tr></thead><tbody>' +
              a.results.map(function (x) { return '<tr><td>' + (x.ok ? '<b style="color:#1a7f37">成功</b>' : '<b style="color:#c62828">失敗</b>') + '</td><td class="l">' + esc(x.item) + '</td><td class="l">' + esc(x.msg) + '</td></tr>'; }).join('') +
              '</tbody></table></div>', [{ text: '關閉', cls: 'pri' }]);
            $('#modal .modal-card').classList.add('wide');
          });
        } }]);
      $('#modal .modal-card').classList.add('wide');
    });
  }
  // 照片資料夾檔名（綁客戶＋廠）
  function renderPhotoName(x) {
    if (!$('#photoNameCard')) return;
    var can = lvl('order.recipe') >= 2;
    $('#pnTitle').textContent = '照片資料夾檔名' + (x ? '｜' + facLabel(x.f.id) : '');
    var pn = (x && x.f.photo_name) || {}, cus = pn.mode === 'custom';
    if (!S.pnDirty || S.pnFor !== (x && x.f.id)) {
      $('#pnDef').checked = !cus; $('#pnCus').checked = cus; $('#pnPrefix').value = cus ? pn.prefix : ''; S.pnDirty = false; S.pnFor = x && x.f.id;
    }
    [$('#pnDef'), $('#pnCus'), $('#pnPrefix'), $('#btnPnSave')].forEach(function (el) { el.disabled = !can || !x; });
    pnExample(x);
  }
  function pnExample(x) {
    var d = new Date(), p = function (n) { return ('0' + n).slice(-2); };
    var t = d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '_' + p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds());
    var cur = S.ord.current || {}, ver = (x && cur.fid === x.f.id && cur.version) ? cur.version : '版號';
    $('#pnEx').textContent = !x ? '先點選一個廠' : '例：' + ($('#pnCus').checked ? ($('#pnPrefix').value.trim() || '自訂開頭') + '_' + t : [x.c.name, x.f.name !== NOFAC ? x.f.name : ''].filter(Boolean).join('_') + '_' + ver + '_' + t);
  }
  ['#pnDef', '#pnCus', '#pnPrefix'].forEach(function (id) { $(id).addEventListener('input', function () { S.pnDirty = true; if (id === '#pnPrefix' && $('#pnPrefix').value) $('#pnCus').checked = true; pnExample(facOf(S.ordView.fid)); }); });
  $('#btnPnSave').onclick = function () {
    var x = facOf(S.ordView.fid); if (!x) return;
    var mode = $('#pnCus').checked ? 'custom' : 'default';
    recPost({ op: 'photo_name', fid: x.f.id, mode: mode, prefix: $('#pnPrefix').value.trim() }).then(function (r) {
      if (r && r.ok) { S.pnDirty = false; renderOrders(); toast('照片資料夾檔名已儲存（下一批開始套用）'); }
    });
  };
  function setLog(open, save) {
    S.logOpen = open;  // 事件紀錄改成獨立分頁，不再收合
  }
  $('#btnQuit').onclick = function () {
    confirmBox('結束程式', '確定要結束AOI生產優化系統嗎？記錄中的檔案會自動存檔。', function () {
      post('/api/quit').then(function (r) {
        if (!r || !r.ok) return;
        S.stopped = true;
        setTimeout(function () { document.body.innerHTML = '<p style="padding:40px;font-size:18px">程式已結束，可以關閉這個視窗。</p>'; }, 400);
      });
    });
  };

  // ---------------------------------------------------------------- 記錄檔案
  function fmtSize(n) { return n < 1024 ? n + ' B' : (n < 1048576 ? (n / 1024).toFixed(1) + ' KB' : (n / 1048576).toFixed(1) + ' MB'); }
  function loadFiles() {
    return api('/api/files').then(function (j) {
      S.files = j.files;
      $('#folderTxt').textContent = '儲存位置：' + j.folder;
      var fc = $('#recFC'), ff = $('#recFF'), cv = fc.value, fv = ff.value, vq = $('#recFV').value.trim().toLowerCase();
      fc.innerHTML = '<option value="">全部客戶</option>' + S.ord.customers.map(function (c) { return '<option>' + esc(c.name) + '</option>'; }).join(''); fc.value = cv;
      var cc = S.ord.customers.filter(function (c) { return c.name === fc.value; })[0];
      ff.innerHTML = '<option value="">全部廠</option>' + (cc ? cc.factories.map(function (f) { return '<option>' + esc(f.name) + '</option>'; }).join('') : ''); ff.value = fv; ff.disabled = !cc; fitSel(fc); fitSel(ff);
      var list = j.files.filter(function (f) { var p = f.name.split('_'); return (!fc.value || p[0] === fc.value) && (!ff.value || p[1] === ff.value) && (!vq || f.name.toLowerCase().indexOf(vq) >= 0); });
      $('#fileBody').innerHTML = list.length ? list.map(function (f) {
        return '<tr class="' + (f.recording ? 'rec' : '') + (f.name === S.viewName ? ' sel' : '') + '"><td>' + esc(f.name) + '</td><td>' + (f.recording ? '<b style="color:#a15c00">記錄中</b>' : '已存檔') + '</td><td class="r">' + fmtSize(f.size) + '</td><td>' + esc(f.mtime_text) +
          '</td><td><span class="ops"><button class="btn ' + (f.name === S.viewName ? 'pri' : 'plain') + ' small" data-view="' + esc(f.name) + '">檢視</button><button class="btn plain small" data-save="' + esc(f.name) + '">' + (native() ? '另存新檔' : '下載') + '</button></span></td></tr>';
      }).join('') : '<tr><td colspan="5" class="muted">' + (j.files.length ? '沒有符合篩選的檔案' : '目前還沒有記錄檔案') + '</td></tr>';
      $$('[data-view]').forEach(function (b) { b.onclick = function () { viewFile(b.getAttribute('data-view')); }; });
      $$('[data-save]').forEach(function (b) { b.onclick = function () { saveFile(b.getAttribute('data-save')); }; });
      if (S.viewName && $('#viewAuto').checked) viewFile(S.viewName, true);
    }).catch(function (e) { toast(e.message, true); });
  }
  function viewFile(name, quiet) {
    var first = S.viewName !== name;
    S.viewName = name;
    api('/api/file?name=' + encodeURIComponent(name)).then(function (r) {
      $('#viewer').hidden = false;
      $('#viewTitle').textContent = r.name;
      var rec = S.last && S.last.recording.name === name;
      $('#viewInfo').textContent = '共 ' + r.total + ' 筆' + (r.truncated ? '（只顯示最後 ' + r.rows.length + ' 筆，完整內容請另存新檔）' : '') + (rec ? '　・　記錄中，新資料會自動加到最下面' : '');
      // 客戶、版號只在表格上方顯示一次（CSV 裡每一列照樣有）
      var skip = {}, last = r.rows.length ? r.rows[r.rows.length - 1] : [];
      if (r.header[1] === '客戶' && r.header[2] === '廠' && r.header[3] === '版號') {
        skip = { 1: 1, 2: 1, 3: 1 };
        $('#viewInfo').innerHTML = '<span class="ordtag">客戶 <b>' + esc(last[1] || '（不選）') + '</b>　廠 <b>' + esc(last[2] || '－') + '</b>　版號 <b class="mono">' + esc(last[3] || '（不選）') + '</b></span>　' + esc($('#viewInfo').textContent);
      } else if (r.header[1] === '客戶' && r.header[2] === '版號') {  // 步驟 2 的舊檔（沒有「廠」欄）
        skip = { 1: 1, 2: 1 };
        $('#viewInfo').innerHTML = '<span class="ordtag">客戶 <b>' + esc(last[1] || '（不選）') + '</b>　版號 <b class="mono">' + esc(last[2] || '（不選）') + '</b></span>　' + esc($('#viewInfo').textContent);
      }
      r.header = r.header.filter(function (h, i) { return !skip[i]; });
      r.rows = r.rows.map(function (row) { return row.filter(function (c, i) { return !skip[i]; }); });
      $('#viewHead').innerHTML = '<tr><th class="r">#</th>' + r.header.map(function (h, i) { return '<th' + (i ? ' class="r"' : '') + '>' + esc(h) + '</th>'; }).join('') + '</tr>';
      var off = r.total - r.rows.length;
      $('#viewBody').innerHTML = r.rows.map(function (row, i) { return '<tr><td class="seq r">' + (off + i + 1) + '</td>' + row.map(function (c, k) { return '<td' + (k ? ' class="r mono"' : '') + '>' + esc(c) + '</td>'; }).join('') + '</tr>'; }).join('');
      var box = $('.viewbox');
      if (rec || first) box.scrollTop = rec ? box.scrollHeight : 0;
      if (first) { $$('#fileBody tr').forEach(function (tr) { tr.classList.toggle('sel', tr.cells[0] && tr.cells[0].textContent === name); }); if (!quiet) $('#viewer').scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }
    }).catch(function (e) { if (!quiet) toast(e.message, true); });
  }
  function saveFile(name) {
    if (native()) {
      window.pywebview.api.save_file(name).then(function (p) { if (p) toast('已另存到 ' + p); }).catch(function (e) { toast('另存失敗：' + e, true); });
    } else {
      var a = document.createElement('a'); a.href = '/download?name=' + encodeURIComponent(name); a.download = name; document.body.appendChild(a); a.click(); a.remove();
    }
  }
  $('#btnViewSave').onclick = function () { if (S.viewName) saveFile(S.viewName); };
  $('#btnFiles').onclick = loadFiles;
  $('#recFC').onchange = function () { $('#recFF').value = ''; loadFiles(); }; $('#recFF').onchange = loadFiles; $('#recFV').oninput = function () { clearTimeout(S.rfT); S.rfT = setTimeout(loadFiles, 250); };
  $('#btnFinish').onclick = function () { confirmBox('手動存檔', '確定要現在結束並存檔目前記錄中的檔案嗎？', function () { post('/api/finish').then(loadFiles); }); };
  $('#btnFolder').onclick = function () { if (native()) window.pywebview.api.open_folder(); else toast('請在工業電腦上的程式視窗使用', true); };

  // ---------------------------------------------------------------- 設定
  function getK(obj, k) { var p = k.split('.'), o = obj; for (var i = 0; i < p.length; i++) { if (o == null) return undefined; o = o[p[i]]; } return o; }
  function setK(obj, k, v) { var p = k.split('.'), o = obj; for (var i = 0; i < p.length - 1; i++) { o[p[i]] = o[p[i]] || {}; o = o[p[i]]; } o[p[p.length - 1]] = v; }
  function loadSettings() {
    return loadTypes().then(function (j) {
      S.form = JSON.parse(JSON.stringify(j.config));
      var c = S.form;
      $$('[data-k]').forEach(function (el) {
        var v = getK(c, el.getAttribute('data-k'));
        if (el.type === 'checkbox') el.checked = !!v; else el.value = (v === undefined || v === null) ? '' : v;
        el.classList.remove('err');
      });
      $('#lanUrls').innerHTML = (j.lan_urls || []).map(function (u) { return '<span>' + esc(u) + '</span>'; }).join('') || '<span>-</span>';
      $('#ftpPwShow').textContent = j.ftp_has_password ? '********' : '（未設定，任何密碼都可登入）';
      $$('.admin-edit').forEach(function (el) { el.disabled = S.role !== 'admin'; });
      renderWheels();
      aoiPreview(); recPreview(); applyFieldPerms(); extLoad(c); set43Load(c); applyFieldPerms(); devRefreshAll();
      $('#cfgPath').textContent = '設定檔：' + j.config_path;
      S.editTag = -1; S.editMap = -1; S.insAt = -1; renderTagSet(); renderMap(); resetTagEdit(); resetMapEdit();
      $('#saveMsg').hidden = true;
    }).catch(function (e) { toast(e.message, true); });
  }
  function collect() {
    var c = JSON.parse(JSON.stringify(S.form));
    $$('[data-k]').forEach(function (el) {
      var k = el.getAttribute('data-k'), v;
      if (el.type === 'checkbox') v = el.checked;
      else if (el.hasAttribute('data-devok')) v = devValue(el);
      else { v = el.value.trim(); if (el.classList.contains('up')) v = v.toUpperCase(); if (el.hasAttribute('data-int') && /^-?\d+$/.test(v)) v = parseInt(v, 10); if (el.hasAttribute('data-num') && /^-?\d+(\.\d+)?$/.test(v)) v = parseFloat(v); }
      setK(c, k, v);
    });
    c.chart.decimals = parseInt(c.chart.decimals, 10);
    delete c.timer; delete c.signals; delete c.collect;
    return set43Collect(extCollect(c));
  }
  $('#btnSave').onclick = function () {
    pwHideAll();
    if (S.sub.set === 'perm' || S.sub.set === 'vendor') { saveAuth(); return; }
    var c = collect(), derr = devErrors();
    if (c.plc && (c.plc.poll_ms < 200 || c.plc.poll_ms > 10000 || isNaN(c.plc.poll_ms))) derr.push('取樣週期：要 200～10000 ms');
    if (derr.length) { var m0 = $('#saveMsg'); m0.hidden = false; m0.className = 'msg bad'; m0.innerHTML = '<b>軟元件格式不對（紅框），尚未儲存：</b><br>' + derr.map(esc).join('<br>'); m0.scrollIntoView({ behavior: 'smooth', block: 'center' }); return; }
    api('/api/config', { json: { config: c } }).then(function (r) {
      var m = $('#saveMsg'); m.hidden = false;
      if (r.ok) {
        m.className = 'msg ok'; m.textContent = '設定已儲存並生效。' + (r.restart_needed ? '網頁功能或 Port 的修改要重新啟動程式後才會生效。' : '');
        toast('設定已儲存'); loadSettings().then(function () { $('#saveMsg').hidden = false; });
      } else { m.className = 'msg bad'; m.innerHTML = '<b>設定有錯誤，尚未儲存：</b><br>' + r.errors.map(esc).join('<br>'); m.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
    }).catch(function (e) { toast(e.message, true); });
  };
  $('#btnDiscard').onclick = function () { pwHideAll(); if (S.sub.set === 'perm' || S.sub.set === 'vendor') { loadAuth().then(function () { toast('已還原為目前的設定'); }); return; } loadSettings().then(function () { toast('已還原為目前的設定'); }); };
  $$('[data-browse]').forEach(function (b) {
    b.onclick = function () {
      if (!native()) { toast('請在工業電腦上的程式視窗使用', true); return; }
      var k = b.getAttribute('data-browse');
      window.pywebview.api.browse_folder().then(function (p) { if (p) { $('[data-k="' + k + '"]').value = p; aoiPreview(); } });
    };
  });

  // ================================================================ v4.3 設定頁
  var PLC_MODELS = { iqr: '三菱 iQ-R（R04EN 等）', fx5: '三菱 FX5U／FX5UC', modbus: 'MODBUS（其他廠牌）' };
  var PLC_SHORT = { iqr: '三菱 R04EN', fx5: '三菱 FX5U', modbus: 'MODBUS' };
  var PROTOS = { slmp: 'SLMP（網路線 TCP）', slmpu: 'SLMP（網路線 UDP）', mc1e: 'MC 1E（網路線，舊機種）', mc4c: 'MC 4C（RS-485／RS-232）', mc1c: 'MC 1C（RS-485，舊機種）', mbtcp: 'MODBUS/TCP（網路線）', mbrtu: 'MODBUS/RTU（RS-485／RS-232）' };
  var MODEL_PROTOS = { iqr: ['slmp', 'slmpu', 'mbtcp', 'mc1e', 'mc4c', 'mc1c'], fx5: ['slmp', 'slmpu', 'mbtcp', 'mc1e', 'mc4c', 'mc1c'], modbus: ['mbtcp', 'mbrtu'] };
  var SERIAL = { mc4c: 1, mc1c: 1, mbrtu: 1 };
  function plcs() { return (S.form && S.form.plcs) || []; }
  function plcById(id) { return plcs().filter(function (p) { return p.id === id; })[0]; }
  function splitDev(t) { t = String(t || '').trim(); var i = t.indexOf(':'); return i >= 0 ? [t.slice(0, i), t.slice(i + 1)] : ['', t]; }
  // ---- 軟元件格子：前面先選 PLC（名稱），送出時組成「代號:軟元件」
  function devEnhance() {
    $$('input[data-dev]:not([data-devok])').forEach(function (i) {
      i.setAttribute('data-devok', '1');
      var w = document.createElement('span'); w.className = 'devin';
      i.parentNode.insertBefore(w, i);
      var sel = document.createElement('select'); sel.className = 'in dsel'; sel.setAttribute('aria-label', 'PLC');
      w.appendChild(sel); w.appendChild(i);
      sel.onchange = function () { devCheckEl(i); };
      i.addEventListener('input', function () { devCheckEl(i); });
    });
  }
  function devPlcOpts(sel, cur) {
    var ps = plcs(), html = ps.map(function (p) { return '<option value="' + esc(p.id) + '">' + esc(p.name) + '</option>'; }).join('');
    if (cur && !plcById(cur)) html += '<option value="' + esc(cur) + '">（已刪除：' + esc(cur) + '）</option>';
    if (sel.innerHTML !== html) sel.innerHTML = html;
    fitSel(sel);
  }
  function devFill(i, v) {
    var sel = i.previousElementSibling, a = splitDev(v), pid = a[0] || (plcs()[0] || {}).id || '';
    devPlcOpts(sel, pid); sel.value = pid; i.value = a[1];
    devCheckEl(i);
  }
  function devValue(i) {
    var t = i.value.trim().toUpperCase(); if (!t) return '';
    return (i.previousElementSibling.value || '') + ':' + t;
  }
  function devRefreshAll() { $$('input[data-devok]').forEach(function (i) { var sel = i.previousElementSibling, cur = sel.value; devPlcOpts(sel, cur); sel.value = cur || (plcs()[0] || {}).id; devCheckEl(i); }); }
  // 格式檢查（跟伺服器同一套規則，伺服器儲存時會再檢查一次）
  var MC_BIT = { X: 1, Y: 1, M: 1, L: 1, B: 1, F: 1, SM: 1, SB: 1, S: 1 }, MC_WORD = { D: 1, W: 1, R: 1, ZR: 1, SD: 1, SW: 1, TN: 1, CN: 1 };
  function devCheck(pid, txt, kind) {
    var p = plcById(pid); if (!p) return '請選 PLC';
    txt = String(txt || '').trim().toUpperCase(); if (!txt) return '';
    var wantBit = kind === 'bit' || kind === 'bitw', write = kind === 'bitw' || kind === 'wordw';
    if (p.model === 'modbus') {
      var m = /^([0134])(\d{4,5})$/.exec(txt);
      if (!m) { if (/^[A-Z]/.test(txt)) return ''; return 'MODBUS 要填 0xxxx／1xxxx（位元）或 4xxxx／3xxxx（字）'; }
      var isBit = m[1] === '0' || m[1] === '1';
      if (kind !== 'any' && wantBit !== isBit) return wantBit ? '這格要位元（0xxxx／1xxxx）' : '這格要字（4xxxx／3xxxx）';
      if (write && (m[1] === '1' || m[1] === '3')) return m[1] + 'xxxx 是只讀的，不能寫';
      return '';
    }
    if (p.proto === 'mbtcp' && /^[0134]\d{4,5}$/.test(txt)) { // 三菱走 MODBUS 也可以直接填位址
      var b2 = txt[0] === '0' || txt[0] === '1';
      if (kind !== 'any' && wantBit !== b2) return wantBit ? '這格要位元' : '這格要字';
      return write && (txt[0] === '1' || txt[0] === '3') ? txt[0] + 'xxxx 是只讀的，不能寫' : '';
    }
    var mm = /^(SM|SD|SB|SW|ZR|TN|CN|[XYMLBFSDWR])([0-9A-F]+)$/.exec(txt);
    if (!mm) return '格式不對（例：D100、M10、X17）';
    var dv = mm[1], num = mm[2], bit = !!MC_BIT[dv];
    if (kind !== 'any' && wantBit !== bit) return wantBit ? '這格要位元（X、Y、M、L、B、F、SM）' : '這格要字（D、W、R、ZR、SD）';
    if (dv === 'ZR' && p.model === 'fx5') return 'FX5U 沒有 ZR';
    var hex = (dv === 'X' || dv === 'Y') ? p.model !== 'fx5' : (dv === 'B' || dv === 'W' || dv === 'SB' || dv === 'SW');
    var oct = (dv === 'X' || dv === 'Y') && p.model === 'fx5';
    if (oct && /[89A-F]/.test(num)) return 'FX5U 的 ' + dv + ' 是 8 進位（' + dv + '17 之後是 ' + dv + '20）';
    if (!hex && !oct && /[A-F]/.test(num)) return dv + ' 是 10 進位';
    if (write && dv === 'X') return 'X 是輸入，不能寫';
    if (p.proto === 'mbtcp') {
      var mr = (S.form.device_map || []).filter(function (r) { return r.dev === dv; })[0];
      if (!mr) return 'MODBUS 軟元件分配表沒有 ' + dv;
      if (parseInt(num, oct ? 8 : (hex ? 16 : 10)) >= +mr.count) return '超出 MODBUS 分配（' + dv + ' 共 ' + mr.count + ' 點）';
    }
    if ((p.proto === 'mc1e' || p.proto === 'mc1c') && /^(SM|SD|ZR|L|SB|SW)$/.test(dv)) return (p.proto === 'mc1e' ? 'MC 1E' : 'MC 1C') + ' 不能用 ' + dv;
    return '';
  }
  function devCheckEl(i) {
    var sel = i.previousElementSibling, err = i.value.trim() ? devCheck(sel.value, i.value, i.getAttribute('data-dev')) : (i.hasAttribute('data-blank') ? '' : '');
    i.classList.toggle('err', !!err); sel.classList.toggle('err', !!err); i.title = err || '';
    return err;
  }
  function devErrors() {
    var out = [];
    $$('input[data-devok]').forEach(function (i) {
      if (!i.offsetParent && !i.closest('section.settings')) return;
      var e = devCheckEl(i);
      if (e) { var lab = (i.closest('label') || i.closest('tr') || {}).textContent || ''; out.push((lab.trim().split(/\s/)[0] || i.value) + '：' + e); }
    });
    return out;
  }
  // 選單寬度照最長選項
  var measCtx = document.createElement('canvas').getContext('2d');
  function fitSel(sel) {
    if (!sel || sel.tagName !== 'SELECT') return;
    measCtx.font = '13px "Microsoft JhengHei UI","Noto Sans TC",sans-serif';
    var w = 0; Array.prototype.forEach.call(sel.options, function (o) { w = Math.max(w, measCtx.measureText(o.text).width * 1.06); });
    sel.style.width = Math.ceil(w + 46) + 'px';
  }
  function fitAll() { $$('select.fitw,select.dsel').forEach(fitSel); }

  // ---- 設定頁目錄（每頁左邊，點了跳到那張卡片）
  function buildToc() {
    $$('section.settings').forEach(function (sec) {
      var cards = Array.prototype.filter.call(sec.children, function (c) { return c.classList.contains('card') && !c.hidden; });
      var toc = sec.querySelector(':scope > nav.toc');
      if (cards.length < 3) { if (toc) toc.remove(); sec.classList.remove('hastoc'); return; }
      if (!toc) { toc = document.createElement('nav'); toc.className = 'toc'; sec.insertBefore(toc, sec.firstChild); }
      sec.classList.add('hastoc');
      toc.innerHTML = '<b>本頁目錄</b>' + cards.map(function (c, i) {
        var h = c.querySelector('h2'); c.id = c.id || (sec.id + '-c' + i);
        return '<a data-toc="' + c.id + '">' + esc(h ? h.textContent : '') + '</a>';
      }).join('') + '<span class="muted small">點一下直接跳到那張卡片</span>';
      $$('[data-toc]').forEach(function (a) { a.onclick = function () { var el = document.getElementById(a.getAttribute('data-toc')); if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' }); }; });
    });
  }

  // ---- 連線｜PLC 清單
  function plcCell(p) { return SERIAL[p.proto] ? esc(p.com || '') : esc(p.ip || ''); }
  function plcCell2(p) {
    if (p.proto === 'mbtcp') return esc(p.port) + '／站 ' + esc(p.station);
    if (SERIAL[p.proto]) return '站 ' + esc(p.station) + '・' + esc(p.baud) + (p.proto === 'mc4c' || p.proto === 'mc1c' ? '・格式 ' + esc(p.frame) : '');
    return esc(p.port);
  }
  function renderPlcs() {
    var ro = lvl('conn.plcs') < 2, st = {}; ((S.last && S.last.plcs && S.last.plcs.list) || []).forEach(function (x) { st[x.id] = x; });
    $('#plcBody').innerHTML = plcs().map(function (p, i) {
      var s = st[p.id] || {}, solo = ((S.last || {}).extras || {}).run_mode === 'solo' && s.state === '不使用', state = p.enabled && solo ? '單機模式不連' : !p.enabled ? '不使用' + (/轉傳/.test(p.note || '') ? '（由人機轉傳到 AOI）' : '') : (s.state || '（儲存後連線）');
      var cls = state === '已連線' ? 'st-ok' : (!p.enabled || solo ? 'muted' : (s.state === '離線' ? 'st-off' : 'st-bad'));
      return '<tr><td><input type="checkbox" data-pon="' + i + '"' + (p.enabled ? ' checked' : '') + (ro ? ' disabled' : '') + ' aria-label="使用"></td><td><input type="checkbox" data-pauto="' + i + '"' + (p.auto !== false ? ' checked' : '') + (ro ? ' disabled' : '') + ' aria-label="自動連線"></td>' +
        '<td class="l"><b>' + esc(p.name) + '</b>' + (p.note ? '<span class="muted small">（' + esc(p.note) + '）</span>' : '') + '</td><td>' + esc(PLC_SHORT[p.model] || p.model) + '</td><td>' + esc(PROTOS[p.proto] || p.proto) + '</td><td class="mono">' + plcCell(p) + '</td><td class="mono">' + plcCell2(p) + '</td>' +
        '<td><b class="' + cls + '">● ' + esc(state) + '</b></td><td><span class="ops"><button class="btn plain small" data-ptest="' + i + '" type="button">測試連線</button>' + (ro ? '' : '<button class="btn plain small" data-ped="' + i + '" type="button">修改</button><button class="btn danger small" data-pdel="' + i + '" type="button">刪除</button>') + '</span></td></tr>';
    }).join('') || '<tr><td colspan="9" class="muted">還沒有 PLC，按「＋ 新增 PLC」</td></tr>';
    $('#btnPlcAdd').disabled = ro;
    $$('[data-pon]').forEach(function (c) { c.onchange = function () { plcs()[+c.getAttribute('data-pon')].enabled = c.checked; renderPlcs(); }; });
    $$('[data-pauto]').forEach(function (c) { c.onchange = function () { plcs()[+c.getAttribute('data-pauto')].auto = c.checked; }; });
    $$('[data-ped]').forEach(function (b) { b.onclick = function () { plcDialog(+b.getAttribute('data-ped')); }; });
    $$('[data-ptest]').forEach(function (b) { b.onclick = function () { plcTest(plcs()[+b.getAttribute('data-ptest')], b); }; });
    $$('[data-pdel]').forEach(function (b) {
      b.onclick = function () {
        var i = +b.getAttribute('data-pdel'), p = plcs()[i], used = devUsing(p.id);
        confirmBox('刪除 PLC', '確定刪除「' + p.name + '」？' + (used ? '有 ' + used + ' 個軟元件格子用到它，刪除後要改選別台才能儲存。' : '') + '（按「儲存設定」後才生效）', function () { plcs().splice(i, 1); renderPlcs(); devRefreshAll(); });
      };
    });
  }
  function devUsing(pid) { var n = 0; $$('input[data-devok]').forEach(function (i) { if (i.previousElementSibling.value === pid && i.value.trim()) n++; }); (S.form.tags || []).forEach(function (t) { if (splitDev(t.device)[0] === pid) n++; }); return n; }
  function plcTest(p, btn) {
    if (btn) { btn.disabled = true; btn.textContent = '測試中…'; }
    post('/api/plc/test', { plc: p }).then(function (r) {
      if (btn) { btn.disabled = false; btn.textContent = '測試連線'; }
      var pe = !btn && $('#pdErr'); if (r && pe) pe.textContent = r.ok ? '' : r.msg;
      if (r) toast((r.ok ? '連線成功：' : '連線失敗：') + (r.msg || ''), !r.ok);
    });
  }
  function plcDialog(idx) {
    var isNew = idx < 0, p = isNew ? { id: '', name: '', note: '', model: 'fx5', proto: 'slmp', ip: '192.168.3.', port: 5000, station: 0, enabled: true, auto: true, com: 'COM3', baud: 19200, dfmt: '8-E-1', frame: 5, sum: true } : JSON.parse(JSON.stringify(plcs()[idx]));
    var o = function (obj, cur) { return Object.keys(obj).map(function (k) { return '<option value="' + k + '"' + (String(k) === String(cur) ? ' selected' : '') + '>' + esc(obj[k]) + '</option>'; }).join(''); };
    var arr = function (a, cur) { var x = {}; a.forEach(function (v) { x[v] = v; }); return o(x, cur); };
    modal(isNew ? '新增 PLC' : '修改 PLC', '<div class="form2">' +
      '<label>名稱<input class="in" id="pdName" maxlength="20" value="' + esc(p.name) + '"></label>' +
      '<label>說明（可空白）<input class="in" id="pdNote" maxlength="40" value="' + esc(p.note || '') + '"></label>' +
      '<label>種類<select class="in" id="pdModel">' + o(PLC_MODELS, p.model) + '</select></label>' +
      '<label>通訊協定<select class="in" id="pdProto"></select></label>' +
      '<label class="pnet">IP<input class="in mono" id="pdIp" value="' + esc(p.ip || '') + '"></label>' +
      '<label class="pnet">埠號<input class="in mono" id="pdPort" value="' + esc(p.port || '') + '"></label>' +
      '<label class="pser">串列埠<select class="in" id="pdCom">' + arr(['COM1', 'COM2', 'COM3', 'COM4', 'COM5', 'COM6', 'COM7', 'COM8'], p.com) + '</select></label>' +
      '<label>站號<input class="in mono" id="pdSt" value="' + esc(p.station) + '"></label>' +
      '<label class="pser">鮑率<select class="in" id="pdBaud">' + arr(['9600', '19200', '38400', '57600', '115200'], p.baud) + '</select></label>' +
      '<label class="pser">資料格式<select class="in" id="pdFmt">' + arr(['8-N-1', '8-E-1', '8-O-1', '8-N-2', '7-E-1', '7-O-1'], p.dfmt) + '</select></label>' +
      '<label class="pmc">報文格式<select class="in" id="pdFrame"></select></label>' +
      '<label class="pmc">和校驗<select class="in" id="pdSum"><option value="1"' + (p.sum !== false ? ' selected' : '') + '>有</option><option value="0"' + (p.sum === false ? ' selected' : '') + '>無</option></select></label>' +
      '<label class="inline"><input type="checkbox" id="pdOn"' + (p.enabled ? ' checked' : '') + '> 使用</label><label class="inline"><input type="checkbox" id="pdAuto"' + (p.auto !== false ? ' checked' : '') + '> 自動連線</label>' +
      '</div><p class="note" id="pdHint"></p><p class="err" id="pdErr"></p>',
      [{ text: '測試連線', onClick: function () { plcTest(read(), null); return false; } }, { text: '取消' }, { text: '儲存', cls: 'pri', onClick: function () {
        var x = read(); if (!x.name) { $('#pdErr').textContent = '請填名稱'; return false; }
        if (plcs().some(function (q, k) { return k !== idx && q.name === x.name; })) { $('#pdErr').textContent = '名稱重複'; return false; }
        if (isNew) { var base = 'p', n = 1; while (plcById(base + n)) n++; x.id = base + n; plcs().push(x); } else plcs()[idx] = x;
        renderPlcs(); devRefreshAll(); toast('PLC 已' + (isNew ? '新增' : '修改') + '，按「儲存設定」生效');
      } }]);
    $('#modal .modal-card').classList.add('wide');
    var sync = function () {
      var m = $('#pdModel').value, cur = $('#pdProto').value || p.proto, ps = MODEL_PROTOS[m];
      if (ps.indexOf(cur) < 0) cur = ps[0];
      $('#pdProto').innerHTML = ps.map(function (k) { return '<option value="' + k + '"' + (k === cur ? ' selected' : '') + '>' + PROTOS[k] + '</option>'; }).join('');
      var pr = $('#pdProto').value, ser = !!SERIAL[pr], mc = pr === 'mc4c' || pr === 'mc1c';
      $$('.form2 .pnet').forEach(function (e) { e.hidden = ser; }); $$('.form2 .pser').forEach(function (e) { e.hidden = !ser; }); $$('.form2 .pmc').forEach(function (e) { e.hidden = !mc; });
      var fr = pr === 'mc1c' ? { 4: '格式 4（ASCII＋CR LF）', 1: '格式 1（ASCII）' } : { 5: '格式 5（二進位，建議）', 4: '格式 4（ASCII＋CR LF）', 1: '格式 1（ASCII）' };
      var fv = $('#pdFrame').value || p.frame; if (!fr[fv]) fv = pr === 'mc1c' ? 4 : 5;
      $('#pdFrame').innerHTML = o(fr, fv);
      if (!$('#pdPort').dataset.touched) $('#pdPort').value = pr === 'mbtcp' ? (p.proto === 'mbtcp' ? p.port : 502) : (pr === 'slmp' || pr === 'slmpu' || pr === 'mc1e' ? (p.proto === pr || (/^slmp/.test(pr) && /^slmp/.test(p.proto)) ? p.port : 5000) : $('#pdPort').value);
      $('#pdHint').textContent = mc ? '三菱走串列埠用 MC 協定：FX5U 用內建 RS-485 埠或加 FX5-485-BD／FX5-485ADP；iQ-R 要加 C24 序列通訊模組。GX Works3 那邊的協定格式選「MC 協定」，站號、鮑率、資料格式、和校驗要跟這裡一樣。1C 不能用格式 5。'
        : (pr === 'mbrtu' ? 'RTU 走串列埠，不用 IP；同一條 RS-485 線可接多台，用站號區分。' : (pr === 'slmp' ? 'GX Works3 要在「對象設備連接配置設置」加一個 SLMP 連接設備（TCP、埠號跟這裡一樣），寫入後 PLC 要斷電重開。一個 TCP 設備只給一個程式用。' : (pr === 'slmpu' ? 'GX Works3 要在「對象設備連接配置設置」加一個 SLMP 連接設備（UDP、埠號跟這裡一樣），傳感器‧設備那欄的 IP 填這台電腦的 IP，寫入後 PLC 要斷電重開。' : (pr === 'mbtcp' ? ($('#pdModel').value === 'modbus' ? 'MODBUS/TCP 預設埠 502；站號（Unit ID）照對方設定。' : 'GX Works3 要在「對象設備連接配置設置」加一個 MODBUS/TCP 連接設備（預設埠 502），寫入後 PLC 要斷電重開。點位照樣填 D100、M10，不用換算。' + ($('#pdModel').value === 'iqr' ? 'R04EN 要接網路部的埠（P1），CPU 部的埠不能當 MODBUS 從站；參數裡的 MODBUS 軟元件分配要跟「設定 › 連線 › 進階：MODBUS 軟元件分配」一樣。' : '')) : 'MC 1E 是舊機種用的格式；新機種請用 SLMP。'))));
    };
    $('#pdPort').oninput = function () { this.dataset.touched = '1'; };
    $('#pdModel').onchange = sync; $('#pdProto').onchange = sync; sync();
    function read() {
      var pr = $('#pdProto').value;
      return { id: p.id, name: $('#pdName').value.trim(), note: $('#pdNote').value.trim(), model: $('#pdModel').value, proto: pr,
        ip: $('#pdIp').value.trim(), port: parseInt($('#pdPort').value, 10) || 0, station: parseInt($('#pdSt').value, 10) || 0,
        com: $('#pdCom').value, baud: parseInt($('#pdBaud').value, 10), dfmt: $('#pdFmt').value, frame: parseInt($('#pdFrame').value, 10) || 5, sum: $('#pdSum').value === '1',
        enabled: $('#pdOn').checked, auto: $('#pdAuto').checked, word_order: p.word_order || 'low_first' };
    }
  }
  $('#btnPlcAdd').onclick = function () { plcDialog(-1); };

  // ---- 即時數據｜指示燈、點位
  function renderIo(c) {
    var it = [['', '#facc15', '黃', '觸發', '軟體（每取樣一次閃一下）'], ['', '#2563eb', '藍', '採集', '軟體（採集中亮）'], ['alarm_lamp', '#dc2626', '紅', '異常', '']];
    $('#ioBody').innerHTML = it.map(function (x, i) {
      return '<tr><td>' + (i + 1) + '</td><td><span class="ldot" style="background:' + x[1] + '"></span>' + x[2] + '</td><td class="l">' + x[3] + '</td><td>' + (x[0] ? '<input class="in up" data-k="io.' + x[0] + '" data-dev="bit" style="width:90px">' : '<span class="muted">' + x[4] + '</span>') + '</td></tr>';
    }).join('');
  }
  var LAMPS = [['lamp_alarm', 'ALARM', 'red'], ['lamp_run', '啟動', 'green']];
  var LCOL = { red: '紅', blue: '藍', orange: '橘', green: '綠', yellow: '黃', white: '白' };
  function renderAoiLamps(c) {
    var nm = (c.aoi && c.aoi.lamp_names) || {}, col = (c.aoi && c.aoi.lamp_colors) || {};
    $('#aoiLampBody').innerHTML = LAMPS.map(function (x, i) {
      return '<tr><td>' + (i + 1) + '</td><td><select class="in fitw" data-lcol="' + x[0] + '">' + Object.keys(LCOL).map(function (k) { return '<option value="' + k + '"' + ((col[x[0]] || x[2]) === k ? ' selected' : '') + '>' + LCOL[k] + '</option>'; }).join('') + '</select></td>' +
        '<td class="l"><input class="in" data-lname="' + x[0] + '" maxlength="8" style="width:120px" value="' + esc(nm[x[0]] || x[1]) + '"></td><td>' + (x[0] === 'lamp_run' ? '<span class="muted">跟「開始檢查」同一點</span>' : '<input class="in up" data-k="aoi.' + x[0] + '" data-dev="bit" style="width:90px">') + '</td></tr>';
    }).join('');
  }
  function applyLampNames(c) {
    var nm = (c && c.aoi && c.aoi.lamp_names) || {}, col = (c && c.aoi && c.aoi.lamp_colors) || {};
    var ids = { lamp_alarm: '#lampAAlarm', lamp_run: '#lampARun' };
    LAMPS.forEach(function (x) { var l = $(ids[x[0]]); if (!l) return; l.setAttribute('data-color', col[x[0]] || x[2]); l.nextElementSibling.textContent = nm[x[0]] || x[1]; });
  }
  // ---- 公共｜班別、OEE 計畫停機、備份
  function renderShiftSet(c) {
    var sh = c.shift || {}, ro = lvl('prod.shift') < 2, dis = ro ? ' disabled' : '';
    var list = (sh.list || []).slice(); while (list.length < 3) list.push({ name: '', start: '', end: '', on: false });
    $('#shiftBody').innerHTML = list.slice(0, 3).map(function (x, i) {
      return '<tr><td>' + (i + 1) + '</td><td><input class="in" data-sh="' + i + '" data-sk="name" maxlength="10" style="width:120px" value="' + esc(x.name) + '"' + dis + '></td><td><input class="in mono" data-sh="' + i + '" data-sk="start" style="width:80px" value="' + esc(x.start) + '"' + dis + '></td><td><input class="in mono" data-sh="' + i + '" data-sk="end" style="width:80px" value="' + esc(x.end) + '"' + dis + '></td>' +
        '<td><label class="inline"><input type="checkbox" data-sh="' + i + '" data-sk="on"' + (x.on !== false ? ' checked' : '') + dis + '> 使用</label></td></tr>';
    }).join('');
  }
  function renderPlanned(c) {
    var rs = (c.downtime && c.downtime.reasons) || [], pl = (c.oee && c.oee.planned) || [], ro = lvl('prod.oee') < 2;
    $('#oeePlanned').innerHTML = rs.map(function (r) { return '<label class="inline"><input type="checkbox" data-plan="' + esc(r) + '"' + (pl.indexOf(r) >= 0 ? ' checked' : '') + (ro ? ' disabled' : '') + '> ' + esc(r) + '</label>'; }).join('') || '<span class="muted small">先在「停機紀錄」加停機原因</span>';
  }
  function loadBackups() {
    if (lvl('data.backup') < 1) return;
    api('/api/backups').then(function (j) {
      S.bks = j.list || [];
      var l = j.last; $('#bkLast').textContent = l ? (l.time || '') + '　' + (l.ok === false ? '失敗：' + (l.error || '') : '成功' + (l.size ? '（' + fmtSize(l.size) + '）' : '')) : '還沒有備份';
    }).catch(function () {});
  }
  $('#btnBkNow').onclick = function () { var b = this; b.disabled = true; post('/api/backup/now').then(function (r) { b.disabled = false; if (r && r.ok) { toast('已備份'); loadBackups(); } }); };
  $('#btnBkRestore').onclick = function () {
    api('/api/backups').then(function (j) {
      var ls = j.list || []; if (!ls.length) { toast('還沒有備份可以還原', true); return; }
      modal('從備份還原', '<div class="form1"><label>選擇備份<select class="in" id="rbName">' + ls.map(function (b) { return '<option value="' + esc(b.name) + '">' + esc(b.label || b.name) + (b.size ? '（' + fmtSize(b.size) + '）' : '') + '</option>'; }).join('') + '</select></label>' +
        '<div class="row"><label class="inline"><input type="checkbox" data-rb="settings" checked> 設定</label><label class="inline"><input type="checkbox" data-rb="auth" checked> 帳號與權限</label><label class="inline"><input type="checkbox" data-rb="orders" checked> 客戶與配方</label></div>' +
        '<p class="note">還原前會先把目前的設定另存一份。所有人會被登出。請輸入「還原」兩個字才執行。</p><input class="in" id="rbWord" placeholder="還原"></div>',
        [{ text: '取消' }, { text: '還原', cls: 'bad', onClick: function () {
          var parts = $$('[data-rb]').filter(function (x) { return x.checked; }).map(function (x) { return x.getAttribute('data-rb'); });
          post('/api/backup/restore', { name: $('#rbName').value, parts: parts, confirm: $('#rbWord').value.trim() }).then(function (r) { if (r && r.ok) { closeModal(); toast('已還原：' + (r.restored || []).join('、')); setTimeout(function () { location.reload(); }, 1200); } });
          return false;
        } }]);
    });
  };
  // ---- AOI｜拍照時機
  // 第 5 欄：main＝要量的、auto＝自動計算打開時不能改、adv＝進階、學＝光電自己學（不用填）
  var TM = [['cam_dist', '光電到相機距離', 'mm', 'write', 'main'], ['pitch', '拍攝間距', 'mm', 'write', 'auto'], ['comp_ms', '車速補償時間', 'ms', 'write', 'adv'], ['min_on', '光電最短 ON 長度', 'mm', 'write', 'auto'], ['long_on', '糊面長度容許誤差（±）', 'mm', 'write', 'adv'], ['learned', '學到的紙距', 'mm', 'read'], ['trig_w', '觸發寬度', 'mm', 'write', 'auto'], ['flap_len', '糊面長度基準（自動學、自動寫）', 'mm', 'write', 'learn'], ['flap_now', '這張量到的糊面長度', 'mm', 'read']];
  function renderTiming(c) {
    var t = c.timing || {}, it = t.items || {}, ro = lvl('aoi.timing') < 2, dis = ro ? ' disabled' : '';
    var box = function (x) {
      return '<label>' + x[1] + '（' + x[2] + '）<input class="in mono" data-tmv="' + x[0] + '" inputmode="decimal" style="width:100px" value="' + esc((it[x[0]] || {}).value == null ? '' : it[x[0]].value) + '"' + dis + '></label>';
    };
    $('#tmMain').innerHTML = TM.filter(function (x) { return x[4] === 'main'; }).map(box).join('');
    $('#tmVals').innerHTML = TM.filter(function (x) { return x[4] === 'auto' || x[4] === 'adv'; }).map(box).join('');
    $('#tmAuto').innerHTML = [['tmFov', '視野（送紙方向）'], ['tmPitch', '拍攝間距'], ['tmShots', '一張紙拍幾張'], ['tmFlap', '糊面長度（光電量）'], ['tmLearned', '紙距（光電量）'], ['tmMinPitch', '最小紙距'], ['tmProc', 'IV4 處理時間']].map(function (x) { return '<label>' + x[1] + '<span class="static mono" id="' + x[0] + '">-</span></label>'; }).join('');
    var typ = function (k, cur) { return ['int16', 'uint16', 'int32', 'uint32', 'float32'].map(function (x) { return '<option value="' + x + '"' + (x === cur ? ' selected' : '') + '>' + esc(S.typeLabels[x] || x) + '</option>'; }).join(''); };
    $('#tmDevBody').innerHTML = TM.map(function (x) {
      var d = it[x[0]] || {};
      return '<tr><td class="l">' + x[1] + '</td><td>' + (x[3] === 'write' ? '寫入' : '讀取') + '</td><td><input class="in up" data-tmd="' + x[0] + '" data-dev="' + (x[3] === 'write' ? 'wordw' : 'word') + '" style="width:90px"' + dis + '></td>' +
        '<td><select class="in fitw" data-tmt="' + x[0] + '"' + dis + '>' + typ(x[0], d.type || 'float32') + '</select></td><td><input class="in" data-tmdec="' + x[0] + '" style="width:50px" value="' + esc(d.dec == null ? 1 : d.dec) + '"' + dis + '></td></tr>';
    }).join('') + '<tr id="tmLogRow"><td class="l">每張紙紀錄（起點，共 136 字，含漏觸發）</td><td>讀取</td><td><input class="in up" id="tmLogDev" data-dev="word" style="width:90px"' + dis + '></td><td>-</td><td>-</td></tr>';
    $('#tmLast').textContent = t.last_write ? '上次寫入 ' + t.last_write : '還沒寫入過';
    $('#btnTmWrite').disabled = $('#btnTmRead').disabled = ro && lvl('aoi.timing') < 1;
    $$('[data-tmv]').forEach(function (i) { i.oninput = tmCalc; });
    ['timing.proc_ms', 'timing.fov', 'timing.overlap', 'timing.cam_h', 'timing.cam_side', 'timing.auto'].forEach(function (k) { var e = $('[data-k="' + k + '"]'); if (e) { e.oninput = tmCalc; e.onchange = tmCalc; } });
  }
  function flapText(f) {
    if (!f || (f.ref == null && f.now == null && !f.n)) return '還沒有紙經過';
    if (f.ref == null) return '學習中 ' + f.n + '/' + f.need + (f.now != null ? '（這張 ' + f.now.toFixed(1) + '）' : '');
    return '基準 ' + f.ref.toFixed(1) + (f.now != null ? '　這張 ' + f.now.toFixed(1) : '') + ' mm' + (f.warned ? '（變了！換單請按重新學）' : '');
  }
  $('#btnFlap').onclick = function () { confirmBox('重新學糊面長度', '換單時按。接下來連續 5 張一樣的長度會當成新的基準；學好之前照樣拍照，只是先不判長短。', function () { post('/api/flap/relearn').then(function (r) { if (r && r.ok) toast('開始重新學'); }); }); };
  function tmCalc() {
    var v = function (k) { var e = $('[data-tmv="' + k + '"]'); return e ? parseFloat(e.value) : NaN; };
    var g = function (k) { return parseFloat(($('[data-k="' + k + '"]') || {}).value); };
    var s = S.last || {}, ch = s.chart || {}, sp = s.speed || {}, lin = ch.live, circ = sp.circ || 953;
    var pcs = lin != null ? lin * 1000 / circ : null, mmPerMs = lin != null ? lin / 60 : null;  // m/min → mm/ms
    var ex = s.extras || {}, fl = ex.flap || {}, au = $('[data-k="timing.auto"]').checked, side = $('[data-k="timing.cam_side"]').value === 'short' ? [16, 888] : [22, 1184];
    var h = g('timing.cam_h'), ov = g('timing.overlap'), hOk = h >= 50 && h <= 3000; if (isNaN(ov)) ov = 10;
    if (au && hOk) {      // 跟 core.auto_timing 同一個算法：IV4-G500CA 視野按高度直線推算
      var fv = Math.round((side[0] + (h - 50) * (side[1] - side[0]) / 2950) * 10) / 10;
      $('[data-k="timing.fov"]').value = fv; var kk = fl.ref ? Math.max(1, Math.ceil(fl.ref / Math.max(1, fv - ov))) : 0;
      $('[data-tmv="pitch"]').value = Math.max(10, kk ? Math.round(fl.ref / kk * 10) / 10 : Math.floor(fv / 1.5 * 10) / 10);
      $('[data-tmv="min_on"]').value = 5; $('[data-tmv="trig_w"]').value = 2;
    }
    var ro = lvl('aoi.timing') < 2;
    ['[data-k="timing.fov"]', '[data-tmv="pitch"]', '[data-tmv="min_on"]', '[data-tmv="trig_w"]'].forEach(function (q) { $(q).setAttribute('data-lock', au ? '1' : ''); $(q).disabled = ro || au; });
    var proc = ex.ptime || g('timing.proc_ms') || 14, fov = g('timing.fov') || 93, pitch = v('pitch');
    var hi = fov - ov, flap = fl.ref || fl.now || 350, ppm = pcs != null && pcs > 0 ? pcs : 400;
    var n = isNaN(pitch) || pitch <= 0 ? null : 2 + Math.max(0, Math.min(14, Math.floor((flap - pitch / 2) / pitch)));
    var need = n != null ? n * proc : null, per = 60000 / ppm;   // 一張紙要處理多久、一張紙有多少時間
    $('#tmFov').textContent = au && !hOk ? '高度要 50～3000' : fov.toFixed(1) + ' mm'; $('#tmPitch').textContent = isNaN(pitch) ? '-' : pitch + ' mm'; $('#tmShots').textContent = n == null ? '-' : n + ' 張';
    $('#tmFlap').textContent = flapText(fl); $('#tmProc').textContent = proc + ' ms' + (ex.ptime ? '（IV4 傳來的）' : '（還沒收到，先用這個算）');
    var gap = n == null ? 0 : flap - (n - 2) * pitch, okGap = gap <= fov;     // 最後一張糊面到後角隔多遠
    var okHi = !isNaN(pitch) && pitch <= hi, okT = need != null && need <= per * 0.8;
    $('#tmCalc').innerHTML = (pcs != null && lin > 0 ? '目前車速 ' + Math.round(pcs) + ' 張/分：' : '車速 0（停機中），用 400 張/分試算：') +
      '拍攝間距上限 <b>' + hi.toFixed(1) + ' mm</b>（視野 ' + fov + ' − 重疊 ' + ov + '）' +
      (isNaN(pitch) ? '' : (okHi ? '　<span class="st-ok">✓ ' + pitch.toFixed(1) + ' mm</span>' : '　<b class="st-bad">✗ ' + pitch.toFixed(1) + ' mm 太大，照片之間會有沒拍到的地方</b>')) + '<br>' +
      (n != null && !okGap ? '<b class="st-bad">✗ 最後一張糊面到後角隔 ' + gap.toFixed(0) + ' mm，比視野大，中間有 ' + (gap - fov).toFixed(0) + ' mm 沒拍到</b><br>' : '') +
      (need == null ? '' : '糊面 ' + (fl.ref || fl.now ? Number(flap).toFixed(1) : flap + '（還沒量到，先用這個算）') + ' mm：一張紙拍 <b>' + n + '</b> 張 × IV4 處理 ' + proc + ' ms ＝ <b>' + need.toFixed(0) + ' ms</b>，一張紙有 ' + per.toFixed(0) + ' ms　' +
        (okT ? '<span class="st-ok">✓ 來得及（IV4 要開「後台拍攝：緩衝 10 張」）</span>' : '<b class="st-bad">✗ 來不及：拍攝間距加大、縮短 IV4 處理時間，或相機裝高</b>'));
  }
  $('#btnTmRead').onclick = function () {
    api('/api/timing').then(function (j) {
      var v = j.values || {};
      TM.forEach(function (x) { var e = $('[data-tmv="' + x[0] + '"]'); if (e && v[x[0]] != null) e.value = v[x[0]]; });
      $('#tmLearned').textContent = v.learned != null ? Number(v.learned).toFixed(1) : '-'; $('#tmMinPitch').textContent = v.learned != null ? (v.learned * 0.75).toFixed(1) + ' mm' : '-';
      drawRoad(j.road); tmCalc(); toast('已從 PLC 讀取目前值（還沒存，要按「儲存設定」）');
    }).catch(function (e) { toast(e.message, true); });
  };
  $('#btnTmWrite').onclick = function () {
    confirmBox('拍照時機寫入 PLC', '要把「已儲存」的拍照時機寫進 PLC 嗎？（畫面上改了還沒按「儲存設定」的不會寫）', function () {
      post('/api/timing/write').then(function (r) {
        if (!r || !r.ok) return;
        var bad = r.results.filter(function (x) { return !x.ok; });
        toast(r.results.length ? (bad.length ? '寫入失敗：' + bad.map(function (x) { return x.item + '（' + x.error + '）'; }).join('、') : '已寫入 PLC：' + r.results.map(function (x) { return x.item + ' ' + x.value; }).join('、')) : '沒有可寫的項目', !!bad.length);
        loadSettings();
      });
    });
  };
  // ---- AOI｜線速度校正係數（直接輸入、直接寫）
  function lgShow(j) {
    $('#lgPlc').textContent = j.plc == null ? '-' : String(j.plc);
    $('#lgLast').textContent = j.last_write ? '上次寫入 ' + j.last_write : '還沒寫入過';
  }
  function lgRefresh() { return api('/api/lsgain').then(function (j) { lgShow(j); return j; }); }
  $('#btnLgRead').onclick = function () {
    lgRefresh().then(function (j) { if (j.plc == null) { toast('讀不到 PLC 的係數（沒連線或沒設定軟元件）', true); return; } $('#lgVal').value = j.plc; toast('已從 PLC 讀取目前係數'); }).catch(function (e) { toast(e.message, true); });
  };
  $('#btnLgWrite').onclick = function () {
    var v = Number($('#lgVal').value.trim());
    if ($('#lgVal').value.trim() === '' || !isFinite(v)) { toast('校正係數要填數字', true); return; }
    lgRefresh().then(function (j) {
      if (!j.dev) { toast('線速度校正係數沒有設定軟元件', true); return; }
      if (v < j.min || v > j.max) { toast('校正係數 ' + v + ' 超出上下限 ' + j.min + '～' + j.max, true); return; }
      confirmBox('線速度校正寫入 PLC', '把校正係數 ' + (j.plc == null ? '-' : j.plc) + ' 改成 ' + v + '，寫到 ' + j.dev + '？線速度和車速補償會馬上跟著變。', function () {
        post('/api/lsgain/write', { value: v }).then(function (r) {
          if (!r || !r.ok) return;
          [S.cfg, S.form].forEach(function (x) { if (x && x.lsgain) { x.lsgain.value = r.value; x.lsgain.last_write = r.last_write; } });
          $('#lgVal').value = r.value; toast('已寫入 PLC：' + r.value); setTimeout(function () { lgRefresh().catch(function () {}); }, 1500);
        });
      });
    }).catch(function (e) { toast(e.message, true); });
  };
  // ---- 運轉模式：單機／連線（按儲存設定才生效）
  function modeDraw() {
    var v = $('#runMode').value;
    $$('.modebtn').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-rm') === v); });
    var ex = (S.last && S.last.extras) || {}, sk = ex.skipped || [];
    $('#rmInfo').textContent = v !== ex.run_mode ? '要按「儲存設定」才會切換。' + (v === 'solo' ? '其他 PLC 的設定都會留著，切回連線就恢復。' : '') :
      (v === 'solo' ? (sk.length ? '單機模式不讀這些別台 PLC 的點：' + sk.join('、') + '。有 ⚠ 的一定要改成 AOI 這台。' : '只連 AOI 這台，其他 PLC 的設定留著沒有刪。') : '要連哪幾台，在下面「PLC 清單」選「使用」。');
  }
  $$('.modebtn').forEach(function (b) { b.onclick = function () { $('#runMode').value = b.getAttribute('data-rm'); modeDraw(); }; });
  $('#btnGoTags').onclick = function () { $('#sub-set .pills a[data-sub="data"]').click(); setTimeout(function () { $('#tagEdit').scrollIntoView({ block: 'center' }); }, 150); };
  function roadDevVis() { $('#roadDevBox').hidden = $('[data-k="road.paper_src"]').value !== 'plc'; }
  $('[data-k="road.paper_src"]').addEventListener('change', roadDevVis);
  function drawRoad(r) {
    if (!r) return;
    $('#roadPaper').textContent = r.paper != null ? Number(r.paper).toFixed(1) + ({ version: '（版號）', plc: '（PLC）', learned: '（AOI 量到的紙距推算）' }[r.src] || '') : '版號沒設紙幅';
    $('#tmLearned') && r.learned != null && ($('#tmLearned').textContent = Number(r.learned).toFixed(1));
    var d = parseFloat(($('[data-k="road.distance"]') || {}).value) || r.distance, g = parseFloat(($('[data-k="road.gap"]') || {}).value) || r.gap;
    if (r.paper != null) { var p = Number(r.paper) + g, n = d / p; $('#roadCalc').innerHTML = '路上的紙張數 ＝ 距離 ÷（紙幅＋紙間隙）＝ ' + d.toFixed(1) + ' ÷（' + Number(r.paper).toFixed(1) + '＋' + g.toFixed(1) + '）＝ ' + d.toFixed(1) + ' ÷ ' + p.toFixed(1) + ' ＝ ' + n.toFixed(1) + ' → 路上約 <b>' + Math.round(n) + ' 張</b>'; }
    else $('#roadCalc').textContent = '目前版號沒有紙幅，也還沒量到紙距，路上張數先不扣。';
  }
  // ---- AOI｜位置 → 工具
  var TOOLS = [['01', 'M_Area 糊面'], ['02', 'F_Edge 前邊緣'], ['03', 'F_Area 前面積'], ['04', 'B_Edge 後邊緣'], ['05', 'B_Area 後面積']];
  var ORD = { first: '每張紙第 1 張', middle: '第 2 張 ～ 倒數第 2 張', last: '每張紙最後 1 張' };
  function renderToolMap(c) {
    var t = c.tools || {}, rows = t.rows || [], ro = lvl('aoi.tools') < 2, dis = ro ? ' disabled' : '';
    var list = S.toolList || TOOLS;
    $('#toolsOn').checked = !!t.enabled; $('#toolsOn').disabled = ro;
    $('#toolsHead').innerHTML = '<tr><th class="l">位置名稱</th><th>拍照順序</th>' + list.map(function (x) { return '<th>' + esc(x[0] + ' ' + x[1]) + '</th>'; }).join('') + '</tr>';
    $('#toolsBody').innerHTML = rows.map(function (r, i) {
      var ts = (r.tools || []).map(function (x) { return ('0' + parseInt(x, 10)).slice(-2); });
      return '<tr><td class="l"><input class="in" data-tr="' + i + '" maxlength="8" style="width:90px" value="' + esc(r.name) + '"' + dis + '></td><td>' + esc(ORD[r.order] || r.order) + '</td>' +
        list.map(function (x) { return '<td><input type="checkbox" data-tt="' + i + '" value="' + x[0] + '"' + (ts.indexOf(x[0]) >= 0 ? ' checked' : '') + dis + ' aria-label="' + esc(r.name + ' ' + x[0]) + '"></td>'; }).join('') + '</tr>';
    }).join('');
  }
  $('#btnToolsRead').onclick = function () {
    iv4('scan').then(function (tl) {
      if (!tl || !tl.length) { toast('IV4 沒有回應工具清單（要先連線 IV4）', true); return; }
      var notes = (S.last && S.last.aoi && S.last.aoi.notes) || {};
      S.toolList = tl.filter(function (x) { return x.tool > 0; }).map(function (x) { var k = ('0' + x.tool).slice(-2); return [k, notes[k] || notes[x.tool] || '工具 ' + k]; });
      var c = collect(); renderToolMap(c); $('#toolsInfo').textContent = '讀到 ' + S.toolList.length + ' 個工具（名稱用「相機設定」頁自訂的類型）';
    }).catch(function (e) { toast(e.message, true); });
  };
  // ---- 機台異常設定
  function plcName(id) { var p = plcById(id); return p ? p.name : id; }
  function renderAlarmSet(c) {
    var a = c.alarm || {}, ro = lvl('alarm.list') < 2, dis = ro ? ' disabled' : '';
    S.alSrc = JSON.parse(JSON.stringify(a.sources || [])); S.alList = JSON.parse(JSON.stringify(a.list || [])); S.alRst = JSON.parse(JSON.stringify(a.resets || []));
    while (S.alRst.length < 3) S.alRst.push({ on: false, name: '', dev: '', ms: 500 });
    drawSrc(); drawAlList(); drawRst();
    $('#btnSrcAdd').disabled = $('#btnAlAdd').disabled = $('#btnAlImport').disabled = ro;
  }
  function drawSrc() {
    var ro = lvl('alarm.list') < 2, dis = ro ? ' disabled' : '';
    $('#srcBody').innerHTML = S.alSrc.map(function (x, i) {
      return '<tr><td><input type="checkbox" data-sr="' + i + '" data-sf="on"' + (x.on !== false ? ' checked' : '') + dis + '></td><td><input class="in up" data-srdev="' + i + '" data-dev="' + (x.mode === 'code' ? 'word' : 'bit') + '" style="width:90px"' + dis + '></td>' +
        '<td><select class="in fitw" data-sr="' + i + '" data-sf="mode"' + dis + '><option value="bits"' + (x.mode !== 'code' ? ' selected' : '') + '>位元區塊</option><option value="code"' + (x.mode === 'code' ? ' selected' : '') + '>異常碼（字）</option></select></td>' +
        '<td><input class="in" data-sr="' + i + '" data-sf="n" style="width:70px" value="' + esc(x.n) + '"' + (x.mode === 'code' ? ' disabled' : dis) + '></td><td class="l"><input class="in" data-sr="' + i + '" data-sf="note" style="width:100%;min-width:260px" value="' + esc(x.note || '') + '"' + dis + '></td>' +
        '<td><button class="btn danger small" data-srdel="' + i + '" type="button"' + dis + '>刪除</button></td></tr>';
    }).join('') || '<tr><td colspan="6" class="muted">沒有異常來源</td></tr>';
    devEnhance();
    $$('[data-srdev]').forEach(function (i) { devFill(i, S.alSrc[+i.getAttribute('data-srdev')].dev); i.addEventListener('input', function () { S.alSrc[+i.getAttribute('data-srdev')].dev = devValue(i); }); i.previousElementSibling.addEventListener('change', function () { S.alSrc[+i.getAttribute('data-srdev')].dev = devValue(i); }); });
    $$('[data-sr]').forEach(function (e) { e.onchange = e.oninput = function () { var x = S.alSrc[+e.getAttribute('data-sr')], f = e.getAttribute('data-sf'); x[f] = e.type === 'checkbox' ? e.checked : (f === 'n' ? (parseInt(e.value, 10) || 1) : e.value); if (f === 'mode') { if (x.mode === 'code') x.n = 1; drawSrc(); } }; });
    $$('[data-srdel]').forEach(function (b) { b.onclick = function () { S.alSrc.splice(+b.getAttribute('data-srdel'), 1); drawSrc(); }; });
    fitAll();
  }
  $('#btnSrcAdd').onclick = function () { S.alSrc.push({ on: true, dev: (plcs()[0] || {}).id + ':M1000', mode: 'bits', n: 16, note: '' }); drawSrc(); };
  function drawAlList() {
    var f = $('#alPlcF').value, q = ($('#alQ').value || '').trim().toLowerCase(), ro = lvl('alarm.list') < 2;
    $('#alPlcF').innerHTML = '<option value="">全部機台</option>' + plcs().map(function (p) { return '<option value="' + esc(p.id) + '">' + esc(p.name) + '</option>'; }).join(''); $('#alPlcF').value = f; fitSel($('#alPlcF'));
    var rows = S.alList.map(function (x, i) { return [x, i]; }).filter(function (a) { var x = a[0]; return (!f || x.plc === f) && (!q || (x.key + ' ' + x.code + ' ' + x.text + ' ' + x.action).toLowerCase().indexOf(q) >= 0); });
    $('#alCount').textContent = '共 ' + S.alList.length + ' 筆' + (rows.length !== S.alList.length ? '，符合 ' + rows.length + ' 筆' : '');
    $('#alBody').innerHTML = rows.slice(0, 500).map(function (a) {
      var x = a[0], i = a[1];
      return '<tr><td class="seq">' + (i + 1) + '</td><td>' + esc(plcName(x.plc)) + '</td><td class="mono">' + esc(x.key) + '</td><td class="mono">' + esc(x.code) + '</td><td class="l">' + esc(x.text) + '</td><td class="l">' + esc(x.action) + '</td><td>' + esc(x.level) + '</td><td>' + esc(x.reason || '—') + '</td>' +
        '<td>' + (ro ? '' : '<button class="btn plain small" data-ale="' + i + '" type="button">編輯</button> <button class="btn danger small" data-ald="' + i + '" type="button">刪除</button>') + '</td></tr>';
    }).join('') + (rows.length > 500 ? '<tr><td colspan="9" class="muted">只顯示前 500 筆，請用搜尋縮小範圍</td></tr>' : '') || '<tr><td colspan="9" class="muted">' + (S.alList.length ? '找不到符合的異常' : '還沒有異常清單，可以按「匯入 CSV／Excel」') + '</td></tr>';
    $$('[data-ale]').forEach(function (b) { b.onclick = function () { alEdit(+b.getAttribute('data-ale')); }; });
    $$('[data-ald]').forEach(function (b) { b.onclick = function () { S.alList.splice(+b.getAttribute('data-ald'), 1); drawAlList(); }; });
  }
  $('#alPlcF').onchange = drawAlList; $('#alQ').oninput = drawAlList;
  function alEdit(i) {
    S.alEdit = i; var x = i >= 0 ? S.alList[i] : { plc: (plcs()[0] || {}).id, key: '', code: '', text: '', action: '', level: '停機', reason: '' };
    $('#alEditT').textContent = i >= 0 ? '編輯第 ' + (i + 1) + ' 筆' : '新增異常';
    $('#aePlc').innerHTML = plcs().map(function (p) { return '<option value="' + esc(p.id) + '">' + esc(p.name) + '</option>'; }).join(''); $('#aePlc').value = x.plc;
    $('#aeReason').innerHTML = '<option value="">—</option>' + ((S.form.downtime || {}).reasons || []).map(function (r) { return '<option>' + esc(r) + '</option>'; }).join(''); $('#aeReason').value = x.reason || '';
    $('#aeKey').value = x.key; $('#aeCode').value = x.code; $('#aeText').value = x.text; $('#aeAct').value = x.action; $('#aeLvl').value = x.level || '停機';
    $('#alEdit').hidden = false; fitAll(); $('#aeKey').focus();
  }
  $('#btnAlAdd').onclick = function () { alEdit(-1); };
  $('#aeCancel').onclick = function () { $('#alEdit').hidden = true; };
  $('#aeSave').onclick = function () {
    var x = { plc: $('#aePlc').value, key: $('#aeKey').value.trim().toUpperCase(), code: $('#aeCode').value.trim(), text: $('#aeText').value.trim(), action: $('#aeAct').value.trim(), level: $('#aeLvl').value, reason: $('#aeReason').value };
    if (!x.key || !x.text) { toast('軟元件（或碼）和異常內容要填', true); return; }
    if (S.alList.some(function (y, k) { return k !== S.alEdit && y.plc === x.plc && String(y.key).toUpperCase() === x.key; })) { toast('這台 PLC 已經有 ' + x.key, true); return; }
    if (S.alEdit >= 0) S.alList[S.alEdit] = x; else S.alList.push(x);
    $('#alEdit').hidden = true; drawAlList(); toast('按「儲存設定」後生效');
  };
  $('#btnAlImport').onclick = function () { $('#alFile').click(); };
  $('#alFile').onchange = function (ev) {
    var f = ev.target.files[0]; if (!f) return;
    f.arrayBuffer().then(function (buf) {
      return fetch('/api/alarm_list/import', { method: 'POST', credentials: 'same-origin', headers: { 'X-Filename': encodeURIComponent(f.name) }, body: buf }).then(function (r) { return r.json(); });
    }).then(function (j) {
      ev.target.value = '';
      if (!j.ok) { toast(j.error || '匯入失敗', true); return; }
      var apply = function (replace) { S.alList = replace ? j.items : S.alList.concat(j.items); drawAlList(); toast('已匯入 ' + j.items.length + ' 筆，按「儲存設定」生效'); if (j.errors && j.errors.length) { $('#saveMsg').hidden = false; $('#saveMsg').className = 'msg bad'; $('#saveMsg').innerHTML = '匯入時略過的列：<br>' + j.errors.slice(0, 30).map(esc).join('<br>'); } };
      if (!S.alList.length) return apply(true);
      modal('匯入異常清單', '<p class="note" style="font-size:14px;color:#1d2733">讀到 ' + j.items.length + ' 筆，要取代目前的清單，還是加到後面？</p>', [{ text: '取消' }, { text: '加到後面', onClick: function () { apply(false); } }, { text: '取代全部', cls: 'pri', onClick: function () { apply(true); } }]);
    }).catch(function (e) { toast(e.message, true); });
  };
  function drawRst() {
    var ro = lvl('alarm.reset') < 2, dis = ro ? ' disabled' : '';
    $('#rstBody').innerHTML = S.alRst.slice(0, 3).map(function (x, i) {
      return '<tr><td>' + (i + 1) + '</td><td><label class="inline"><input type="checkbox" data-rs="' + i + '" data-rf="on"' + (x.on ? ' checked' : '') + dis + '> 使用</label></td><td class="l"><input class="in" data-rs="' + i + '" data-rf="name" maxlength="20" style="width:170px" value="' + esc(x.name) + '"' + dis + '></td>' +
        '<td><input class="in up" data-rsdev="' + i + '" data-dev="bitw" data-blank="1" style="width:90px"' + dis + '></td><td><input class="in" data-rs="' + i + '" data-rf="ms" style="width:80px" value="' + esc(x.ms) + '"' + dis + '></td></tr>';
    }).join('');
    devEnhance();
    $$('[data-rsdev]').forEach(function (i) { var k = +i.getAttribute('data-rsdev'); devFill(i, S.alRst[k].dev); var up = function () { S.alRst[k].dev = devValue(i); }; i.addEventListener('input', up); i.previousElementSibling.addEventListener('change', up); });
    $$('[data-rs]').forEach(function (e) { e.onchange = e.oninput = function () { var x = S.alRst[+e.getAttribute('data-rs')], f = e.getAttribute('data-rf'); x[f] = e.type === 'checkbox' ? e.checked : (f === 'ms' ? (parseInt(e.value, 10) || 500) : e.value); }; });
  }

  // ---- 讀進來、收集回去（loadSettings／collect 會呼叫）
  function set43Load(c) {
    renderIo(c); renderAoiLamps(c); renderShiftSet(c); renderPlanned(c); renderPlcs(); renderTiming(c); renderToolMap(c); renderAlarmSet(c);
    devEnhance();
    $$('input[data-k][data-devok]').forEach(function (i) { devFill(i, getK(c, i.getAttribute('data-k'))); });
    $$('[data-tmd]').forEach(function (i) { devFill(i, ((((c.timing || {}).items || {})[i.getAttribute('data-tmd')]) || {}).dev); });
    if ($('#tmLogDev')) devFill($('#tmLogDev'), (c.timing || {}).log_dev || '');
    $$('select[data-k]').forEach(function (s) { var v = getK(c, s.getAttribute('data-k')); if (typeof v === 'boolean' || typeof v === 'number') s.value = String(v); });
    fitAll(); tmCalc(); loadBackups();
    var cap = S.last && S.last.aoi && S.last.aoi.cap;
    if (cap) $('#aoiReal').textContent = fmtGB(cap.real != null ? cap.real : cap.limit) + '（上限 ' + fmtGB(cap.limit) + ' 和硬碟剩餘 ' + (cap.disk ? fmtGB(cap.disk.free) : '-') + ' 取較小的）';
    if (lvl('aoi.dev') > 0) api('/api/timing').then(function (j) { drawRoad(j.road); var l = (j.values || {}).learned; if (l != null) { $('#tmLearned').textContent = Number(l).toFixed(1); $('#tmMinPitch').textContent = (l * 0.75).toFixed(1) + ' mm'; } }).catch(function () {});
    applyLampNames(c); roadDevVis(); modeDraw();
    $('#lgVal').value = c.lsgain && c.lsgain.value != null ? c.lsgain.value : '';
    var lro = lvl('aoi.timing') < 2; $('#lgVal').disabled = $('#btnLgWrite').disabled = $('#btnLgRead').disabled = lvl('aoi.timing') < 1;
    $$('#cardLsg [data-k]').forEach(function (e) { e.disabled = lro; var s = e.previousElementSibling; if (s && s.tagName === 'SELECT') s.disabled = lro; });
    if (lvl('aoi.timing') > 0) lgRefresh().catch(function () {});
    setTimeout(buildToc, 0);
  }
  function set43Collect(c) {
    $$('select[data-k]').forEach(function (s) { var k = s.getAttribute('data-k'), v = s.value; if (v === 'true' || v === 'false') setK(c, k, v === 'true'); else if (/^\d+$/.test(v) && k === 'shift.count') setK(c, k, parseInt(v, 10)); });
    if (c.shift) {
      var list = (c.shift.list || []).slice(); while (list.length < 3) list.push({ name: '', start: '', end: '', on: false });
      $$('[data-sh]').forEach(function (e) { var x = list[+e.getAttribute('data-sh')], k = e.getAttribute('data-sk'); x[k] = e.type === 'checkbox' ? e.checked : e.value.trim(); });
      c.shift.list = list.filter(function (x, i) { return x.name || i < (c.shift.count || 3); });
    }
    if (c.oee) c.oee.planned = $$('[data-plan]').filter(function (x) { return x.checked; }).map(function (x) { return x.getAttribute('data-plan'); });
    c.plcs = JSON.parse(JSON.stringify(plcs()));
    if (c.timing) {
      if ($('#tmLogDev')) c.timing.log_dev = devValue($('#tmLogDev'));
      var it = c.timing.items = c.timing.items || {};
      TM.forEach(function (x) {
        var d = it[x[0]] = it[x[0]] || {};
        var dv = $('[data-tmd="' + x[0] + '"]'); if (dv) d.dev = devValue(dv);
        var ty = $('[data-tmt="' + x[0] + '"]'); if (ty) d.type = ty.value;
        var dc = $('[data-tmdec="' + x[0] + '"]'); if (dc) d.dec = parseInt(dc.value, 10) || 0;
        var vv = $('[data-tmv="' + x[0] + '"]'); if (vv) { var n = parseFloat(vv.value); d.value = isNaN(n) ? null : n; }
      });
    }
    if (c.tools) {
      c.tools.enabled = $('#toolsOn').checked;
      c.tools.rows = (c.tools.rows || []).map(function (r, i) {
        var nm = $('[data-tr="' + i + '"]');
        return { name: nm ? nm.value.trim() : r.name, order: r.order, tools: $$('[data-tt="' + i + '"]').filter(function (x) { return x.checked; }).map(function (x) { return x.value; }) };
      });
    }
    if (c.alarm && S.alSrc) { c.alarm.sources = S.alSrc; c.alarm.list = S.alList; c.alarm.resets = S.alRst.filter(function (x, i) { return i < 3; }); }
    if (c.aoi) {
      c.aoi.lamp_names = {}; c.aoi.lamp_colors = {};
      $$('[data-lname]').forEach(function (e) { c.aoi.lamp_names[e.getAttribute('data-lname')] = e.value.trim(); });
      $$('[data-lcol]').forEach(function (e) { c.aoi.lamp_colors[e.getAttribute('data-lcol')] = e.value; });
      delete c.aoi.position;
    }
    return c;
  }
  // 點位設定
  function typeName(t) { return S.typeLabels[t] || t; }
  function renderTagSet() {
    var tags = S.form.tags;
    $('#tagTotal').textContent = '共 ' + tags.length + ' 點';
    $('#tagSetBody').innerHTML = tags.length ? tags.map(function (t, i) {
      var sd = splitDev(t.device), pp = plcById(sd[0] || (plcs()[0] || {}).id), terr = devCheck(pp ? pp.id : '', sd[1], t.type === 'bit' ? 'bit' : 'word');
      var row = '<tr' + (i === S.editTag ? ' class="sel"' : '') + '><td class="seq">' + (i + 1) + '</td><td>' + esc(pp ? pp.name + '（' + (PLC_SHORT[pp.model] || '').replace('三菱 ', '') + '）' : '（PLC 已刪除）') + '</td><td class="mono' + (terr ? ' errtxt' : '') + '" title="' + esc(terr) + '">' + esc(sd[1]) + (terr ? ' ⚠' : '') + '</td><td>' + esc(t.name) + '</td><td>' + esc(typeName(t.type)) + '</td><td class="c">' + (t.type === 'bit' ? '—' : esc(t.decimals)) +
        '</td><td><span class="ops"><button class="btn plain small" data-te="' + i + '" type="button">編輯</button><button class="btn plain small" data-ti="' + i + '" type="button">＋在下方插入</button><button class="btn plain small" data-tm="' + i + ',-1" type="button" aria-label="上移">▲</button><button class="btn plain small" data-tm="' + i + ',1" type="button" aria-label="下移">▼</button><button class="btn danger small" data-td="' + i + '" type="button">刪除</button></span></td></tr>';
      if (i === S.insAt) row += '<tr class="rec"><td colspan="7" class="l"><div class="row" style="padding:6px 0"><b>插入中</b><span class="muted small">新點位會放在第 ' + (i + 1) + ' 筆後面' + (i + 1 < tags.length ? '，原本第 ' + (i + 2) + ' 筆以後自動往後移' : '') + '：</span>' +
        '<input class="in up" id="tiDev" data-dev="any" placeholder="軟元件" style="width:90px"><input class="in" id="tiName" placeholder="中文名稱" style="width:150px">' +
        '<select class="in" id="tiType" style="width:150px">' + $('#teType').innerHTML + '</select><input class="in" id="tiDec" value="2" style="width:60px" aria-label="小數位數">' +
        '<button class="btn pri small" id="tiOk" type="button">確定插入</button><button class="btn plain small" id="tiNo" type="button">取消</button></div></td></tr>';
      return row;
    }).join('') : '<tr><td colspan="7" class="muted">尚未設定點位</td></tr>';
    if (S.insAt >= 0 && $('#tiOk')) {
      devEnhance(); devFill($('#tiDev'), (S.form.tags[S.insAt] || {}).device ? splitDev(S.form.tags[S.insAt].device)[0] + ':' : '');
      $('#tiType').value = $('#teType').value || $('#tiType').value;
      $('#tiNo').onclick = function () { S.insAt = -1; renderTagSet(); };
      $('#tiOk').onclick = function () {
        var dev = devValue($('#tiDev')), type = $('#tiType').value, dec = $('#tiDec').value.trim();
        if (!$('#tiDev').value.trim()) { toast('請輸入軟元件', true); return; }
        var e1 = devCheck(splitDev(dev)[0], splitDev(dev)[1], type === 'bit' ? 'bit' : 'word'); if (e1) { toast(e1, true); return; }
        if (type !== 'bit' && !/^\d$/.test(dec)) { toast('小數位數需為 0~6', true); return; }
        S.form.tags.splice(S.insAt + 1, 0, { device: dev, name: $('#tiName').value.trim(), type: type, decimals: type === 'bit' ? 0 : parseInt(dec, 10) });
        S.insAt = -1; S.editTag = -1; renderTagSet(); toast('已插入，按「儲存設定」後生效');
      };
      setTimeout(function () { var x = $('#tiDev'); if (x) x.focus(); }, 30);
    }
    $$('[data-ti]').forEach(function (b) { b.onclick = function () { S.insAt = +b.getAttribute('data-ti'); renderTagSet(); }; });
    $$('[data-te]').forEach(function (b) { b.onclick = function () { editTag(+b.getAttribute('data-te')); }; });
    $$('[data-td]').forEach(function (b) { b.onclick = function () { var i = +b.getAttribute('data-td'); S.form.tags.splice(i, 1); if (S.editTag === i) resetTagEdit(); S.editTag = -1; S.insAt = -1; renderTagSet(); }; });
    $$('[data-tm]').forEach(function (b) { b.onclick = function () { var a = b.getAttribute('data-tm').split(','), i = +a[0], j = i + (+a[1]); if (j < 0 || j >= S.form.tags.length) return; var x = S.form.tags[i]; S.form.tags[i] = S.form.tags[j]; S.form.tags[j] = x; S.editTag = -1; S.insAt = -1; renderTagSet(); }; });
  }
  function editTag(i) {
    var t = S.form.tags[i]; S.editTag = i;
    devFill($('#teDev'), t.device); $('#teName').value = t.name; $('#teType').value = t.type; $('#teDec').value = t.type === 'bit' ? '' : t.decimals;
    $('#btnTagSave').disabled = false; renderTagSet(); $('#teDev').focus();
  }
  function resetTagEdit() { S.editTag = -1; $('#btnTagSave').disabled = true; $('#teDev').value = ''; $('#teName').value = ''; if ($('#teDev').hasAttribute('data-devok')) devCheckEl($('#teDev')); }
  function tagFromForm() {
    var dev = devValue($('#teDev')), type = $('#teType').value, dec = $('#teDec').value.trim();
    if (!$('#teDev').value.trim()) { toast('請輸入軟元件', true); return null; }
    var e1 = devCheck(splitDev(dev)[0], splitDev(dev)[1], type === 'bit' ? 'bit' : 'word'); if (e1) { toast(e1, true); return null; }
    if (type !== 'bit' && !/^\d$/.test(dec)) { toast('小數位數需為 0~6', true); return null; }
    return { device: dev, name: $('#teName').value.trim(), type: type, decimals: type === 'bit' ? 0 : parseInt(dec, 10) };
  }
  $('#btnTagAdd').onclick = function () { var t = tagFromForm(); if (!t) return; S.form.tags.push(t); resetTagEdit(); renderTagSet(); var b = $('.tagset'); b.scrollTop = b.scrollHeight; };
  $('#btnTagSave').onclick = function () { if (S.editTag < 0) return; var t = tagFromForm(); if (!t) return; S.form.tags[S.editTag] = t; resetTagEdit(); renderTagSet(); };
  $('#btnClear').onclick = function () { confirmBox('全部清除', '確定清除所有點位？（按「儲存設定」後才會生效）', function () { S.form.tags = []; resetTagEdit(); renderTagSet(); }); };
  $('#btnExport').onclick = function () {
    if (native()) window.pywebview.api.export_tags(JSON.stringify(S.form.tags)).then(function (p) { if (p) toast('已匯出到 ' + p); });
    else { var a = document.createElement('a'); a.href = '/api/tags_export'; a.download = '點位表.csv'; document.body.appendChild(a); a.click(); a.remove(); }
  };
  $('#btnImport').onclick = function () { $('#fileImport').click(); };
  $('#fileImport').onchange = function (ev) {
    var f = ev.target.files[0]; if (!f) return;
    f.arrayBuffer().then(function (buf) { return api('/api/tags_import', { raw: buf }); }).then(function (j) {
      ev.target.value = '';
      if (!j.tags.length) { toast('檔案裡沒有點位資料', true); return; }
      var apply = function (replace) { S.form.tags = replace ? j.tags : S.form.tags.concat(j.tags); resetTagEdit(); renderTagSet(); toast('已匯入 ' + j.tags.length + ' 個點位，請按「儲存設定」生效'); if (j.errors.length) $('#saveMsg').hidden = false, $('#saveMsg').className = 'msg bad', $('#saveMsg').innerHTML = '匯入時略過的列：<br>' + j.errors.map(esc).join('<br>'); };
      if (!S.form.tags.length) return apply(true);
      modal('匯入點位', '<p class="note" style="font-size:14px;color:#1d2733">讀到 ' + j.tags.length + ' 個點位，要取代目前全部點位，還是加到後面？</p>', [{ text: '取消' }, { text: '加到後面', onClick: function () { apply(false); } }, { text: '取代全部', cls: 'pri', onClick: function () { apply(true); } }]);
    }).catch(function (e) { toast(e.message, true); });
  };
  $('#btnBatch').onclick = function () {
    var opts = S.typeOrder.map(function (x) { return '<option value="' + x + '">' + esc(S.typeLabels[x]) + '</option>'; }).join('');
    modal('批次新增點位', '<div class="fields"><label>起始軟元件<input class="in" id="bStart" value="D100"></label><label>數量<input class="in" id="bCount" value="10" style="width:80px"></label>' +
      '<label>格式<select class="in" id="bType">' + opts + '</select></label><label>小數位數<input class="in" id="bDec" value="2" style="width:80px"></label>' +
      '<label>名稱前綴<input class="in" id="bName" placeholder="例如 溫度 → 溫度1、溫度2…"></label></div><p class="note">32 位元格式會自動每次跳 2 個位址（D100、D102…）；X、Y 依 8 進位，W、B 依 16 進位。</p><p class="err" id="bErr"></p>',
      [{ text: '取消' }, { text: '加入', cls: 'pri', onClick: function () {
        try { var list = makeBatch($('#bStart').value, $('#bCount').value, $('#bType').value, $('#bDec').value, $('#bName').value); } catch (e) { $('#bErr').textContent = e.message; return false; }
        S.form.tags = S.form.tags.concat(list); renderTagSet(); toast('已加入 ' + list.length + ' 個點位，請按「儲存設定」生效');
      } }]);
  };
  function makeBatch(start, count, type, dec, prefix) {
    start = String(start).trim().toUpperCase();
    var rows = S.form.device_map.slice().sort(function (a, b) { return b.dev.length - a.dev.length; }), info = null;
    rows.forEach(function (r) {
      if (info || start.indexOf(r.dev) !== 0) return;
      var b = r.base === 'oct' ? 8 : (r.base === 'hex' ? 16 : 10), n = start.slice(r.dev.length);
      var re = b === 8 ? /^[0-7]+$/ : (b === 16 ? /^[0-9A-F]+$/ : /^[0-9]+$/);
      if (n && re.test(n)) info = { dev: r.dev, base: b, num: parseInt(n, b), table: r.table, count: +r.count };
    });
    if (!info) throw new Error('無法解析起始軟元件「' + start + '」');
    var cnt = parseInt(count, 10); if (!(cnt >= 1 && cnt <= 2000)) throw new Error('數量需為 1~2000');
    if (info.table !== 'holding') type = 'bit'; else if (type === 'bit') throw new Error(info.dev + ' 是字元件，不能用位元格式');
    var step = (type === 'int32' || type === 'uint32' || type === 'float32') ? 2 : 1, out = [], d = parseInt(dec, 10) || 0;
    for (var k = 0; k < cnt; k++) {
      var n = info.num + k * step; if (n + step > info.count) throw new Error('超出 ' + info.dev + ' 的分配範圍');
      var dv = info.dev + n.toString(info.base).toUpperCase();
      out.push({ device: dv, name: prefix.trim() ? prefix.trim() + (k + 1) : dv, type: type, decimals: type === 'bit' ? 0 : d });
    }
    return out;
  }

  // 軟元件分配
  var TL = { coil: '線圈 Coil（FC01）', input: '輸入 Input（FC02）', holding: '保持暫存器（FC03）' }, BL = { dec: '10 進位', oct: '8 進位', hex: '16 進位' };
  function renderMap() {
    var m = S.form.device_map;
    $('#mapTotal').textContent = '共 ' + m.length + ' 種軟元件';
    $('#mapBody').innerHTML = m.map(function (r, i) {
      return '<tr' + (i === S.editMap ? ' class="sel"' : '') + '><td>' + esc(r.dev) + '</td><td>' + TL[r.table] + '</td><td class="mono">' + esc(r.start) + '</td><td>' + esc(r.count) + '</td><td>' + BL[r.base] + '</td><td><span class="ops"><button class="btn plain small" data-me="' + i + '" type="button">編輯</button><button class="btn danger small" data-md="' + i + '" type="button">刪除</button></span></td></tr>';
    }).join('');
    $$('[data-me]').forEach(function (b) { b.onclick = function () { var i = +b.getAttribute('data-me'), r = S.form.device_map[i]; S.editMap = i; $('#meDev').value = r.dev; $('#meTable').value = r.table; $('#meStart').value = r.start; $('#meCount').value = r.count; $('#meBase').value = r.base; $('#btnMapSave').disabled = false; renderMap(); }; });
    $$('[data-md]').forEach(function (b) { b.onclick = function () { S.form.device_map.splice(+b.getAttribute('data-md'), 1); resetMapEdit(); renderMap(); }; });
  }
  function resetMapEdit() { S.editMap = -1; $('#btnMapSave').disabled = true; $('#meDev').value = ''; $('#meStart').value = ''; $('#meCount').value = ''; }
  function mapFromForm() {
    var r = { dev: $('#meDev').value.trim().toUpperCase(), table: $('#meTable').value, start: $('#meStart').value.trim().toUpperCase(), count: parseInt($('#meCount').value, 10), base: $('#meBase').value };
    if (!/^[A-Z]{1,3}$/.test(r.dev) || !/^[0-9A-F]{1,4}$/.test(r.start) || !(r.count > 0)) { toast('分配資料不完整或錯誤', true); return null; }
    return r;
  }
  $('#btnMapAdd').onclick = function () { var r = mapFromForm(); if (r) { S.form.device_map.push(r); resetMapEdit(); renderMap(); } };
  $('#btnMapSave').onclick = function () { var r = mapFromForm(); if (r && S.editMap >= 0) { S.form.device_map[S.editMap] = r; resetMapEdit(); renderMap(); } };
  $('#btnMapReset').onclick = function () { confirmBox('恢復預設值', '恢復三菱 FX5 預設分配？（按「儲存設定」後才會生效）', function () { api('/api/default_map').then(function (m) { S.form.device_map = m; resetMapEdit(); renderMap(); }); }); };


  // ---------------------------------------------------------------- 表頭：AOI 與硬碟
  function fmtGB(b) {
    if (b === null || b === undefined) return '-';
    var g = b / 1073741824;
    if (g >= 1000) return (g / 1024).toFixed(2) + ' TB';
    if (g >= 100) return g.toFixed(0) + ' GB';
    return g.toFixed(1) + ' GB';
  }
  function fmtInt(n) { return (n === null || n === undefined) ? '-' : Number(n).toLocaleString('en-US'); }
  function updateHeaderAoi(s) {
    var a = s.aoi; if (!a) return;
    var iv = a.iv4, st = iv.state;
    var c = $('#aoiState');
    c.textContent = st === '已連線' ? 'AOI 已連線' : ('AOI ' + st);
    c.className = { '已連線': 'st-ok', '連線失敗': 'st-bad', '連線中': 'st-wait' }[st] || 'st-off';
    $('#aoiInfo').textContent = 'IV4 ' + a.iv4_ip + '　FTP ' + a.ftp.state;
    lamp('#lampAoi', iv.connected);
    $('#btnAoiConnect').disabled = iv.want; $('#btnAoiDisconnect').disabled = !iv.want;
    var d = a.cap && a.cap.disk;
    if (d) {
      $('#diskLabel').textContent = '硬碟剩餘' + (d.path && d.path.length <= 3 ? '（' + d.path + '）' : '');
      $('#diskFree').textContent = fmtGB(d.free);
      $('#diskTotal').textContent = '／' + fmtGB(d.total); $('#boxDisk').title = '剩餘 ' + fmtGB(d.free) + '，總共 ' + fmtGB(d.total);
      var pct = d.total ? Math.round(d.used / d.total * 100) : 0;
      var bar = $('#diskBar'); bar.style.width = pct + '%'; bar.classList.toggle('full', pct >= 90);
    }
  }
  $('#btnAoiConnect').onclick = function () { post('/api/iv4/connect'); };
  $('#btnAoiDisconnect').onclick = function () { post('/api/iv4/disconnect'); };

  // ---------------------------------------------------------------- 當前數據（卡片）
  function renderCards(sel, s, con) {
    var box = $(sel), sig = S.tagsVersion + '|' + S.tags.length;
    S.cardSig = S.cardSig || {};
    if (S.cardSig[sel] !== sig) {
      S.cardSig[sel] = sig;
      box.innerHTML = S.tags.length ? S.tags.map(function (t, i) {
        return '<div class="dcard"><div class="dh"><span>' + (i + 1) + '. ' + esc(t.name) + '</span><span>' + esc(t.device) + '</span></div><b>-</b></div>';
      }).join('') : '<p class="muted">尚未設定點位（設定 → 即時數據 → 點位設定）</p>';
    }
    var bs = box.querySelectorAll('.dcard b');
    for (var i = 0; i < bs.length; i++) {
      var v = dispVal(s.values[i], S.tags[i]);
      if (bs[i].textContent !== v) bs[i].textContent = v;
      bs[i].className = !con ? 'dim' : (v === 'ON' ? 'on' : '');
    }
  }

  // ---------------------------------------------------------------- 速度陣列
  function arrRows() {
    var pts = S.points, d = S.cdec || 0, t0 = S.chartT0 ? new Date(S.chartT0.replace(' ', 'T')) : null, out = [];
    var p2 = function (n) { return (n < 10 ? '0' : '') + n; };
    for (var i = 0; i < pts.length; i++) {
      var F = S.factor || 1, v = parseFloat(fmtNum(pts[i][1] * F, d)), prev = i ? parseFloat(fmtNum(pts[i - 1][1] * F, d)) : null, tt = '';
      if (t0) { var x = new Date(t0.getTime() + pts[i][0] * 1000); tt = x.getFullYear() + '-' + p2(x.getMonth() + 1) + '-' + p2(x.getDate()) + ' ' + p2(x.getHours()) + ':' + p2(x.getMinutes()) + ':' + p2(x.getSeconds()); }
      out.push({ n: i + 1, time: tt, el: pts[i][0], v: v, diff: prev === null ? null : prev - v });
    }
    return out;
  }
  function renderArray(s) {
    var sig = S.sess + '|' + S.points.length + '|' + S.cdec + '|' + S.factor;
    if (sig === S.arrSig) return;
    S.arrSig = sig;
    var ch = s.chart.cfg, d = S.cdec || 0, unit = S.unit, rows = arrRows();
    $('#arrInfo').textContent = '本檔 ' + rows.length + ' 筆';
    $('#arrValHead').textContent = (S.factor !== 1 ? '車速' : (ch.name || ch.device)) + '（' + unit + '）';
    var vals = rows.map(function (r) { return r.v; }), diffs = rows.filter(function (r) { return r.diff !== null; }).map(function (r) { return r.diff; });
    var avg = vals.length ? vals.reduce(function (a, b) { return a + b; }, 0) / vals.length : null;
    var md = diffs.length ? diffs.reduce(function (a, b) { return Math.abs(b) > Math.abs(a) ? b : a; }, 0) : null;
    var box = function (k, v) { return '<span>' + k + ' <b>' + v + '</b></span>'; };
    $('#arrStats').innerHTML = box('平均', avg === null ? '-' : avg.toFixed(d)) +
      box('最大', vals.length ? Math.max.apply(null, vals).toFixed(d) : '-') + box('最小', vals.length ? Math.min.apply(null, vals).toFixed(d) : '-') +
      box('最大誤差', md === null ? '-' : signed(md, d));
    var html = [];
    for (var i = rows.length - 1; i >= 0 && html.length < 3000; i--) {
      var r = rows[i];
      html.push('<tr><td class="seq">' + r.n + '</td><td>' + r.time + '</td><td class="mono">' + r.el.toFixed(2) + '</td><td class="v">' + r.v.toFixed(d) + '</td><td class="mono ' + (r.diff === null ? '' : (r.diff >= 0 ? 'dpos' : 'dneg')) + '">' + (r.diff === null ? '-' : signed(r.diff, d)) + '</td></tr>');
    }
    $('#arrBody').innerHTML = html.join('') || '<tr><td colspan="5" class="muted">尚無採樣資料（開始採集後每個取樣週期加一筆）</td></tr>';
  }
  // ---- 事件紀錄分頁
  S.evCat = '';
  function evRows() {
    var q = ($('#evQ').value || '').trim().toLowerCase(), dt = $('#evDate').value || '';
    return (S.evs || []).filter(function (e) {
      return (!S.evCat || (e.cat || '操作') === S.evCat) && (!dt || e.time.slice(0, 10) === dt) && (!q || e.msg.toLowerCase().indexOf(q) >= 0);
    });
  }
  function renderEvents() {
    var evs = S.evs || [];
    var sig = evs.length + '|' + (evs[0] ? evs[0].seq : 0) + '|' + S.evCat + '|' + $('#evQ').value + '|' + $('#evDate').value;
    if (sig === S.evSig) return;
    S.evSig = sig;
    var cats = ['操作', '記錄', '登入', '設定', 'AOI', '異常'];
    evs.forEach(function (e) { if (cats.indexOf(e.cat || '操作') < 0) cats.push(e.cat); });
    $('#evCats').innerHTML = ['<button type="button" class="btn plain small' + (S.evCat ? '' : ' on') + '" data-evcat="">全部類別</button>'].concat(cats.map(function (c) {
      return '<button type="button" class="btn plain small' + (S.evCat === c ? ' on' : '') + '" data-evcat="' + esc(c) + '">' + esc(c) + '</button>';
    })).join('');
    $$('[data-evcat]').forEach(function (b) { b.onclick = function () { S.evCat = b.getAttribute('data-evcat'); renderEvents(); }; });
    var rows = evRows();
    $('#evCount').textContent = '共 ' + evs.length + ' 筆' + (rows.length !== evs.length ? '，符合 ' + rows.length + ' 筆' : '');
    $('#evBody').innerHTML = rows.map(function (e) {
      return '<tr><td class="mono">' + esc(e.time) + '</td><td>' + esc(e.cat || '操作') + '</td><td class="l">' + esc(e.msg) + '</td></tr>';
    }).join('') || '<tr><td colspan="3" class="muted">沒有符合的事件</td></tr>';
  }
  $('#evQ').oninput = renderEvents;
  $('#evDate').onchange = renderEvents;
  $('#btnEvExport').onclick = function () {
    var q = function (x) { x = String(x); return /[",\n]/.test(x) ? '"' + x.replace(/"/g, '""') + '"' : x; };
    var lines = [['時間', '類別', '內容'].join(',')];
    evRows().forEach(function (e) { lines.push([e.time, e.cat || '操作', e.msg].map(q).join(',')); });
    var p2 = function (n) { return (n < 10 ? '0' : '') + n; }, x = new Date();
    saveText('事件紀錄_' + x.getFullYear() + p2(x.getMonth() + 1) + p2(x.getDate()) + '_' + p2(x.getHours()) + p2(x.getMinutes()) + p2(x.getSeconds()) + '.csv', lines.join('\r\n') + '\r\n');
  };
  function saveText(name, text) {
    if (native() && window.pywebview.api.save_text) {
      window.pywebview.api.save_text(name, text).then(function (p) { if (p) toast('已另存到 ' + p); }).catch(function (e) { toast('另存失敗：' + e, true); });
    } else {
      var a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['﻿' + text], { type: 'text/csv' })); a.download = name; document.body.appendChild(a); a.click(); a.remove();
    }
  }
  $('#btnArrExport').onclick = function () {
    var s = S.last; if (!s) return;
    var ch = s.chart.cfg, d = S.cdec || 0, rows = arrRows();
    var q = function (x) { x = String(x); return /[",\n]/.test(x) ? '"' + x.replace(/"/g, '""') + '"' : x; };
    var lines = [['#', '時間', '經過時間(秒)', (S.factor !== 1 ? '車速' : (ch.name || ch.device) + '(' + ch.device + ')') + ' ' + S.unit, '誤差(上次-當前)'].map(q).join(',')];
    rows.forEach(function (r) { lines.push([r.n, r.time, r.el.toFixed(2), r.v.toFixed(d), r.diff === null ? '' : signed(r.diff, d)].map(q).join(',')); });
    var p2 = function (n) { return (n < 10 ? '0' : '') + n; }, x = new Date();
    saveText('速度陣列_' + x.getFullYear() + p2(x.getMonth() + 1) + p2(x.getDate()) + '_' + p2(x.getHours()) + p2(x.getMinutes()) + p2(x.getSeconds()) + '.csv', lines.join('\r\n') + '\r\n');
  };

  // ---------------------------------------------------------------- AOI 首頁
  function rate(ok, ng) { return (ok + ng) ? (ng / (ok + ng) * 100).toFixed(2) + '%' : '-'; }
  function setJudge(el, j) { el.textContent = j || '-'; el.className = 'jbox' + (j === 'OK' ? ' ok' : (j === 'NG' ? ' ng' : '')); }
  function updateAoi(s, con) {
    var a = s.aoi; if (!a) return;
    var pg = page();
    if (pg === 'set-aoi' && $('#tmFov') && !(document.activeElement && document.activeElement.closest('#tmAdv,#tmMain'))) tmCalc();
    if (pg === 'aoi-home') renderHome(s, a);
    if (pg === 'aoi-cam') camRender(s, a);
    if (pg === 'aoi-ng' && a.snap.ng_count !== S.ngCount && (!S.ngFolder || (a.snap.batch && S.ngFolder === a.snap.batch.name))) { S.ngCount = a.snap.ng_count; loadNg(true); }
  }
  function renderHome(s, a) {
    var sn = a.snap, b = sn.batch_counts, t = sn.totals, sh = (s.extras || {}).shift || {}, sc = sh.c || {}, dc = sh.day_c || {};
    $('#cBOk').textContent = fmtInt(b.ok); $('#cBNg').textContent = fmtInt(b.ng); $('#cBSeq').textContent = fmtInt(b.seq || 0); $('#cBMiss').textContent = fmtInt(b.miss || 0);
    $('#cBAll').textContent = fmtInt((b.ok || 0) + (b.ng || 0) + (b.seq || 0) + (b.miss || 0)); $('#cSAll').textContent = fmtInt((sc.sheets || 0) + (sc.miss || 0)); $('#cTAll').textContent = fmtInt((dc.sheets || 0) + (dc.miss || 0));
    $('#cBRate').textContent = rate(b.ok + (b.seq || 0), b.ng);
    $('#cSName').textContent = sh.cur ? sh.cur + ' ' + hm(sh.since) + ' 起' : '沒選班別';
    $('#cSOk').textContent = fmtInt(sc.ok || 0); $('#cSNg').textContent = fmtInt(sc.ng || 0); $('#cSMiss').textContent = fmtInt(sc.miss || 0); $('#cSUn').textContent = fmtInt(sc.unchecked || 0);
    $('#cSRate').textContent = sc.sheets ? (sc.ng / sc.sheets * 100).toFixed(2) + '%' : '-';
    $('#rjCount').textContent = b.rejudged ? '本批已改判 ' + fmtInt(b.rejudged) + ' 張。改判後數量統計和 NG 率立即重算，並記錄改判時間與原判定。' : '改判後數量統計和 NG 率立即重算，並記錄改判時間與原判定。';
    $('#cTOk').textContent = fmtInt(dc.ok || 0); $('#cTNg').textContent = fmtInt(dc.ng || 0); $('#cTMiss').textContent = fmtInt(dc.miss || 0); $('#cTUn').textContent = fmtInt(dc.unchecked || 0);
    $('#cTRate').textContent = dc.sheets ? (dc.ng / dc.sheets * 100).toFixed(2) + '%' : '-';
    var fl = (s.extras || {}).flap; $('#flapTxt').textContent = flapText(fl); $('#flapTxt').className = 'mono' + (fl && fl.warned ? ' st-bad' : '');
    $('#totSince').textContent = '本批自 ' + (b.since || '-') + ' 起　當日 ' + (sh.day || '-');
    var c = a.cap;
    $('#capTotal').textContent = fmtGB(c.real != null ? c.real : c.limit); $('#capRemain').textContent = fmtGB(c.remain);
    $('#capTotal').parentNode.title = '可用 ' + fmtGB(c.real) + '（設定上限 ' + fmtGB(c.limit) + '、硬碟剩餘 ' + (c.disk ? fmtGB(c.disk.free) : '-') + '，取較小的）';
    $('#capCan').textContent = fmtInt(c.can_total); $('#capLeft').textContent = fmtInt(c.can_remain);
    $('#capLeft').className = (c.can_total && c.can_remain < c.can_total * 0.1) ? 'red' : 'blue';
    var auto = $('#phAuto').checked;
    var sh = auto ? sn.sheet : (S.pin || sn.sheet);
    if (auto) S.pin = null;
    var n = sh ? sh.photos.length : 0;
    var key = sh ? (sh.folder || '') + '|' + sh.sid + '|' + sh.seq + '|' + n : '';
    if (key !== S.sheetKey) {
      var sameSheet = sh && S.shown && S.shown.sid === sh.sid && S.shown.seq === sh.seq;
      if (auto || !sameSheet) S.phIdx = auto ? Math.max(0, n - 1) : 0;
      S.sheetKey = key; S.shown = sh;
      drawSheet(sh, sn);
    }
  }
  function drawSheet(sh, sn) {
    var n = sh ? sh.photos.length : 0;
    if (S.phIdx >= n) S.phIdx = Math.max(0, n - 1);
    $('#phThumbs').innerHTML = sh ? sh.photos.map(function (p, i) {
      return '<button type="button" class="thumb' + (p.judge === 'NG' ? ' ng' : '') + (i === S.phIdx ? ' sel' : '') + '" data-ph="' + i + '" title="' + esc(p.name) + '">' + (p.view ? '<img src="' + esc(p.url) + '" alt="" loading="lazy">' : '') + '<i>' + (i + 1) + '</i></button>';
    }).join('') : '';
    $$('#phThumbs [data-ph]').forEach(function (el) { el.onclick = function () { $('#phAuto').checked = false; S.pin = S.shown; S.phIdx = +el.getAttribute('data-ph'); drawSheet(S.shown, sn); }; });
    var ngn = sh ? sh.photos.filter(function (p) { return p.judge === 'NG'; }).length : 0;
    $('#phThumbInfo').textContent = sh ? '本張紙 ' + n + ' 張照片（框色：綠 OK／紅 NG）' : '';
    $('#phPos').textContent = '第 ' + (n ? S.phIdx + 1 : 0) + ' / ' + n + ' 張';
    var p = sh && n ? sh.photos[S.phIdx] : null;
    var img = $('#phImg'), msg = $('#phMsg');
    if (p && p.view) {
      if (img.getAttribute('src') !== p.url) { img.setAttribute('src', p.url); }
      img.hidden = false; msg.textContent = '';
    } else {
      img.removeAttribute('src'); img.hidden = true;
      msg.textContent = p ? 'IV4P 格式無法預覽（' + p.name + '）' : (sn && sn.batch ? '等待照片…' : '尚未收到照片');
    }
    var bname = sh && sh.folder ? sh.folder : (sn && sn.batch ? sn.batch.name : '');
    $('#phInfo').textContent = sh ? ((p && p.time ? p.time + ' · ' : '') + '第 ' + (sh.no === null || sh.no === undefined ? '#' + sh.seq : fmtInt(sh.no)) + ' 張紙' + (bname ? ' · 資料夾 ' + bname : '') + (S.pin ? '（檢視中）' : '')) : (bname ? '資料夾 ' + bname : '');
    setJudge($('#jPhoto'), p ? p.judge : null); $('#jPhotoSub').textContent = p ? '第 ' + (S.phIdx + 1) + ' 張' : '';
    setJudge($('#jSheet'), sh && n ? sh.judge : null); $('#jSheetSub').textContent = sh && n ? n + ' 張中 ' + ngn + ' 張 NG' : '';
    ['#phFirst', '#phPrev'].forEach(function (b) { $(b).disabled = !n || S.phIdx === 0; });
    $('#phNext').disabled = !n || S.phIdx >= n - 1;
    var ngIdx = sh ? sh.photos.map(function (q, i) { return q.judge === 'NG' ? i : -1; }).filter(function (i) { return i >= 0; }) : [];
    $('#phNgShotPrev').disabled = !ngIdx.some(function (i) { return i < S.phIdx; });
    $('#phNgShotNext').disabled = !ngIdx.some(function (i) { return i > S.phIdx; });
    drawRejudge(sh, sn);
    drawSeq(sh);
  }
  function drawRejudge(sh, sn) {
    var live = !!(sh && sh.sid !== null && sh.sid !== undefined && sh.photos.length && sn && sn.batch && (!sh.folder || sh.folder === sn.batch.name));
    var iv4j = sh ? (sh.iv4 || sh.judge) : null;
    $('#rjState').innerHTML = sh && sh.photos.length ? 'IV4 判定：<b class="' + (iv4j === 'NG' ? 'ng' : 'ok') + '">' + esc(iv4j) + '</b>　人工：' +
      (sh.manual ? '<b class="' + (sh.manual === 'NG' ? 'ng' : 'ok') + '">改判 ' + esc(sh.manual) + '</b>' : '未複判') : '-';
    $('#rjInfo').textContent = sh && sh.photos.length && !live ? '只能改判本批的紙' : '';
    $('#rjOk').disabled = !live || sh.manual === 'OK' || (!sh.manual && sh.judge === 'OK' && !sh.seq_err);
    $('#rjNg').disabled = !live || sh.judge === 'NG';
    $('#rjBack').disabled = !live || !sh.manual;
  }
  function drawSeq(sh) {
    var order = sh && sh.order ? sh.order : [];
    $('#seqCard').hidden = !(meFeat('position') && order.length);
    if ($('#seqCard').hidden) return;
    $('#seqWant').textContent = '應為 ' + order.join(' → ');
    var got = sh.photos.length;
    $('#seqSteps').innerHTML = order.map(function (nm, i) {
      var cls = sh.seq_err ? (i < got ? 'bad' : '') : (i < got ? 'ok' : '');
      return '<span class="' + cls + '">' + esc(nm) + (i < got ? (sh.seq_err ? ' ✗' : ' ✓') : ' …') + '</span>';
    }).join('');
    $('#seqMsg').innerHTML = sh.seq_err ? '<b style="color:#c62828">順序異常：' + esc(sh.seq_err) + '</b>' : '<span class="muted">順序不對時，這張紙標成「順序異常」並亮 ALARM 燈，不算 OK。</span>';
  }
  function rejudge(j) {
    var sh = S.shown; if (!sh || sh.sid === null || sh.sid === undefined) return;
    var go = function () {
      post('/api/aoi/rejudge', { sid: sh.sid, judge: j }).then(function (r) {
        if (!r || !r.ok) return;
        var keep = S.phIdx; r.sheet.folder = r.sheet.folder || sh.folder;
        if (!$('#phAuto').checked) S.pin = r.sheet;
        S.shown = r.sheet; S.phIdx = keep; S.sheetKey = '';
        drawSheet(r.sheet, S.last && S.last.aoi ? S.last.aoi.snap : null);
        toast(j ? '已改判為 ' + j : '已還原 IV4 判定');
      });
    };
    confirmBox(j ? '把第 ' + (sh.no === null || sh.no === undefined ? '#' + sh.seq : fmtInt(sh.no)) + ' 張紙改判為 ' + j + '？' : '還原成 IV4 的判定？',
      '數量統計和 NG 率會立即重算，並記錄改判時間、原判定和帳號。', go);
  }
  $('#rjOk').onclick = function () { rejudge('OK'); };
  $('#rjNg').onclick = function () { rejudge('NG'); };
  $('#rjBack').onclick = function () { rejudge(null); };
  function ngShot(dir) {
    var sh = S.shown; if (!sh) return;
    var i = S.phIdx + dir;
    while (i >= 0 && i < sh.photos.length && sh.photos[i].judge !== 'NG') i += dir;
    if (i >= 0 && i < sh.photos.length) phGo(i);
  }
  $('#phNgShotPrev').onclick = function () { ngShot(-1); };
  $('#phNgShotNext').onclick = function () { ngShot(1); };
  function ngSheet(dir) {
    var sn = S.last && S.last.aoi ? S.last.aoi.snap : null;
    var sh = S.shown;
    var folder = (sh && sh.folder) || (sn && sn.batch ? sn.batch.name : '');
    if (!folder) { toast('還沒有資料夾', true); return; }
    api('/api/aoi/ng?folder=' + encodeURIComponent(folder)).then(function (d) {
      var seqs = (d.rows || []).map(function (r) { return r.seq; }).filter(function (x) { return x !== null; }).sort(function (a, b) { return a - b; });
      var cur = sh ? sh.seq : (dir < 0 ? Infinity : -Infinity);
      var pick = dir < 0 ? seqs.filter(function (x) { return x < cur; }).pop() : seqs.filter(function (x) { return x > cur; })[0];
      if (pick === undefined) { toast(dir < 0 ? '前面沒有 NG 紙了' : '後面沒有 NG 紙了'); return; }
      viewSheet(d.folder || folder, pick);
    }).catch(function (e) { toast(e.message, true); });
  }
  $('#phNgPrev').onclick = function () { ngSheet(-1); };
  $('#phNgNext').onclick = function () { ngSheet(1); };
  $('#phImg').addEventListener('error', function () { this.hidden = true; $('#phMsg').textContent = '照片已不在硬碟（只存 NG 時 OK 的照片會刪除）'; });
  function phGo(i) { var sh = S.shown; if (!sh) return; $('#phAuto').checked = false; S.pin = sh; S.phIdx = Math.max(0, Math.min(i, sh.photos.length - 1)); drawSheet(sh, S.last && S.last.aoi ? S.last.aoi.snap : null); }
  $('#phFirst').onclick = function () { phGo(0); };
  $('#phPrev').onclick = function () { phGo(S.phIdx - 1); };
  $('#phNext').onclick = function () { phGo(S.phIdx + 1); };
  $('#phAuto').onchange = function () { if (this.checked) { S.pin = null; S.sheetKey = ''; if (S.last) update(S.last); } };
  $('#btnAStart').onclick = function () { post('/api/aoi/press', { key: 'start_btn' }).then(function (r) { if (r && r.ok) { $('#phAuto').checked = true; S.pin = null; S.sheetKey = ''; } }); };
  $('#btnAStop').onclick = function () { post('/api/aoi/press', { key: 'stop_btn' }); };

  // ---------------------------------------------------------------- NG 分析
  function loadNg(quiet) {
    return api('/api/aoi/batches').then(function (j) {
      var sel = $('#ngFolder'), cur = j.current;
      var list = j.batches.slice();
      if (cur && list.indexOf(cur) < 0) list.unshift(cur);
      if (!S.ngFolder || list.indexOf(S.ngFolder) < 0) S.ngFolder = cur || list[0] || '';
      sel.innerHTML = list.map(function (n) { return '<option value="' + esc(n) + '">' + esc(n) + (n === cur ? '（目前）' : '') + '</option>'; }).join('') || '<option value="">（沒有資料夾）</option>';
      sel.value = S.ngFolder;
      return api('/api/aoi/ng?folder=' + encodeURIComponent(S.ngFolder));
    }).then(function (d) {
      var head = d.head || S.tags.map(function (t) { return t.name + '(' + t.device + ')'; });
      $('#ngInfo').textContent = 'NG 紙張 ' + d.rows.length + ' 張 · 每筆帶入 NG 當下的數據採樣值';
      var pos = feat('position'), pc = pos ? 2 : 0;
      $('#ngHead').innerHTML = '<tr><th>時間</th><th>照片</th><th>紙張序號</th><th>照片數</th><th>NG 照片</th>' + (pos ? '<th>NG 位置</th><th>順序檢查</th>' : '') + head.map(function (h) { return '<th>' + esc(h) + '</th>'; }).join('') + '</tr>';
      $('#ngBody').innerHTML = d.rows.length ? d.rows.slice().reverse().map(function (r) {
        return '<tr><td>' + esc(r.time) + '</td><td><button class="btn plain small" data-ngv="' + r.seq + '">看照片</button></td><td class="mono">' + (r.no === null ? '#' + r.seq : fmtInt(r.no)) + '</td><td>' + r.photos + '</td><td style="color:#b4372f;font-weight:700">' + r.ng_photos + '</td>' + (pos ? '<td>' + esc(r.pos || '') + '</td><td' + (r.seq_err ? ' style="color:#b4372f"' : '') + '>' + esc(r.seq_err || '正常') + '</td>' : '') +
          r.values.map(function (v) { return '<td class="mono">' + esc(v) + '</td>'; }).join('') + '</tr>';
      }).join('') : '<tr><td colspan="' + (5 + pc + head.length) + '" class="muted">這個資料夾沒有 NG 紙張</td></tr>';
      $$('[data-ngv]').forEach(function (b) { b.onclick = function () { viewSheet(d.folder, +b.getAttribute('data-ngv')); }; });
    }).catch(function (e) { if (!quiet) toast(e.message, true); });
  }
  $('#ngFolder').onchange = function () { S.ngFolder = this.value; loadNg(); };
  function viewSheet(folder, seq) {
    api('/api/aoi/sheet?folder=' + encodeURIComponent(folder) + '&seq=' + seq).then(function (sh) {
      if (!sh || !sh.photos) { toast('找不到這張紙的照片', true); return; }
      sh.folder = sh.folder || folder;
      $('#phAuto').checked = false; S.pin = sh; S.phIdx = 0; S.sheetKey = '';
      var ng = sh.photos.map(function (p) { return p.judge; }).indexOf('NG'); if (ng >= 0) S.phIdx = ng;
      S.shown = sh;  // 先記住要看的紙，切換分頁時才不會把照片位置重設成第 1 張
      showTab('aoi'); showSub('aoi', 'home');
      S.sheetKey = 'pin'; S.shown = sh; drawSheet(sh, S.last && S.last.aoi ? S.last.aoi.snap : null);
    }).catch(function (e) { toast(e.message, true); });
  }
  $('#btnNgExport').onclick = function () {
    var f = S.ngFolder;
    if (native() && window.pywebview.api.save_ng_csv) {
      window.pywebview.api.save_ng_csv(f).then(function (p) { if (p) toast('已另存到 ' + p); }).catch(function (e) { toast('另存失敗：' + e, true); });
    } else { var a = document.createElement('a'); a.href = '/api/aoi/ng_csv?folder=' + encodeURIComponent(f); a.download = 'NG分析.csv'; document.body.appendChild(a); a.click(); a.remove(); }
  };

  // ---------------------------------------------------------------- 相機設定（IV4 指令）
  function iv4(op, extra) {
    var body = extra || {}; body.op = op;
    return api('/api/iv4/cmd', { json: body }).then(function (r) { if (!r.ok) throw new Error(r.error || '失敗'); return r.result; });
  }
  function camEnter() {
    var a = S.last && S.last.aoi;
    if (a && a.iv4.connected && !S.camLoaded) camLoadAll(true);
    bkLoad();
  }
  // ---- IV4 設定備份／比較／還原
  function bk(op, extra) {
    var body = extra || {}; body.op = op;
    return api('/api/iv4/backup', { json: body }).then(function (r) { if (!r.ok) throw new Error(r.error || '失敗'); return r.result; });
  }
  function bkLoad() {
    if ($('#cardIv4Bk').hidden) return;
    bk('list').then(function (list) {
      var ro = lvl('aoi.backup') < 2;
      $('#bkBody').innerHTML = list.map(function (b) {
        if (b.bad) return '<tr><td class="l mono">' + esc(b.file) + '</td><td class="muted">檔案讀不到</td><td></td></tr>';
        var pg = b.programs.length === 1 ? 'P' + ('00' + b.programs[0][0]).slice(-3) + ' ' + esc(b.programs[0][1]) : b.programs.length + ' 個程式';
        return '<tr><td class="l">' + esc(b.time) + (b.by ? '<br><span class="muted small">' + esc(b.by) + '</span>' : '') + '</td><td class="l">' + pg + '</td><td><span class="ops">' +
          '<button class="btn plain small" data-bkcmp="' + esc(b.file) + '" type="button">比較</button>' +
          (ro ? '' : '<button class="btn pri small" data-bkres="' + esc(b.file) + '" type="button">還原</button><button class="btn danger small" data-bkdel="' + esc(b.file) + '" type="button">刪除</button>') + '</span></td></tr>';
      }).join('') || '<tr><td colspan="3" class="muted">還沒有備份</td></tr>';
      $$('[data-bkcmp]').forEach(function (b) { b.onclick = function () { bkCompare(b.getAttribute('data-bkcmp'), false); }; });
      $$('[data-bkres]').forEach(function (b) { b.onclick = function () { bkCompare(b.getAttribute('data-bkres'), true); }; });
      $$('[data-bkdel]').forEach(function (b) { b.onclick = function () {
        var f = b.getAttribute('data-bkdel');
        confirmBox('刪除備份', '確定要刪除這份 IV4 備份嗎？刪除後不能復原。', function () {
          bk('delete', { file: f }).then(function () { toast('已刪除'); bkLoad(); }).catch(function (e) { toast(e.message, true); });
        });
      }; });
    }).catch(function (e) { $('#bkBody').innerHTML = '<tr><td colspan="3" class="muted">' + esc(e.message) + '</td></tr>'; });
  }
  function bkReportHtml(rep, done) {
    return rep.map(function (r) {
      var head = '<b>P' + ('00' + r.program).slice(-3) + ' ' + esc(r.name) + '</b>';
      if (done) {
        var bad = r.failed.concat(r.left.map(function (x) { return x + '：寫完核對仍不一樣'; }));
        return '<p>' + head + '：寫入 ' + r.written + ' 項' + (bad.length ? '，<span class="st-off">' + bad.length + ' 項沒成功</span><br>' + bad.map(esc).join('<br>') : '，核對一致') + '</p>';
      }
      if (r.failed.length) return '<p>' + head + '：' + r.failed.map(esc).join('、') + '</p>';
      if (!r.diffs.length) return '<p>' + head + '：和目前 IV4 一樣</p>';
      return '<p>' + head + '：' + r.diffs.length + ' 項不一樣</p><table class="t"><thead><tr><th class="l">項目</th><th>目前 IV4</th><th>備份</th></tr></thead><tbody>' +
        r.diffs.map(function (d) { return '<tr><td class="l">' + esc(d.item) + '</td><td class="mono">' + esc(d.now === null ? '讀不到' : d.now) + '</td><td class="mono">' + esc(d.backup) + '</td></tr>'; }).join('') + '</tbody></table>';
    }).join('');
  }
  function bkCompare(file, thenRestore) {
    toast('和 IV4 比較中…');
    bk('compare', { file: file }).then(function (rep) {
      var n = rep.reduce(function (s, r) { return s + r.diffs.length; }, 0);
      var btns = [{ text: thenRestore ? '取消' : '關閉' }];
      if (thenRestore && n) btns.push({ text: '寫回 ' + n + ' 項', cls: 'pri', onClick: function () {
        toast('還原中…');
        bk('restore', { file: file }).then(function (r2) { closeModal(); modal('還原結果', bkReportHtml(r2, true), [{ text: '關閉' }]); camLoadAll(true); })
          .catch(function (e) { toast(e.message, true); });
        return false;
      } });
      modal(thenRestore ? '還原 IV4 設定' : '和目前 IV4 比較', (thenRestore && n ? '<p class="note">下面這些項目會改成備份的值，寫完會再讀一次核對。</p>' : '') + bkReportHtml(rep, false), btns);
    }).catch(function (e) { toast(e.message, true); });
  }
  $('#btnBkSave').onclick = function () {
    var sc = $('#bkScope').value;
    toast(sc === 'all' ? '逐一讀取 P000～P031，約需 1～2 分鐘…' : '讀取中…');
    bk('backup', { scope: sc }).then(function (r) { toast('已備份 ' + r.programs + ' 個程式'); bkLoad(); }).catch(function (e) { toast(e.message, true); });
  };
  function camLoadAll(quiet) {
    S.camLoaded = true;
    return iv4('scan').then(function (tools) { S.camTools = tools; renderTools(); return camReadFn(); })
      .then(function () { if (!quiet) toast('已重新讀取 IV4 設定'); })
      .catch(function (e) { S.camLoaded = false; if (!quiet) toast(e.message, true); });
  }
  function camReadFn() { return iv4('ftp_read', { cond: +$('#camFnCond').value }).then(function (n) { $('#camFnCur').textContent = n || '（空白）'; }); }
  function renderTools() {
    var a = S.last && S.last.aoi, prog = a ? a.iv4.info.program : null, notes = (a && a.notes && a.notes[String(prog)]) || {};
    $('#camTools').innerHTML = S.camTools.length ? S.camTools.map(function (t) {
      var n = (t.tool < 10 ? '0' : '') + t.tool;
      return '<tr><td>' + n + '</td><td><input class="in" data-note="' + t.tool + '" value="' + esc(notes[String(t.tool)] || (t.tool === 0 ? '位置補正' : '')) + '" placeholder="自訂名稱" style="width:120px"></td>' +
        '<td class="mono">' + (t.lower === null ? '-' : t.lower) + '</td><td><input class="in num" data-lo="' + t.tool + '" value="' + (t.lower === null ? '' : t.lower) + '" inputmode="numeric"></td>' +
        '<td class="mono">' + (t.upper === null ? '-' : t.upper) + '</td><td><input class="in num" data-hi="' + t.tool + '" value="' + (t.upper === null ? '' : t.upper) + '" inputmode="numeric"></td>' +
        '<td><span class="ops"><button class="btn plain small" data-trd="' + t.tool + '">讀取</button><button class="btn pri small ops-only" data-twr="' + t.tool + '">寫入</button></span></td></tr>';
    }).join('') : '<tr><td colspan="7" class="muted">沒有讀到工具（確認 IV4 已連線並在運轉中）</td></tr>';
    $$('[data-note]').forEach(function (el) { el.onchange = function () { iv4('note', { tool: +el.getAttribute('data-note'), note: el.value }).catch(function (e) { toast(e.message, true); }); }; });
    $$('[data-trd]').forEach(function (b) { b.onclick = function () { var n = +b.getAttribute('data-trd'); iv4('read_tool', { tool: n }).then(function (t) { replaceTool(t); toast('已讀取工具 ' + n); }).catch(function (e) { toast(e.message, true); }); }; });
    $$('[data-twr]').forEach(function (b) {
      b.onclick = function () {
        var n = +b.getAttribute('data-twr'), lo = $('[data-lo="' + n + '"]').value.trim(), hi = $('[data-hi="' + n + '"]').value.trim();
        if ((lo && !/^\d{1,7}$/.test(lo)) || (hi && !/^\d{1,7}$/.test(hi))) { toast('界定值需為 0～9999999 的整數', true); return; }
        iv4('write_tool', { tool: n, lower: lo === '' ? null : +lo, upper: hi === '' ? null : +hi }).then(function (t) { replaceTool(t); toast('工具 ' + n + ' 界定值已寫入'); }).catch(function (e) { toast(e.message, true); });
      };
    });
  }
  function replaceTool(t) { S.camTools = S.camTools.map(function (x) { return x.tool === t.tool ? t : x; }); renderTools(); }
  function camRender(s, a) {
    var rw = (a.iv4 && a.iv4.raw) || [], rt = rw.length ? rw.join('\n') : '還沒收到（要開「IV4 自動傳送」）';
    if ($('#camRaw').textContent !== rt) $('#camRaw').textContent = rt;
    var iv = a.iv4, inf = iv.info, con = iv.connected;
    var c = $('#camConn'); c.textContent = '● ' + (con ? '已連線' : iv.state); c.className = con ? 'st-ok' : (iv.state === '連線失敗' ? 'st-bad' : 'st-off');
    var b = $('#btnCamConn'); b.textContent = iv.want ? '中斷' : '連線'; b.className = 'btn small ops-only ' + (iv.want ? 'danger' : 'plain');
    $('#camAddr').textContent = 'IP ' + a.iv4_ip + '　Port ' + a.iv4_port + '（TCP/IP 無協議）' + (inf.model ? '　·　' + inf.model + ' ' + inf.version : '') + (iv.last_error && !con ? '　' + iv.last_error : '');
    $('#camRun').textContent = !con ? '-' : (inf.run ? '運轉中' : '設定中'); $('#camRun').style.color = con && inf.run ? '#17803d' : '';
    $('#camErr').textContent = !con ? '-' : (inf.error ? '錯誤 ' + inf.error_no : '無'); $('#camErr').style.color = con && inf.error ? '#c23b32' : '';
    $('#camWarn').textContent = !con ? '-' : (inf.warn ? '警告 ' + inf.warn_no : '無'); $('#camWarn').style.color = con && inf.warn ? '#a15c00' : '';
    var pn = inf.program, pname = inf.program_name || '';
    $('#camProgNow').textContent = '目前執行 ' + (pn === null || pn === undefined ? '-' : 'P' + ('00' + pn).slice(-3) + ' ' + pname);
    $('#camThTitle').textContent = '判定界定值（目前程式 ' + (pn === null || pn === undefined ? '-' : 'P' + ('00' + pn).slice(-3)) + '）';
    var sel = $('#camProgSel'), names = a.names || {};
    var sig = JSON.stringify(names) + '|' + pn;
    if (sel.dataset.sig !== sig) {
      var keep = sel.dataset.user === '1' ? sel.value : String(pn === null || pn === undefined ? 0 : pn);
      var opts = [];
      for (var i = 0; i < 128; i++) opts.push('<option value="' + i + '">P' + ('00' + i).slice(-3) + (names[String(i)] ? '　' + esc(names[String(i)]) : '') + (i === pn ? '（執行中）' : '') + '</option>');
      sel.innerHTML = opts.join(''); sel.value = keep; sel.dataset.sig = sig;
      var ni = $('#camProgName'); if (document.activeElement !== ni && ni.dataset.user !== '1') ni.value = names[keep] || (String(pn) === keep ? pname : '');
    }
    var st = inf.stats;
    $('#camTrig').textContent = con && st ? fmtInt(st.trigger) : '-'; $('#camTrigErr').textContent = con && st ? fmtInt(st.trig_err) : '-';
    $('#camRfc').textContent = con && inf.rfc !== null && inf.rfc !== undefined ? fmtInt(inf.rfc) : '-';
    $('#camTime').textContent = 'IV4 時間 ' + (con && inf.time ? inf.time + '（與電腦差 ' + (inf.time_diff || 0) + ' 秒）' : '-');
    ['#btnCamT1', '#btnCamWc', '#btnCamReload', '#btnCamSwitch', '#btnCamRename', '#btnCamStc', '#btnCamSync', '#btnCamScan', '#btnCamFn'].forEach(function (x) { $(x).disabled = !con; });
    if (con && pn !== null && pn !== undefined && S.camProg !== pn) { S.camProg = pn; S.camLoaded = false; }  // 換程式：重新讀工具
    if (con && !S.camLoaded) camLoadAll(true);
    if (!con) { S.camLoaded = false; S.camProg = null; }
  }
  $('#btnCamConn').onclick = function () { var a = S.last && S.last.aoi; post(a && a.iv4.want ? '/api/iv4/disconnect' : '/api/iv4/connect'); };
  $('#camProgSel').onchange = function () { this.dataset.user = '1'; var names = (S.last && S.last.aoi.names) || {}; $('#camProgName').value = names[this.value] || ''; $('#camProgName').dataset.user = '0'; };
  $('#camProgName').addEventListener('input', function () { this.dataset.user = '1'; });
  $('#btnCamSwitch').onclick = function () {
    var n = +$('#camProgSel').value;
    confirmBox('切換程式', '確定要把 IV4 切換到 P' + ('00' + n).slice(-3) + ' 嗎？', function () {
      iv4('switch', { no: n }).then(function (name) { $('#camProgSel').dataset.user = '0'; $('#camProgName').dataset.user = '0'; $('#camProgName').value = name; toast('已切換到 P' + ('00' + n).slice(-3) + ' ' + name); }).catch(function (e) { toast(e.message, true); });
    });
  };
  $('#btnCamRename').onclick = function () {
    var cur = S.last && S.last.aoi.iv4.info.program, sel = +$('#camProgSel').value, nm = $('#camProgName').value.trim();
    if (sel !== cur) { toast('IV4 只能改目前執行中程式的名稱，請先切換到 P' + ('00' + sel).slice(-3), true); return; }
    iv4('rename', { name: nm }).then(function (name) { $('#camProgName').dataset.user = '0'; toast('程式名稱改為 ' + name); }).catch(function (e) { toast(e.message, true); });
  };
  $('#btnCamT1').onclick = function () { iv4('trigger').then(function () { toast('已送出觸發（T1）'); }).catch(function (e) { toast(e.message, true); }); };
  $('#btnCamWc').onclick = function () { iv4('clear_warn').then(function () { toast('已清除警告'); }).catch(function (e) { toast(e.message, true); }); };
  $('#btnCamReload').onclick = function () { camLoadAll(false); };
  $('#btnCamScan').onclick = function () { camLoadAll(false); };
  $('#btnCamStc').onclick = function () { confirmBox('重置統計', '確定要重置 IV4 目前程式的統計資訊（觸發數、OK/NG 次數）嗎？', function () { iv4('stats_reset').then(function () { toast('統計已重置'); }).catch(function (e) { toast(e.message, true); }); }); };
  $('#btnCamSync').onclick = function () { iv4('sync_time').then(function () { toast('IV4 時間已與電腦同步'); }).catch(function (e) { toast(e.message, true); }); };
  $('#camFnCond').onchange = function () { camReadFn().catch(function (e) { toast(e.message, true); }); };
  $('#btnCamFn').onclick = function () {
    var cond = +$('#camFnCond').value, nm = $('#camFnNew').value.trim();
    if (!nm) { toast('請輸入新檔名', true); return; }
    iv4('ftp_write', { cond: cond, name: nm }).then(function () { $('#camFnNew').value = ''; toast('FTP 檔名已寫入'); return camReadFn(); }).catch(function (e) { toast(e.message, true); });
  };

  // ---------------------------------------------------------------- 設定：AOI / FTP
  function aoiPreview() {
    var el = $('#aoiPreview'); if (!el) return;
    var p2 = function (n) { return (n < 10 ? '0' : '') + n; }, d = new Date();
    var nm = ($('#aoiNameIn').value || '').replace(/[\\/:*?"<>|]/g, '_').trim() || 'AOI';
    el.textContent = d.getFullYear() + p2(d.getMonth() + 1) + p2(d.getDate()) + '_' + p2(d.getHours()) + p2(d.getMinutes()) + p2(d.getSeconds()) + '_' + nm;
    var c = S.last && S.last.aoi && S.last.aoi.cap;
    $('#aoiUsed').textContent = c ? fmtGB(c.used) + ' / ' + fmtGB(c.limit) + (c.ready ? '' : '（計算中）') : '-';
  }
  $('#aoiNameIn').addEventListener('input', aoiPreview);
  // 印刷輪清單（設定｜即時數據 → 曲線圖與車速）
  function renderWheels() {
    var sp = S.form.speed, sel = $('#wheelSel'), cur = sel.value || sp.wheel;
    var names = sp.wheels.map(function (w) { return w.name; });
    if (names.indexOf(cur) < 0) cur = sp.wheel;
    sel.innerHTML = sp.wheels.map(function (w) { return '<option value="' + esc(w.name) + '">' + esc(w.name) + '（' + w.circ + ' mm）</option>'; }).join('');
    sel.value = cur;
    var can = lvl('prod.circ') >= 2;
    $('#wheelBody').innerHTML = sp.wheels.map(function (w, i) {
      var on = w.name === cur;
      return '<tr' + (on ? ' class="hl"' : '') + '><td>' + (on ? '<b class="st-ok">● 使用中</b>' : '<span class="muted">○</span>') + '</td>' +
        '<td><input class="in" data-wn="' + i + '" value="' + esc(w.name) + '" maxlength="30" style="width:170px"' + (can ? '' : ' disabled') + '></td>' +
        '<td><input class="in num" data-wc="' + i + '" value="' + esc(w.circ) + '" inputmode="decimal" style="width:110px"' + (can ? '' : ' disabled') + '></td>' +
        '<td>' + (on ? '<span class="muted small">使用中不能刪</span>' : '<button class="btn bad small" data-wd="' + i + '" type="button"' + (can ? '' : ' disabled') + '>刪除</button>') + '</td></tr>';
    }).join('');
    $$('[data-wn]').forEach(function (el) { el.onchange = function () { var i = +el.getAttribute('data-wn'), old = sp.wheels[i].name; sp.wheels[i].name = el.value.trim(); if ($('#wheelSel').value === old) { renderWheels(); $('#wheelSel').value = sp.wheels[i].name; } renderWheels(); }; });
    $$('[data-wc]').forEach(function (el) { el.onchange = function () { var v = parseFloat(el.value); sp.wheels[+el.getAttribute('data-wc')].circ = isNaN(v) ? el.value : v; renderWheels(); }; });
    $$('[data-wd]').forEach(function (b) { b.onclick = function () { sp.wheels.splice(+b.getAttribute('data-wd'), 1); renderWheels(); }; });
    var w = null; sp.wheels.forEach(function (x) { if (x.name === sel.value) w = x; });
    $('#wheelEx').textContent = w && w.circ > 0 ? '線速度 180.0 m/min × 1000 ÷ ' + w.circ + ' ＝ ' + Math.round(180000 / w.circ) + ' Pcs/min' : '-';
  }
  $('#wheelSel').addEventListener('change', function () { renderWheels(); });
  $('#btnWheelAdd').onclick = function () {
    var n = $('#wheelName').value.trim(), c = parseFloat($('#wheelCirc').value), sp = S.form.speed;
    if (!n) { toast('請輸入名稱', true); return; }
    if (sp.wheels.some(function (w) { return w.name.toLowerCase() === n.toLowerCase(); })) { toast('名稱「' + n + '」已經有了', true); return; }
    if (isNaN(c) || c < 100 || c > 5000) { toast('圓周要填 100～5000 mm', true); return; }
    sp.wheels.push({ name: n, circ: c }); $('#wheelName').value = ''; $('#wheelCirc').value = ''; renderWheels();
    toast('已加入 ' + n + '，按「儲存設定」後生效');
  };
  function recPreview() {
    var p2 = function (n) { return (n < 10 ? '0' : '') + n; }, d = new Date();
    var nm = ($('#recNameIn').value || '').replace(/[\\/:*?"<>|]/g, '_').trim() || '記錄';
    var oc = S.ord.current || {}, pre = [oc.customer, oc.factory, oc.version].filter(function (x) { return x; }).map(function (x) { return x.replace(/[\\/:*?"<>|]/g, '_') + '_'; }).join('');
    $('#recPreview').textContent = pre + nm + '_' + d.getFullYear() + p2(d.getMonth() + 1) + p2(d.getDate()) + '_' + p2(d.getHours()) + p2(d.getMinutes()) + p2(d.getSeconds()) + '.csv';
  }
  $('#recNameIn').addEventListener('input', recPreview);
  $('#btnFtpPw').onclick = function () {
    var has = $('#ftpPwShow').textContent.indexOf('*') === 0;
    modal('變更 FTP 密碼',
      '<div class="fields">' + (has ? '<label>舊密碼<input class="in" type="password" id="fOld" autocomplete="off"></label>' : '') +
      '<label>新密碼（最多 16 字）<input class="in" type="password" id="fNew" maxlength="16" autocomplete="new-password"></label>' +
      '<label>再輸入一次<input class="in" type="password" id="fNew2" maxlength="16" autocomplete="new-password"></label></div>' +
      '<p class="note">改完後 IV4 的 FTP 密碼也要改成一樣，IV4 才能上傳。</p><p class="err" id="fErr"></p>',
      [{ text: '取消' }, { text: '確定', cls: 'pri', onClick: function () {
        var nw = $('#fNew').value, n2 = $('#fNew2').value;
        if (!nw) { $('#fErr').textContent = '請輸入新密碼（要清除請用「忘記密碼（清除）」）'; return false; }
        if (nw !== n2) { $('#fErr').textContent = '兩次輸入的新密碼不一樣'; return false; }
        api('/api/ftp_password', { json: { old: has ? $('#fOld').value : '', new: nw } }).then(function (r) {
          if (r.ok) { closeModal(); $('#ftpPwShow').textContent = '********'; toast('FTP 密碼已變更'); } else $('#fErr').textContent = r.error;
        }).catch(function (e) { $('#fErr').textContent = e.message; });
        return false;
      } }]);
  };
  $('#btnFtpPwClear').onclick = function () {
    confirmBox('忘記密碼（清除）', '確定要清除 FTP 密碼嗎？清除後任何密碼都能用 FTP 帳號登入，請盡快重新設定。', function () {
      post('/api/ftp_password', { clear: true }).then(function (r) { if (r && r.ok) { $('#ftpPwShow').textContent = '（未設定，任何密碼都可登入）'; toast('FTP 密碼已清除'); } });
    });
  };
  $('#btnIv4Test').onclick = function () {
    var ip = $('[data-k="iv4.ip"]').value.trim(), port = parseInt($('[data-k="iv4.port"]').value, 10);
    toast('測試連線 ' + ip + ':' + port + '…');
    api('/api/iv4/test', { json: { ip: ip, port: port } }).then(function (r) { toast(r.ok ? 'IV4 連線成功：' + r.result : 'IV4 連線失敗：' + r.error, !r.ok); }).catch(function (e) { toast(e.message, true); });
  };

  // ---------------------------------------------------------------- 帳號與權限（v4.1）
  var LV = ['隱藏', '只能看', '可以改'];
  function lvl(key) { var v = S.me.levels && S.me.levels[key]; return v === undefined ? 0 : v; }
  function subAllowed(sub) {
    var me = S.me, c = me.can || {};
    if (!me.logged_in) return false;
    if (sub === 'pub') return true;
    if (sub === 'conn') return lvl('conn') > 0;
    if (sub === 'data') return lvl('live.tags') > 0 || lvl('prod.circ') > 0;
    if (sub === 'aoi') return lvl('aoi.dev') > 0;
    if (sub === 'alarm') return lvl('alarm.list') > 0 || lvl('alarm.reset') > 0;
    if (sub === 'order') return lvl('order.cust') > 0;
    if (sub === 'notify') return lvl('feat.notify') > 0 && meFeat('notify');
    if (sub === 'fac') return lvl('fac.clear') > 0 || lvl('fac.save') > 0 || lvl('fac.backup') > 0;
    if (sub === 'perm') return !!(c.accounts || c.perms || c.autologout || c.buttons_view || c.features);
    if (sub === 'vendor') return !!me.vendor_page;
    return false;
  }
  function setNeedsSave(sub) {
    if (sub === 'alarm') return lvl('alarm.list') >= 2 || lvl('alarm.reset') >= 2;
    if (sub === 'aoi') return lvl('aoi.dev') >= 2 || lvl('aoi.timing') >= 2 || lvl('aoi.tools') >= 2;
    if (sub === 'pub') return lvl('data.file') >= 2 || lvl('prod.delay') >= 2 || !!(S.me.can || {}).features || lvl('prod.shift') >= 2 || lvl('data.backup') >= 2 || (meFeat('oee') && lvl('prod.oee') >= 2) ||
      (meFeat('reject') && lvl('prod.reject') >= 2) || (meFeat('downtime') && lvl('prod.stop') >= 2) || (meFeat('report') && lvl('data.report') >= 2);
    if (sub === 'notify') return lvl('feat.notify') >= 2;
    if (sub === 'fac') return false;
    if (sub === 'data') return lvl('live.tags') >= 2 || lvl('prod.circ') >= 2;
    if (sub === 'order') return false;
    if (sub === 'perm' || sub === 'vendor') return true;
    var k = { conn: 'conn', data: 'live.tags', aoi: 'aoi.dev' }[sub];
    return k ? lvl(k) >= 2 : true;
  }
  function setMe(me, fresh) {
    me = me || { logged_in: false };
    if (fresh) S.meGen = (S.meGen || 0) + 1;  // 登入、登出後，舊的輪詢結果不要蓋掉新的身分
    var was = S.me.logged_in, oldKey = S.me.user + '|' + S.me.kind + '|' + JSON.stringify(S.me.levels || {}) + JSON.stringify(S.me.can || {}) + JSON.stringify(S.me.features || {});
    S.me = { logged_in: !!me.logged_in, name: me.name || '未登入', user: me.user || '', kind: me.kind || '', rank: me.rank || 0,
      remain: me.remain, idle_limit: me.idle_limit, levels: me.levels || {}, features: me.features || {}, buttons: me.buttons || {},
      can: me.can || {}, vendor_page: !!me.vendor_page, expire: me.expire };
    S.remainAt = (me.remain === null || me.remain === undefined) ? 0 : Date.now() + me.remain * 1000;
    document.body.classList.toggle('logged', S.me.logged_in);
    $('#userChip').textContent = S.me.logged_in ? '登入身分　' + S.me.name : '未登入';
    $('#btnLogout').hidden = !S.me.logged_in;
    $('#btnLogin').hidden = S.me.logged_in || S.role !== 'admin';
    remainTick();
    $$('#sub-set .pills a').forEach(function (a) { a.hidden = !subAllowed(a.getAttribute('data-sub')); });
    var newKey = S.me.user + '|' + S.me.kind + '|' + JSON.stringify(S.me.levels) + JSON.stringify(S.me.can) + JSON.stringify(S.me.features);
    if (S.tab === 'set') {
      if (!S.me.logged_in) { showTab('mon'); if (was) toast('已登出（閒置太久或帳號失效）', true); return; }
      if (newKey !== oldKey) {
        if (!subAllowed(S.sub.set)) showSub('set', 'pub');
        else { applyFieldPerms(); $('#setFoot').hidden = !setNeedsSave(S.sub.set); }
      }
    }
  }
  function remainTick() {
    var el = $('#userRemain'); if (!el) return;
    if (!S.me.logged_in || !S.remainAt) { el.textContent = ''; return; }
    var r = Math.max(0, Math.round((S.remainAt - Date.now()) / 1000));
    el.textContent = '自動登出 ' + Math.floor(r / 60) + ':' + (r % 60 < 10 ? '0' : '') + (r % 60);
  }
  setInterval(remainTick, 1000);
  // 有操作就重算自動登出時間（每 15 秒最多通知一次）
  var lastTouch = 0;
  function touch() {
    if (!S.me.logged_in || Date.now() - lastTouch < 15000) return;
    lastTouch = Date.now();
    api('/api/touch', { json: {} }).then(function (r) { if (r && r.me) setMe(r.me); }).catch(function () {});
  }
  document.addEventListener('pointerdown', touch, true);
  document.addEventListener('keydown', touch, true);

  function loginBox(reason, onOk, onCancel) {
    modal('登入',
      (reason ? '<p class="note" style="color:#b4372f">' + esc(reason) + '</p>' : '') +
      '<div class="fields"><label>帳號<input class="in" id="lbUser" autocomplete="username" autocapitalize="off" spellcheck="false" style="width:200px"></label>' +
      '<label>密碼<input class="in" type="password" id="lbPw" autocomplete="current-password" style="width:200px"></label></div>' +
      '<p class="note">依登入的帳號只顯示能看的分頁和項目。忘記密碼請聯絡祥展自動化。</p><p class="err" id="lbErr"></p>',
      [{ text: '取消', onClick: function () { if (onCancel) onCancel(); } }, { text: '登入', cls: 'pri', onClick: function () {
        var u = $('#lbUser').value.trim(), p = $('#lbPw').value;
        if (!u || !p) { $('#lbErr').textContent = '請輸入帳號和密碼'; return false; }
        fetch('/api/login', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user: u, password: p }) })
          .then(function (r) { return r.json().then(function (j) { return [r.ok, j]; }); })
          .then(function (a) {
            if (!a[0]) { $('#lbErr').textContent = a[1].error || '登入失敗'; $('#lbPw').select(); return; }
            closeModal(); lastTouch = Date.now(); setMe(a[1].me, true); if (onOk) onOk();
          }).catch(function () { $('#lbErr').textContent = '無法連線'; });
        return false;
      } }]);
    var go = function (e) { if (e.key === 'Enter') { e.preventDefault(); var b = $$('#modalBtns button'); b[b.length - 1].click(); } };
    $('#lbUser').addEventListener('keydown', go); $('#lbPw').addEventListener('keydown', go);
  }

  // 設定頁欄位權限：0 隱藏、1 只能看、2 可以改
  function applyFieldPerms() {
    $$('main [data-perm]').forEach(function (box) {
      var v = lvl(box.getAttribute('data-perm'));
      if (box.tagName !== 'SECTION') box.hidden = v === 0;
      var ro = v < 2;
      $$('[data-perm="' + box.getAttribute('data-perm') + '"] input, [data-perm="' + box.getAttribute('data-perm') + '"] select, [data-perm="' + box.getAttribute('data-perm') + '"] button').forEach(function (el) {
        if (el.closest('[data-perm]') !== box) return;
        if (ro || el.getAttribute('data-lock') === '1') el.disabled = true;
        else if (!el.classList.contains('admin-edit')) el.disabled = false;
      });
    });
    var cc = $('#cardChart'); if (cc) cc.hidden = lvl('live.tags') === 0 && lvl('prod.circ') === 0;
    applyFeatures();
  }

  // ---- 權限頁、廠商設定頁、公共頁的功能使用與密碼
  function loadAuth() {
    return api('/api/auth').then(function (j) {
      S.auth = j; S.authEdit = JSON.parse(JSON.stringify(j)); S.authPw = {};
      setMe(j.me);
      renderAuth();
    }).catch(function (e) { toast(e.message, true); });
  }
  function seg(val, max, attrs, disabled) {
    var h = '<span class="seg"' + attrs + '>';
    for (var i = 0; i < 3; i++) h += '<button type="button" data-v="' + i + '"' + (i === val ? ' class="on"' : '') + (disabled || i > max ? ' disabled' : '') + '>' + LV[i] + '</button>';
    return h + '</span>';
  }
  function sw(id, on, disabled, attrs) {
    return '<label class="switch sw-c"><input type="checkbox"' + (id ? ' id="' + id + '"' : '') + (attrs || '') + (on ? ' checked' : '') + (disabled ? ' disabled' : '') + '><i></i><em></em></label>';
  }
  function swUse(on, disabled, attrs) {
    return '<label class="switch sw-c use"><input type="checkbox"' + (attrs || '') + (on ? ' checked' : '') + (disabled ? ' disabled' : '') + '><i></i><em></em></label>';
  }
  function chainOf(it) {
    // 依目前編輯中的值重算各欄上限：[機械廠, 1, 2, 3]
    var cap = it.open ? 2 : 0; if (it.view_only) cap = Math.min(cap, 1);
    var out = [];
    ['oem', 'c1', 'c2', 'c3'].forEach(function (c) { cap = Math.min(cap, it[c]); out.push(cap); });
    return out;
  }
  function renderAuth() {
    var a = S.authEdit, me = S.me, c = me.can || {}, vend = me.vendor_page, names = a.account_names;
    // 功能使用（公共頁、權限頁）
    var featRows = a.features.map(function (f) {
      return '<tr><td class="l">' + esc(f.name) + '</td><td>' + swUse(f.use, !c.features, ' data-feat="' + f.key + '"') + '</td><td class="l muted">' + esc(f.note) + '</td></tr>';
    }).join('') || '<tr><td colspan="3" class="muted">沒有開放的功能</td></tr>';
    $$('.feat-body').forEach(function (tb) { tb.innerHTML = featRows; });
    $$('.feat-note').forEach(function (p) { p.textContent = '只列出開放的功能；誰能切換「使用」開關，由權限表的「功能使用」那一列決定，其他帳戶只能看。選「不使用」時，畫面上相關的分頁和按鈕會隱藏。'; });
    $$('.feat-card').forEach(function (cd) { cd.hidden = !a.features.length; });
    // 我的密碼
    $('#cardMyPw').hidden = !c.own_pw || me.kind === 'temp';
    $('#myPwLabel').innerHTML = '我的密碼<span class="static">' + esc(me.name) + '（' + esc(me.user) + '）</span>';
    // 機械廠解鎖
    $('#cardOemUnlock').hidden = me.kind !== 'oem';
    $('#unlUseBox').hidden = !!a.unlocked; $('#unlOnBox').hidden = !a.unlocked;
    if (a.unlocked) { var r = me.unlock_remain || 0; $('#unlState').textContent = '解鎖中（剩 ' + Math.floor(r / 3600) + ' 小時 ' + Math.floor(r % 3600 / 60) + ' 分）'; }
    if (a.unlocked) $('#permNote').textContent = '';
    // 帳號管理
    $('#cardAcc').hidden = !c.accounts || vend;
    if (a.accounts) {
      $('#accNote').textContent = me.kind === 'acct' ? '「' + me.name + '」可以設定下面層級的帳號和密碼；廠商和機械廠的帳號不會列在這裡。' : '可以設定' + names.join('、') + '的帳號和密碼。';
      $('#accBody').innerHTML = a.accounts.map(function (x) {
        return '<tr><td>' + esc(x.name) + '</td><td><input class="in" data-acc="' + x.rank + '" data-f="user" value="' + esc(x.user) + '" style="width:140px"></td>' +
          '<td><span class="row c"><input class="in pwin" type="password" data-acc="' + x.rank + '" data-f="pw" value="' + esc(x.pw) + '" style="width:140px" autocomplete="off"></span></td>' +
          '<td>' + sw('', x.pw_self, false, ' data-acc="' + x.rank + '" data-f="pw_self"') + '</td>' +
          '<td>' + sw('', x.enabled, false, ' data-acc="' + x.rank + '" data-f="enabled"') + '</td></tr>';
      }).join('');
    }
    // 自動登出、按鈕保護
    $('#cardAuto').hidden = !c.autologout;
    $('#alOn').checked = !!a.autologout.enabled; $('#alMin').value = a.autologout.minutes;
    $('#cardBtn').hidden = !c.buttons_view;
    $('#btnBody').innerHTML = a.buttons.map(function (b) {
      var opts = '<option value="3">' + esc(names[2]) + '</option><option value="2">' + esc(names[1]) + '</option><option value="1">' + esc(names[0]) + '</option>';
      var ro = !c.buttons;
      return '<tr><td class="l">' + esc(b.name) + '</td><td>' + swUse(b.need > 0, ro, ' data-bprot="' + b.key + '"').replace('class="switch sw-c use"', 'class="switch sw-c pw"') + '</td>' +
        '<td>' + (b.need > 0 ? '<select class="in" data-bneed="' + b.key + '" style="width:130px"' + (ro ? ' disabled' : '') + '>' + opts.replace('value="' + b.need + '"', 'value="' + b.need + '" selected') + '</select>' : '—') + '</td></tr>';
    }).join('');
    // 權限表（權限頁）
    $('#cardPerm').hidden = !c.perms || vend;
    if (!vend) renderPermTable('#permHead', '#permBody', false);
    if (me.kind === 'acct') $('#permNote').textContent = '登入的是排序第 ' + me.rank + ' 的帳戶「' + me.name + '」。這裡可以決定下面帳戶每個項目能不能看、能不能改；只會列出廠商開放、而且你看得到的項目；下面的帳戶權限不能高過上面的帳戶。';
    else if (a.unlocked) $('#permNote').textContent = '解鎖中：可以打開廠商鎖住的項目，並調整機械廠和' + names.join('、') + '的權限；下面的帳戶權限不能高過上面的帳戶。';
    else $('#permNote').textContent = '在廠商開放的範圍內，決定' + names.join('、') + '每個項目能不能看、能不能改；下面的帳戶權限不能高過上面的帳戶。';
    // 廠商設定
    if (vend) renderVendor();
    bindAuthInputs();
  }
  function renderPermTable(headSel, bodySel, vendorMode) {
    var a = S.authEdit, me = S.me, names = a.account_names;
    if (!vendorMode && me.kind === 'oem' && a.unlocked) vendorMode = true;  // 機械廠解鎖中：和廠商一樣改整張表
    var cols = vendorMode ? ['oem', 'c1', 'c2', 'c3'] : (me.kind === 'oem' ? ['c1', 'c2', 'c3'] : ['c1', 'c2', 'c3']);
    var colName = { oem: '機械廠', c1: '1. ' + names[0], c2: '2. ' + names[1], c3: '3. ' + names[2] };
    var editable = function (col) {
      if (vendorMode) return true;
      if (!(me.can || {}).perms) return false;
      if (me.kind === 'oem') return col !== 'oem';
      return +col.charAt(1) > me.rank;
    };
    $(headSel).innerHTML = '<tr><th style="width:9%">分類</th><th class="l" style="min-width:220px">項目</th>' + (vendorMode ? '<th style="width:9%">廠商開放</th>' : '') +
      cols.map(function (c) { return '<th>' + esc(colName[c]) + '</th>'; }).join('') + '</tr>';
    $(bodySel).innerHTML = a.items.map(function (it, i) {
      var ch = chainOf(it), idx = { oem: 0, c1: 1, c2: 2, c3: 3 };
      var row = '<tr><td>' + esc(it.cat) + '</td><td class="l">' + esc(it.name) + '</td>';
      if (vendorMode) row += '<td>' + '<label class="switch sw-c open"><input type="checkbox" data-pi="' + i + '" data-col="open"' + (it.open ? ' checked' : '') + '><i></i><em></em></label></td>';
      if (vendorMode && !it.open) return row + '<td colspan="' + cols.length + '" class="muted">— 鎖住，客戶看不到</td></tr>';
      cols.forEach(function (col) {
        var k = idx[col], max = k === 0 ? (it.open ? (it.view_only ? 1 : 2) : 0) : ch[k - 1];
        if (!vendorMode && me.kind === 'acct' && +col.charAt(1) <= me.rank) {
          row += '<td>' + LV[ch[k]] + '</td>';
        } else {
          row += '<td>' + seg(Math.min(it[col], max), max, ' data-pi="' + i + '" data-col="' + col + '"', !editable(col)) + '</td>';
        }
      });
      return row + '</tr>';
    }).join('');
  }
  function renderVendor() {
    var a = S.authEdit, o = a.oem;
    var notes = ['可設定其他帳戶的帳號密碼與權限', '數據、生產參數', '只能基本操作'];
    $('#vAccBody').innerHTML = a.accounts.map(function (x, i) {
      return '<tr><td>' + (i + 1) + '</td><td><span class="ops"><button class="btn plain small" data-mv="' + i + ',-1" type="button"' + (i === 0 ? ' disabled' : '') + '>▲</button><button class="btn plain small" data-mv="' + i + ',1" type="button"' + (i === 2 ? ' disabled' : '') + '>▼</button></span></td>' +
        '<td><input class="in" data-vacc="' + i + '" data-f="name" value="' + esc(x.name) + '" maxlength="12" style="width:110px"></td>' +
        '<td><input class="in" data-vacc="' + i + '" data-f="user" value="' + esc(x.user) + '" style="width:110px"></td>' +
        '<td><span class="row c"><input class="in pwin" type="password" data-vacc="' + i + '" data-f="pw" value="' + esc(x.pw) + '" style="width:120px" autocomplete="off"></span></td>' +
        '<td>' + sw('', x.pw_self, false, ' data-vacc="' + i + '" data-f="pw_self"') + '</td>' +
        '<td>' + sw('', x.enabled, false, ' data-vacc="' + i + '" data-f="enabled"') + '</td><td class="l muted">' + notes[i] + '</td></tr>';
    }).join('');
    $('#oemOn').checked = o.enabled; $('#oemName').value = o.name; $('#oemUser').value = o.user;
    $('#oemPw').value = S.authPw.oem || ''; $('#oemPw2').value = S.authPw.oem2 || '';
    $('#oemPwState').textContent = o.has_pw ? '已設定密碼' : '尚未設定密碼（不能登入）';
    $('#oemAllowBody').innerHTML = a.oem_allow_items.map(function (x) {
      return '<tr><td class="l">' + esc(x[1]) + '</td><td>' + '<label class="switch sw-c allow"><input type="checkbox" data-allow="' + x[0] + '"' + (o.allow[x[0]] ? ' checked' : '') + '><i></i><em></em></label></td></tr>';
    }).join('');
    renderPermTable('#vPermHead', '#vPermBody', true);
    $('#cardTemp').hidden = !(S.me.can || {}).temps;
    $('#cardVendorPw').hidden = S.me.kind !== 'vendor';
    $('#vendorUser').textContent = a.vendor_user || '-';
    var p2 = function (n) { return (n < 10 ? '0' : '') + n; };
    var fmt = function (t) { var d = new Date(t * 1000); return d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate()) + ' ' + p2(d.getHours()) + ':' + p2(d.getMinutes()); };
    $('#tmpBody').innerHTML = (a.temps || []).map(function (t) {
      var st = t.revoked ? '<span class="st-off">已作廢</span>' : (t.valid ? '<span class="st-ok">有效（剩 ' + Math.floor(t.remain / 3600) + ' 小時 ' + Math.floor(t.remain % 3600 / 60) + ' 分）</span>' : '<span class="st-off">已過期</span>');
      var op = t.valid ? '<button class="btn danger small" data-trev="' + esc(t.user) + '" type="button">作廢</button>' : '<button class="btn plain small" data-tdel="' + esc(t.user) + '" type="button">刪除</button>';
      return '<tr><td>' + esc(t.user) + '</td><td class="mono">' + esc(t.pw) + '</td><td>' + t.hours + ' 小時</td><td>' + fmt(t.expire) + '</td><td>' + st + '</td><td>' + op + '</td></tr>';
    }).join('') || '<tr><td colspan="6" class="muted">目前沒有臨時帳號</td></tr>';
    $('#cardUnlock').hidden = S.me.kind !== 'vendor';
    $('#unlBody').innerHTML = (a.unlocks || []).map(function (t) {
      var st = t.revoked ? '<span class="st-off">已作廢</span>' : (t.valid ? '<span class="st-ok">有效（剩 ' + Math.floor(t.remain / 3600) + ' 小時 ' + Math.floor(t.remain % 3600 / 60) + ' 分）</span>' : '<span class="st-off">已過期</span>');
      var op = t.valid ? '<button class="btn danger small" data-urev="' + esc(t.code) + '" type="button">作廢</button>' : '<button class="btn plain small" data-udel="' + esc(t.code) + '" type="button">刪除</button>';
      return '<tr><td class="mono">' + esc(t.code) + '</td><td>' + t.hours + ' 小時</td><td>' + fmt(t.expire) + '</td><td>' + st + '</td><td>' + op + '</td></tr>';
    }).join('') || '<tr><td colspan="5" class="muted">目前沒有解鎖密碼</td></tr>';
  }
  function bindAuthInputs() {
    var a = S.authEdit;
    $$('input[data-feat]').forEach(function (el) { el.onchange = function () {
      var f = a.features.filter(function (x) { return x.key === el.getAttribute('data-feat'); })[0]; f.use = el.checked;
      $$('input[data-feat="' + f.key + '"]').forEach(function (o) { o.checked = el.checked; });
      if (S.sub.set === 'pub') saveAuth({ features: (function () { var o = {}; o[f.key] = { use: f.use }; return o; })() });
    }; });
    $$('[data-acc]').forEach(function (el) { el.onchange = function () {
      var x = a.accounts.filter(function (y) { return y.rank === +el.getAttribute('data-acc'); })[0], f = el.getAttribute('data-f');
      x[f] = el.type === 'checkbox' ? el.checked : el.value.trim();
    }; });
    $$('[data-vacc]').forEach(function (el) { el.onchange = function () {
      var x = a.accounts[+el.getAttribute('data-vacc')], f = el.getAttribute('data-f');
      x[f] = el.type === 'checkbox' ? el.checked : el.value.trim();
      if (f === 'name') { a.account_names = a.accounts.map(function (y) { return y.name; }); renderPermTable('#vPermHead', '#vPermBody', true); bindAuthInputs(); }
    }; });
    $$('[data-mv]').forEach(function (b) { b.onclick = function () {
      var p = b.getAttribute('data-mv').split(','), i = +p[0], j = i + (+p[1]);
      var t = a.accounts[i]; a.accounts[i] = a.accounts[j]; a.accounts[j] = t;
      a.items.forEach(function (it) { var k1 = 'c' + (i + 1), k2 = 'c' + (j + 1), v = it[k1]; it[k1] = it[k2]; it[k2] = v; });
      a.account_names = a.accounts.map(function (y) { return y.name; });
      renderVendor(); bindAuthInputs();
    }; });
    $$('.seg[data-pi] button[data-v]').forEach(function (b) { b.onclick = function () {
      var sp = b.parentNode, it = a.items[+sp.getAttribute('data-pi')], col = sp.getAttribute('data-col');
      it[col] = +b.getAttribute('data-v');
      // 下一層不能高過上一層
      var cols = ['oem', 'c1', 'c2', 'c3'], k = cols.indexOf(col);
      for (var n = k + 1; n < 4; n++) if (it[cols[n]] > it[cols[n - 1]]) it[cols[n]] = it[cols[n - 1]];
      rerenderPerm();
    }; });
    $$('[data-col="open"]').forEach(function (el) { el.onchange = function () { a.items[+el.getAttribute('data-pi')].open = el.checked; rerenderPerm(); }; });
    $$('[data-allow]').forEach(function (el) { el.onchange = function () { a.oem.allow[el.getAttribute('data-allow')] = el.checked; }; });
    $$('[data-bprot]').forEach(function (el) { el.onchange = function () {
      var b = a.buttons.filter(function (x) { return x.key === el.getAttribute('data-bprot'); })[0]; b.need = el.checked ? 3 : 0; renderAuth();
    }; });
    $$('[data-bneed]').forEach(function (el) { el.onchange = function () { a.buttons.filter(function (x) { return x.key === el.getAttribute('data-bneed'); })[0].need = +el.value; }; });
    $$('[data-trev]').forEach(function (b) { b.onclick = function () { var u = b.getAttribute('data-trev'); confirmBox('作廢臨時帳號', '確定要作廢「' + u + '」嗎？已登入的人會被強制登出。', function () { authOp('temp_revoke', { user: u }, '已作廢 ' + u); }); }; });
    $$('[data-tdel]').forEach(function (b) { b.onclick = function () { var u = b.getAttribute('data-tdel'); authOp('temp_delete', { user: u }, '已刪除 ' + u); }; });
    $$('[data-urev]').forEach(function (b) { b.onclick = function () { var u = b.getAttribute('data-urev'); confirmBox('作廢解鎖密碼', '確定要作廢這組解鎖密碼嗎？正在用它解鎖的機械廠會立刻恢復原狀。', function () { authOp('unlock_revoke', { code: u }, '已作廢解鎖密碼'); }); }; });
    $$('[data-udel]').forEach(function (b) { b.onclick = function () { authOp('unlock_delete', { code: b.getAttribute('data-udel') }, '已刪除解鎖密碼'); }; });
  }
  function rerenderPerm() {
    if (S.sub.set === 'vendor') renderPermTable('#vPermHead', '#vPermBody', true);
    else renderPermTable('#permHead', '#permBody', false);
    bindAuthInputs();
  }
  function authOp(op, body, okMsg) {
    return api('/api/auth/' + op, { json: body }).then(function (r) {
      if (r.ok) { toast(okMsg); return loadAuth().then(function () { return true; }); }
      toast(r.error || '失敗', true); return false;
    }).catch(function (e) { toast(e.message, true); return false; });
  }
  $('#alOn').onchange = function () { S.authEdit.autologout.enabled = this.checked; };
  $('#alMin').onchange = function () { S.authEdit.autologout.minutes = parseInt(this.value, 10); };
  ['#oemOn', '#oemName', '#oemUser'].forEach(function (id) { $(id).onchange = function () {
    var o = S.authEdit.oem; o.enabled = $('#oemOn').checked; o.name = $('#oemName').value.trim(); o.user = $('#oemUser').value.trim();
  }; });
  $('#oemPw').oninput = function () { S.authPw.oem = this.value; };
  $('#oemPw2').oninput = function () { S.authPw.oem2 = this.value; };
  function saveAuth(only) {
    pwHideAll();
    var a = S.authEdit, me = S.me, c = me.can || {}, req = only || {};
    if (!only) {
      if (me.vendor_page) {
        req.accounts = a.accounts.map(function (x) { return { rank: x.rank, name: x.name, user: x.user, pw: x.pw, enabled: x.enabled, pw_self: x.pw_self }; });
        req.order = a.accounts.map(function (x) { return x.rank; });
        var pw = S.authPw.oem || '';
        if (pw || S.authPw.oem2) { if (pw !== S.authPw.oem2) { toast('機械廠的兩次新密碼不一樣', true); return; } }
        req.oem = { enabled: a.oem.enabled, name: a.oem.name, user: a.oem.user, allow: a.oem.allow };
        if (pw) req.oem.pw = pw;
      } else if (c.accounts && a.accounts) {
        req.accounts = a.accounts.map(function (x) { return { rank: x.rank, user: x.user, pw: x.pw, enabled: x.enabled, pw_self: x.pw_self }; });
      }
      if (c.perms || me.vendor_page) {
        req.perms = {};
        a.items.forEach(function (it) {
          var o = { '1': it.c1, '2': it.c2, '3': it.c3 };
          if (me.vendor_page || a.unlocked) { o.open = it.open; o.oem = it.oem; }
          req.perms[it.key] = o;
        });
      }
      if (c.autologout) {
        var m = parseInt($('#alMin').value, 10);
        if (!(m >= 1 && m <= 120)) { toast('自動登出時間要 1～120 分鐘', true); return; }
        req.autologout = { enabled: $('#alOn').checked, minutes: m };
      }
      if (c.buttons) { req.buttons = {}; a.buttons.forEach(function (b) { req.buttons[b.key] = b.need; }); }
      if (c.features || me.vendor_page || a.unlocked) {
        req.features = {};
        a.features.forEach(function (f) { var o = {}; if (c.features) o.use = f.use; req.features[f.key] = o; });
        if ((me.vendor_page && S.sub.set === 'vendor') || a.unlocked) {
          // 廠商開放：權限表上「選用功能」那幾列的開關同時決定功能開放
          a.items.forEach(function (it) { if (it.feature) req.features[it.feature] = Object.assign(req.features[it.feature] || {}, { open: it.open }); });
        }
      }
    }
    return api('/api/auth/save', { json: req }).then(function (r) {
      var m = $('#saveMsg'); m.hidden = false;
      if (r.ok) { m.className = 'msg ok'; m.textContent = '設定已儲存並生效。'; toast('設定已儲存'); return loadAuth(); }
      m.className = 'msg bad'; m.innerHTML = '<b>設定有錯誤，尚未儲存：</b><br>' + esc(r.error);
      if (only) { toast(r.error, true); loadAuth(); }
    }).catch(function (e) { toast(e.message, true); });
  }
  function pwChange(oldSel, newSel, new2Sel, okMsg) {
    var o = $(oldSel).value, n = $(newSel).value, n2 = $(new2Sel).value;
    pwHideAll();
    if (!o || !n) { toast('請輸入舊密碼和新密碼', true); return; }
    if (n !== n2) { toast('兩次輸入的新密碼不一樣', true); return; }
    api('/api/auth/password', { json: { old: o, new: n, confirm: n2 } }).then(function (r) {
      if (r.ok) { [oldSel, newSel, new2Sel].forEach(function (s) { $(s).value = ''; }); toast(okMsg); loadAuth(); } else toast(r.error, true);
    }).catch(function (e) { toast(e.message, true); });
  }
  $('#btnMyPw').onclick = function () { pwChange('#myPwOld', '#myPwNew', '#myPwNew2', '密碼已變更'); };
  $('#btnVendorPw').onclick = function () { pwChange('#vPwOld', '#vPwNew', '#vPwNew2', '廠商密碼已變更'); };
  $('#btnUnlUse').onclick = function () {
    var v = $('#unlCode').value.trim(); pwHideAll();
    if (!v) { toast('請輸入解鎖密碼', true); return; }
    authOp('unlock_use', { code: v }, '已解鎖').then(function (ok) { if (ok) $('#unlCode').value = ''; });
  };
  $('#btnUnlEnd').onclick = function () { authOp('unlock_end', {}, '已結束解鎖'); };
  $('#btnUnlAdd').onclick = function () {
    api('/api/auth/genpw').then(function (g) {
      modal('新增機械廠解鎖密碼',
        '<div class="fields"><label>解鎖密碼<span class="row"><input class="in mono" id="uCode" value="' + esc(g.pw) + '" style="width:140px"><button class="btn plain small" id="uGen" type="button">自動產生</button></span></label>' +
        '<label>有效時間（1～72 小時）<input class="in" id="uHours" value="8" inputmode="numeric" style="width:80px"></label></div>' +
        '<p class="note">從按「新增」時開始計時。把這組密碼交給機械廠，他用自己的帳號登入後，在「權限」頁輸入。</p><p class="err" id="uErr"></p>',
        [{ text: '取消' }, { text: '新增', cls: 'pri', onClick: function () {
          var h = parseInt($('#uHours').value, 10);
          if (!(h >= 1 && h <= 72)) { $('#uErr').textContent = '有效時間要 1～72 小時'; return false; }
          api('/api/auth/unlock_add', { json: { code: $('#uCode').value.trim(), hours: h } }).then(function (r) {
            if (r.ok) { closeModal(); toast('已新增解鎖密碼'); loadAuth(); } else $('#uErr').textContent = r.error;
          });
          return false;
        } }]);
      $('#uGen').onclick = function () { api('/api/auth/genpw').then(function (x) { $('#uCode').value = x.pw; }); };
    });
  };
  $('#btnTempAdd').onclick = function () {
    api('/api/auth/genpw').then(function (g) {
      modal('新增臨時帳號',
        '<div class="fields"><label>帳號<input class="in" id="tUser" autocapitalize="off" style="width:150px"></label>' +
        '<label>密碼<span class="row"><input class="in mono" id="tPw" value="' + esc(g.pw) + '" style="width:130px"><button class="btn plain small" id="tGen" type="button">自動產生</button></span></label>' +
        '<label>有效時間（1～72 小時）<input class="in" id="tHours" value="24" inputmode="numeric" style="width:80px"></label></div>' +
        '<p class="note">從按「新增」時開始計時，到期就失效，已登入的人會被強制登出。</p><p class="err" id="tErr"></p>',
        [{ text: '取消' }, { text: '新增', cls: 'pri', onClick: function () {
          var h = parseInt($('#tHours').value, 10);
          if (!(h >= 1 && h <= 72)) { $('#tErr').textContent = '有效時間要 1～72 小時'; return false; }
          api('/api/auth/temp_add', { json: { user: $('#tUser').value.trim(), pw: $('#tPw').value, hours: h } }).then(function (r) {
            if (r.ok) { closeModal(); toast('已新增臨時帳號'); loadAuth(); } else $('#tErr').textContent = r.error;
          });
          return false;
        } }]);
      $('#tGen').onclick = function () { api('/api/auth/genpw').then(function (x) { $('#tPw').value = x.pw; }); };
    });
  };

  // ================================================================ v4.1 步驟 3～6：資料管理、恢復出廠、剔除與警報、停機、報告、照片牆、通知、SPC
  function feat(k) { var x = S.last && S.last.extras; return !!(x && x.features && x.features[k]); }
  function meFeat(k) { return !!(S.me.features || {})[k]; }
  function applyFeatures() {
    $$('main [data-feat]').forEach(function (el) {
      var k = el.getAttribute('data-feat');
      if (!meFeat(k)) el.hidden = true;
      else if (!el.hasAttribute('data-perm') || lvl(el.getAttribute('data-perm')) > 0) el.hidden = false;
    });
    $$('[data-perm-btn]').forEach(function (b) { var v = lvl(b.getAttribute('data-perm-btn')); b.hidden = v === 0; b.disabled = v < 2; });
  }
  function dlLink(a, url) { a.setAttribute('href', url); }

  // ---- 設定頁：讀進來、收集回去（三層以上的設定）
  function extLoad(c) {
    var dt = c.downtime || {}; S.dtReasons = (dt.reasons || []).slice(); renderReasons();
    var rp = c.report || {}, items = rp.items || {};
    $('#rpItems').innerHTML = (S.rpItemList || [['qty', '數量與 NG 率'], ['speed', '車速曲線'], ['speed_set', '設定 vs 實際車速'], ['photos', 'NG 照片'], ['downtime', '停機紀錄'], ['spc', 'SPC 圖']]).map(function (it) {
      return '<label class="inline"><input type="checkbox" data-rpi="' + it[0] + '"' + (items[it[0]] !== false ? ' checked' : '') + '> ' + esc(it[1]) + '</label>';
    }).join('');
    var n = c.notify || {}, q = n.quiet || {};
    $('#nqOn').checked = !!q.enabled; $('#nqFrom').value = q.from || '22:00'; $('#nqTo').value = q.to || '07:00'; $('#nqConn').checked = q.conn_anyway !== false;
    S.nConds = JSON.parse(JSON.stringify(n.conds || {}));
    renderConds();
    if (S.sub.set === 'pub' && meFeat('report') && lvl('data.report') > 0) loadReports();
    applyFeatures();
  }
  function extCollect(c) {
    if (c.downtime) c.downtime.reasons = S.dtReasons.slice();
    if (c.report) { c.report.items = c.report.items || {}; $$('[data-rpi]').forEach(function (x) { c.report.items[x.getAttribute('data-rpi')] = x.checked; }); }
    if (c.notify) {
      c.notify.quiet = { enabled: $('#nqOn').checked, from: $('#nqFrom').value.trim(), to: $('#nqTo').value.trim(), conn_anyway: $('#nqConn').checked };
      c.notify.conds = JSON.parse(JSON.stringify(S.nConds || {}));
    }
    return c;
  }
  function renderReasons() {
    var ro = lvl('prod.stop') < 2;
    $('#dtReasons').innerHTML = S.dtReasons.map(function (r, i) {
      return '<span class="rchip">' + esc(r) + (ro ? '' : '<button type="button" data-rup="' + i + '" title="往前">▲</button><button type="button" data-rdn="' + i + '" title="往後">▼</button><button type="button" data-rdel="' + i + '" title="刪除">✕</button>') + '</span>';
    }).join('') || '<span class="muted small">（沒有原因，停機時只能選「其他」）</span>';
    function mv(i, d) { var j = i + d; if (j < 0 || j >= S.dtReasons.length) return; var t = S.dtReasons[i]; S.dtReasons[i] = S.dtReasons[j]; S.dtReasons[j] = t; renderReasons(); }
    $$('[data-rup]').forEach(function (b) { b.onclick = function () { mv(+b.getAttribute('data-rup'), -1); }; });
    $$('[data-rdn]').forEach(function (b) { b.onclick = function () { mv(+b.getAttribute('data-rdn'), 1); }; });
    $$('[data-rdel]').forEach(function (b) { b.onclick = function () { S.dtReasons.splice(+b.getAttribute('data-rdel'), 1); renderReasons(); }; });
    $('#dtAdd').disabled = ro; $('#dtNew').disabled = ro;
    if (S.form) { var cc = JSON.parse(JSON.stringify(S.form)); cc.downtime = cc.downtime || {}; cc.downtime.reasons = S.dtReasons; cc.oee = cc.oee || {}; cc.oee.planned = $$('[data-plan]').length ? $$('[data-plan]').filter(function (x) { return x.checked; }).map(function (x) { return x.getAttribute('data-plan'); }) : (cc.oee.planned || []); renderPlanned(cc); }
  }
  $('#dtAdd').onclick = function () {
    var v = $('#dtNew').value.trim();
    if (!v) return;
    if (S.dtReasons.indexOf(v) >= 0) { toast('已經有這個原因', true); return; }
    S.dtReasons.push(v); $('#dtNew').value = ''; renderReasons();
  };
  var COND_LABEL = { plc_down: ['PLC 斷線', '超過', '秒'], aoi_down: ['AOI 斷線', '超過', '秒'], alarm_lamp: ['異常燈亮', '', ''], stop_long: ['停機過久', '超過', '分鐘'],
    consec_ng: ['連續 NG', '依剔除與警報設定', ''], ng_rate: ['NG 率過高', '依剔除與警報設定', ''], seq_err: ['順序異常', '', ''], reject: ['整捆剔除', '', ''],
    disk_low: ['硬碟空間不足', '剩餘少於', 'GB'], aoi_delete: ['AOI 自動刪除舊資料', '', ''], batch_end: ['一批結束摘要', '附報告摘要', ''], shift: ['班別摘要', '時間', '（例 08:00,20:00）'] };
  function renderConds() {
    var ro = lvl('feat.notify') < 2, keys = Object.keys(COND_LABEL).filter(function (k) { return S.nConds[k]; });
    $('#nCondBody').innerHTML = keys.map(function (k) {
      var c = S.nConds[k], L = COND_LABEL[k], dis = ro ? ' disabled' : '';
      var cond = (c.val === null || c.val === undefined) ? (L[1] || '—') : esc(L[1]) + ' <input class="in" data-nc="' + k + '" data-nf="val" value="' + esc(c.val) + '" style="width:' + (k === 'shift' ? 120 : 70) + 'px"' + dis + '> ' + esc(L[2]);
      return '<tr><td class="l">' + esc(L[0]) + '</td><td><input type="checkbox" data-nc="' + k + '" data-nf="on"' + (c.on ? ' checked' : '') + dis + '></td><td>' + cond + '</td>' +
        '<td><input type="checkbox" data-nc="' + k + '" data-nf="line"' + (c.line ? ' checked' : '') + dis + '></td><td><input type="checkbox" data-nc="' + k + '" data-nf="tg"' + (c.tg ? ' checked' : '') + dis + '></td>' +
        '<td><input class="in" data-nc="' + k + '" data-nf="cool" value="' + esc(c.cool) + '" style="width:70px"' + dis + '></td></tr>';
    }).join('');
    $$('[data-nc]').forEach(function (el) {
      el.onchange = el.oninput = function () {
        var c = S.nConds[el.getAttribute('data-nc')], f = el.getAttribute('data-nf');
        if (el.type === 'checkbox') c[f] = el.checked;
        else if (f === 'val' && el.getAttribute('data-nc') === 'shift') c[f] = el.value.trim();
        else { var v = el.value.trim(); c[f] = /^-?\d+(\.\d+)?$/.test(v) ? parseFloat(v) : v; }
      };
    });
  }
  $$('[data-ntest]').forEach(function (b) {
    b.onclick = function () {
      toast('發送測試訊息…');
      post('/api/notify/test', { channel: b.getAttribute('data-ntest') }).then(function (r) { if (r && r.ok) toast('已送出：' + (r.msg || '')); });
    };
  });

  // ---- 訂單報告
  function loadReports() {
    return api('/api/reports').then(function (j) {
      $('#rpBody').innerHTML = (j.reports || []).length ? j.reports.map(function (r) {
        return '<tr><td class="l">' + esc(r.name) + '</td><td>' + esc(r.mtime) + '</td><td>' + fmtSize(r.size) + '</td><td><a class="btn plain small" target="_blank" href="/api/report?name=' + encodeURIComponent(r.name) + '">開啟</a></td></tr>';
      }).join('') : '<tr><td colspan="4" class="muted">還沒有報告</td></tr>';
    }).catch(function () {});
  }
  $('#btnMakeReport').onclick = function () {
    toast('產生報告中…');
    post('/api/report/make', {}).then(function (r) { if (r && r.ok) { toast('已產生 ' + r.name); loadReports(); } });
  };

  // ---- 恢復出廠
  function loadFac() {
    api('/api/factory').then(function (j) {
      $('#facInfo').textContent = j.saved ? ('上次儲存：' + j.time + (j.by ? '（' + j.by + '）' : '')) : '還沒有儲存過（恢復時用程式預設值）';
    }).catch(function () { $('#facInfo').textContent = '-'; });
    applyFieldPerms(); applyFeatures();
    sbLoad();
  }
  // ---- 匯出／匯入設定
  function sb(op, extra) {
    var body = extra || {}; body.op = op;
    return api('/api/settings_backup', { json: body }).then(function (r) { if (!r.ok) throw new Error(r.error || '失敗'); return r; });
  }
  function sbLoad() {
    if (lvl('fac.backup') < 1) return;
    sb('list').then(function (r) {
      var ro = lvl('fac.backup') < 2;
      $('#sbFolder').textContent = '存放位置：' + r.folder;
      $('#sbBody').innerHTML = r.files.map(function (f) {
        return '<tr><td class="l">' + esc(f.time) + (f.by ? '<br><span class="muted small">' + esc(f.by) + '</span>' : '') + '</td><td class="mono">v' + esc(f.app_version) +
          '</td><td class="l">' + esc(f.note) + '</td><td><span class="ops">' + (ro ? '' :
          '<button class="btn pri small" data-sbimp="' + esc(f.name) + '" type="button">匯入</button><button class="btn danger small" data-sbdel="' + esc(f.name) + '" type="button">刪除</button>') + '</span></td></tr>';
      }).join('') || '<tr><td colspan="4" class="muted">還沒有匯出過</td></tr>';
      $$('[data-sbimp]').forEach(function (b) { b.onclick = function () {
        var n = b.getAttribute('data-sbimp');
        typedConfirm('匯入設定', '會先自動匯出一份目前的設定，再把所有設定、帳號權限、客戶和版號換成「' + n + '」的內容，所有人會被登出。', '匯入', function (w) {
          sb('import', { name: n, confirm: w }).then(function () { toast('已匯入設定，請重新登入'); setMe({ logged_in: false }, true); showTab('mon'); })
            .catch(function (e) { toast(e.message, true); sbLoad(); });
        });
      }; });
      $$('[data-sbdel]').forEach(function (b) { b.onclick = function () {
        var n = b.getAttribute('data-sbdel');
        confirmBox('刪除設定備份', '確定要刪除「' + n + '」嗎？刪除後不能復原。', function () {
          sb('delete', { name: n }).then(function () { toast('已刪除'); sbLoad(); }).catch(function (e) { toast(e.message, true); });
        });
      }; });
    }).catch(function (e) { $('#sbBody').innerHTML = '<tr><td colspan="4" class="muted">' + esc(e.message) + '</td></tr>'; });
  }
  $('#btnSbExport').onclick = function () {
    sb('export', { note: $('#sbNote').value.trim() }).then(function (r) { toast('已匯出：' + r.name); $('#sbNote').value = ''; sbLoad(); })
      .catch(function (e) { toast(e.message, true); });
  };
  function typedConfirm(title, text, word, onOk) {
    modal(title, '<p class="note" style="font-size:14px;color:#1d2733">' + esc(text) + '</p><div class="fields"><label>請輸入「' + word + '」兩個字<input class="in" id="tcIn" style="width:120px"></label></div><p class="err" id="tcErr"></p>',
      [{ text: '取消' }, { text: '執行', cls: 'danger', onClick: function () {
        if ($('#tcIn').value.trim() !== word) { $('#tcErr').textContent = '要輸入「' + word + '」才會執行'; return false; }
        onOk(word); return true;
      } }]);
  }
  function facOp(op, word, done) {
    post('/api/factory', { op: op, confirm: word }).then(function (r) {
      if (!r || !r.ok) return;
      if (done) done(r);
    });
  }
  $('#facClearRec').onclick = function () {
    typedConfirm('清除全部即時數據紀錄', '記錄資料夾裡的檔案、速度曲線、事件紀錄會全部刪除，不能復原。', '清除', function (w) {
      facOp('clear_rec', w, function (r) { toast('已清除（' + r.result + ' 個檔案）'); S.points = []; });
    });
  };
  $('#facClearAoi').onclick = function () {
    typedConfirm('清除全部 AOI 紀錄', 'AOI 照片資料夾、NG 分析、數量統計（本批與總計）會全部刪除，不能復原。', '清除', function (w) {
      facOp('clear_aoi', w, function (r) { toast('已清除（' + r.result + ' 個資料夾）'); });
    });
  };
  $('#facSave').onclick = function () {
    confirmBox('儲存目前設定為出廠值', '把目前的設定和帳號權限存成出廠值。之後按「恢復出廠值」會回到這個狀態。', function () {
      facOp('save', '', function () { toast('已儲存為出廠值'); loadFac(); });
    });
  };
  $('#facRestore').onclick = function () {
    typedConfirm('恢復出廠值', '設定和帳號權限會換成出廠值，IP 和密碼也會恢復，所有人會被登出。客戶和版號清單不受影響。', '恢復', function (w) {
      facOp('restore', w, function () { toast('已恢復出廠值，請重新登入'); setMe({ logged_in: false }, true); showTab('mon'); });
    });
  };

  // ---- 剔除與警報、SPC、照片牆、停機原因
  $('#btnAlarmReset').onclick = function () { post('/api/alarm_reset').then(function (r) { if (r && r.ok) toast('已復歸警報'); }); };
  function renderReject(x) {
    if (!x) return;
    var b = x.bundle || {}, rd = x.road || {};
    $('#rjBundle').textContent = b.no || '-';
    $('#rjSheet').textContent = (x.in != null ? x.in : (b.count || 0)) + ' / ' + (x.size || '-');
    var last = (b.ng_at || []).slice(-1)[0];
    $('#rjWarn').hidden = !last;
    if (last) $('#rjWarn').textContent = '第 ' + b.no + ' 捆的第 ' + (b.ng_at || []).map(function (z) { return z.at; }).join('、') + ' 張可能有問題（紙張序號 ' + (b.ng_at || []).map(function (z) { return z.seq; }).join('、') + (last.pos ? '，' + last.pos + ' NG' : '') + '）';
    $('#rjNote').textContent = '每捆張數、目前張數、總捆數都從糊箱機讀；設定和歸零都在糊箱機做，這裡不改。' +
      (rd.sheets ? 'AOI 到計數光電 ' + rd.distance + ' mm ÷ 紙頭間距 ' + Number(rd.pitch).toFixed(1) + ' mm，路上約 ' + Math.round(rd.sheets) + ' 張，已自動扣掉。' : '路上幾張紙還算不出來（版號沒設紙幅、AOI 也還沒量到紙距）。');
    var bs = JSON.stringify(x.bad || []);
    if (bs !== S.rjBadSig) {
      S.rjBadSig = bs;
      $('#rjBad').innerHTML = (x.bad || []).map(function (z) { return '<tr><td class="mono">' + esc(z.time) + '</td><td class="mono">' + esc(String(z.seq)) + '</td><td style="color:#b4372f;font-weight:700">' + esc(z.result) + '</td><td>' + esc(z.pos || '') + '</td></tr>'; }).join('') || '<tr><td colspan="4" class="muted">沒有有問題的紙</td></tr>';
    }
    $('#rjConsec').textContent = x.consec + ' / ' + x.consec_limit + ' 張';
    $('#rjRateLab').textContent = 'NG 率（最近 ' + x.rate_n + ' 張）';
    $('#rjRate').textContent = (x.window < x.rate_n ? '統計中（' + x.window + ' 張）' : x.rate.toFixed(1) + '%') + ' / ' + x.rate_limit.toFixed(1) + '%';
    var al = $('#rjAlarm'); al.textContent = '警報：' + (x.alarm || '無'); al.classList.toggle('on', !!x.alarm);
    $('#rjBundles').textContent = x.total != null ? x.total : x.stats.bundles; $('#rjRejected').textContent = x.stats.rejected; $('#rjAlarms').textContent = x.stats.alarms; $('#rjEjected').textContent = x.stats.ejected || 0;
    $('#rjSince').textContent = x.since ? '本批從 ' + String(x.since).slice(11) + ' 開始' : '';
    var sig = JSON.stringify([x.recent, x.marks]);
    if (sig !== S.rjSig) {
      S.rjSig = sig;
      var rows = (x.recent || []).map(function (r) {
        var bad = r.result !== '通過', ej = r.end === '強制排出';
        return '<tr' + (ej ? ' class="rec"' : '') + '><td class="mono">' + r.no + '</td><td class="mono">' + r.count + (r.size ? ' / ' + r.size : '') + '</td><td class="mono">' + r.ng + '</td><td class="mono">' + ((r.ng_at || []).map(function (z) { return z.at; }).join('、') || '—') + '</td><td>' + esc(r.end || '') + '</td><td' + (bad ? ' style="color:#b4372f;font-weight:700"' : '') + '>' + esc(r.result) + '</td><td class="mono">' + esc(String(r.time || '').slice(-8)) + '</td></tr>';
      });
      (x.marks || []).forEach(function (m) { rows.push('<tr><td colspan="7" class="muted">— ' + esc(m.text || m) + ' 糊箱機總捆數歸零：上一批已存檔，另開本批 —</td></tr>'); });
      $('#rjBody').innerHTML = rows.join('') || '<tr><td colspan="7" class="muted">還沒有完成的捆</td></tr>';
    }
  }
  function loadSpc() {
    api('/api/spc').then(function (j) {
      S.spcRows = j.rows || [];
      $('#spcInfo').textContent = j.batch ? ('資料夾 ' + j.batch) : '還沒有資料';
      var ro = lvl('feat.spc') < 2, f = function (v) { return v === null || v === undefined ? '-' : (typeof v === 'number' ? v.toFixed(3) : esc(v)); };
      $('#spcBody').innerHTML = S.spcRows.length ? S.spcRows.map(function (r, i) {
        var cpk = r.cpk, warn = (cpk !== null && cpk !== undefined && cpk < 1.33) ? ' style="color:#b4372f;font-weight:700"' : '';
        return '<tr><td class="l"><input class="in" data-spc="' + i + '" data-sk="name" value="' + esc(r.name) + '" style="width:120px"' + (ro ? ' disabled' : '') + '></td>' +
          '<td><input class="in" data-spc="' + i + '" data-sk="lo" value="' + esc(r.lo) + '" style="width:70px"' + (ro ? ' disabled' : '') + '></td>' +
          '<td><input class="in" data-spc="' + i + '" data-sk="hi" value="' + esc(r.hi) + '" style="width:70px"' + (ro ? ' disabled' : '') + '></td>' +
          '<td>' + r.n + '</td><td>' + f(r.mean) + '</td><td>' + f(r.std) + '</td><td>' + f(r.min) + '</td><td>' + f(r.max) + '</td><td>' + f(r.cp) + '</td><td' + warn + '>' + f(r.cpk) + '</td><td>' + spark(r.trend, r.lo, r.hi) + '</td></tr>';
      }).join('') : '<tr><td colspan="11" class="muted">還沒有工具數值（要開 IV4 自動傳送）</td></tr>';
      $('#btnSpcSave').hidden = ro || !S.spcRows.length;
    }).catch(function (e) { toast(e.message, true); });
  }
  function spark(v, lo, hi) {
    if (!v || v.length < 2) return '-';
    var W = 140, H = 28, a = Math.min.apply(null, v), b = Math.max.apply(null, v);
    lo = parseFloat(lo); hi = parseFloat(hi);
    if (!isNaN(lo)) a = Math.min(a, lo); if (!isNaN(hi)) b = Math.max(b, hi);
    if (b === a) b = a + 1;
    var y = function (x) { return (H - 2 - (x - a) / (b - a) * (H - 4)).toFixed(1); };
    var pts = v.map(function (x, i) { return (i / (v.length - 1) * W).toFixed(1) + ',' + y(x); }).join(' ');
    var lim = (isNaN(lo) ? '' : '<line x1="0" x2="' + W + '" y1="' + y(lo) + '" y2="' + y(lo) + '" stroke="#c23b32" stroke-dasharray="3 2"/>') +
      (isNaN(hi) ? '' : '<line x1="0" x2="' + W + '" y1="' + y(hi) + '" y2="' + y(hi) + '" stroke="#c23b32" stroke-dasharray="3 2"/>');
    return '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '">' + lim + '<polyline fill="none" stroke="#1a54a8" stroke-width="1.5" points="' + pts + '"/></svg>';
  }
  $('#btnSpcReload').onclick = loadSpc;
  $('#btnSpcSave').onclick = function () {
    var lim = S.spcRows.map(function (r, i) {
      var g = function (k) { var el = $('[data-spc="' + i + '"][data-sk="' + k + '"]'); return el ? el.value.trim() : ''; };
      var num = function (s) { return s === '' ? '' : (isNaN(parseFloat(s)) ? '' : parseFloat(s)); };
      return { name: g('name'), lo: num(g('lo')), hi: num(g('hi')) };
    });
    api('/api/config').then(function (j) {
      var c = j.config; c.spc = c.spc || {}; c.spc.limits = lim;
      return api('/api/config', { json: { config: c } });
    }).then(function (r) {
      if (r.ok) { toast('上下限已儲存'); loadSpc(); } else toast((r.errors || [r.error]).join('；'), true);
    }).catch(function (e) { toast(e.message, true); });
  };
  function downtimePopup(d) {
    if (!d || !d.need_reason || !d.current || !canOps()) return;
    var id = d.current.id;
    if (S.dtAsked === id || !$('#modal').hidden) return;
    S.dtAsked = id;
    var rs = d.reasons || [];
    var st = String(d.current.start || ''), hm = st.length >= 19 ? st.slice(11, 19) : st, sec = d.current.secs || 0;
    modal('停機中，請選擇原因', '<p class="note" style="font-size:14px;color:#1d2733">' + esc(hm) + ' 起車速為 0，已停機 ' + Math.floor(sec / 60) + ':' + ('0' + (sec % 60)).slice(-2) + ' 。</p><div class="dtpick">' +
      rs.map(function (r) { return '<button type="button" class="btn plain mid" data-dtr="' + esc(r) + '">' + esc(r) + '</button>'; }).join('') +
      '<button type="button" class="btn plain mid" data-dtr="其他">其他</button></div>' +
      '<p class="note">清單由主管或管理員在公共頁維護；不選也能關閉，報表會記成「未填原因」。之後也可以在「設定 → 公共 → 停機紀錄」補填。</p>', [{ text: '稍後再填' }]);
    $$('[data-dtr]').forEach(function (b) {
      b.onclick = function () { post('/api/downtime/reason', { id: id, reason: b.getAttribute('data-dtr') }).then(function (r) { if (r && r.ok) { closeModal(); toast('已記錄停機原因'); } }); };
    });
  }
  function renderDowntimeList(d) {
    if (!d || S.tab !== 'set' || S.sub.set !== 'pub') return;
    var sig = JSON.stringify(d.recent);
    if (sig === S.dtSig) return;
    S.dtSig = sig;
    $('#dtBody').innerHTML = d.recent.length ? d.recent.map(function (r) {
      var o = [r.customer, r.factory, r.version].filter(function (x) { return x; }).join('／');
      var reason = r.reason ? esc(r.reason) : '<button class="btn plain small" data-dtfill="' + r.id + '" type="button">補填</button>';
      return '<tr><td>' + esc(r.start) + '</td><td>' + (r.end ? esc(r.end) : '停機中') + '</td><td>' + fmtSecs(r.secs) + '</td><td class="l">' + reason + '</td><td class="l">' + esc(o) + '</td></tr>';
    }).join('') : '<tr><td colspan="5" class="muted">還沒有停機紀錄</td></tr>';
    $$('[data-dtfill]').forEach(function (b) {
      b.onclick = function () { S.dtAsked = null; downtimePopup({ need_reason: true, current: d.recent.filter(function (x) { return x.id === +b.getAttribute('data-dtfill'); })[0], reasons: d.reasons }); };
    });
  }
  function fmtSecs(s) { s = Math.round(s || 0); if (s < 60) return s + ' 秒'; var m = Math.floor(s / 60); return m < 60 ? m + ' 分 ' + (s % 60) + ' 秒' : Math.floor(m / 60) + ' 小時 ' + (m % 60) + ' 分'; }
  function extUpdate(s, con) {
    var x = s.extras || {};
    var alarm = !!((x.reject && x.reject.alarm) || (s.aoi && s.aoi.alarm_seq));
    if (alarm) lamp('#lampAAlarm', true);
    var rm = s && s.extras ? s.extras.run_mode : ((S.last || {}).extras || {}).run_mode;
    document.body.classList.toggle('m-solo', rm === 'solo'); document.body.classList.toggle('m-link', rm === 'link');
    $('#subReject').textContent = rm === 'solo' ? 'NG 警報' : '剔除與警報';
    $('#subReject').hidden = !feat('reject'); $('#subSpc').hidden = !feat('spc');
    if ((S.sub.aoi === 'reject' && !feat('reject')) || (S.sub.aoi === 'spc' && !feat('spc'))) { S.sub.aoi = 'home'; if (S.tab === 'aoi') showSub('aoi', 'home'); }
    var pg = page();
    if (pg === 'aoi-reject') renderReject(x.reject);
    if (pg === 'set-conn' && $('#runMode').value) modeDraw();
    if (pg === 'aoi-wall') loadWall(false);
    updateHeader43(s);
    S.oeePlanned = x.oee_planned || [];
    $('#cDReset').textContent = '換日 ' + (x.day_reset || '00:00') + ' 歸零';
    $('#subWall').hidden = !feat('wall'); $('#subShift').hidden = !feat('oee') && !lvl('prod.oee');
    if (S.sub.aoi === 'wall' && !feat('wall')) { S.sub.aoi = 'home'; if (S.tab === 'aoi') showSub('aoi', 'home'); }
    if (pg === 'mon-shift') renderShift(s);
    if (pg === 'set-conn') { var iv = (s.aoi || {}).iv4 || {}; $('#iv4AutoState').textContent = iv.connected ? (iv.auto_on ? '自動傳送已開啟，收到 ' + fmtInt(iv.results || 0) + ' 筆' : 'IV4 已連線，自動傳送沒開') : 'IV4 離線'; if (!S.plcRT || Date.now() - S.plcRT > 2000) { S.plcRT = Date.now(); renderPlcs(); } }
    if (S.tab === 'alarm' && (!S.maT || Date.now() - S.maT > 1000)) { S.maT = Date.now(); loadMalarm(); }
    if (x.notify && pg === 'set-notify') { $('#nLineCnt').textContent = '本月已發送 ' + x.notify.line_month + ' 則'; $('#nTgCnt').textContent = '本月已發送 ' + x.notify.tg_month + ' 則'; renderNotifyLog(x.notify.log); }
    if (feat('downtime')) { downtimePopup(x.downtime); renderDowntimeList(x.downtime); }
  }
  function renderNotifyLog(log) {
    var sig = JSON.stringify(log || []);
    if (sig === S.nLogSig) return;
    S.nLogSig = sig;
    $('#nLogBody').innerHTML = (log || []).length ? log.map(function (l) {
      return '<tr><td>' + esc(l.time) + '</td><td class="l">' + esc((l.channel === 'tg' ? 'Telegram：' : 'LINE：') + String(l.msg || '').split('\n').join(' ')) + '</td><td>' + (l.ok ? '已送出' : '<b style="color:#b4372f">失敗</b>') + '</td></tr>';
    }).join('') : '<tr><td colspan="3" class="muted">還沒有通知</td></tr>';
  }

  // ================================================================ v4.3：班別、機台異常、照片牆、機台連線小視窗
  function pct(x) { return x == null || isNaN(x) ? '—' : Number(x).toFixed(1) + '%'; }
  function hm(t) { return t ? String(t).slice(11, 16) : ''; }
  function spanMin(a, b) { if (!a) return 0; var t0 = new Date(String(a).replace(' ', 'T')), t1 = b ? new Date(String(b).replace(' ', 'T')) : new Date(); return Math.max(0, (t1 - t0) / 60000); }
  function oeeOf(c, spanS, std) {
    var plan = c.plan_stop_s || 0, stop = c.stop_s || 0, base = Math.max(1, spanS - plan), run = Math.max(0, spanS - stop);
    var a = Math.min(1, run / base), p = run > 0 && std ? Math.min(1, (c.sheets || 0) / (run / 60 * std)) : 0, q = c.sheets ? (c.ok || 0) / c.sheets : 0;
    return { avail: a * 100, perf: p * 100, quality: q * 100, oee: a * p * q * 100, run_min: run / 60 };
  }
  // ---- 頂部：班別鈕、機台異常鈕、機台連線小視窗
  function updateHeader43(s) {
    var x = s.extras || {}, sh = x.shift || {}, ma = x.malarm || {};
    $('#shiftTxt').textContent = (sh.cur || '未選') + ' ▾';
    var due = !!sh.due;
    $('#btnShift').classList.toggle('due', due); $('#shiftDue').hidden = !due;
    $('#btnShift').title = due ? '已到 ' + sh.expected + ' 的時間，目前還是 ' + (sh.cur || '（沒選班）') + '。按一下換班。' : '點一下換班';
    var n = ma.count || 0;
    $('#malarmTxt').textContent = n ? n + ' 筆' : '無';
    $('#btnMalarm').classList.toggle('on', n > 0);
    $('#btnMalarm').title = n ? ma.active.map(function (r) { return r.plc_name + ' ' + (r.code || r.dev) + ' ' + r.text; }).join('\n') : '沒有機台異常；點一下到「機台異常」頁';
    $('#cDReset').textContent = '換日 ' + ((S.cfg && S.cfg.shift && S.cfg.shift.day_reset) || '00:00') + ' 歸零';
  }
  $('#btnMalarm').onclick = function () { showTab('alarm'); };
  $('#btnPlcPop').onclick = function () { var p = $('#plcPop'); p.hidden = !p.hidden; if (!p.hidden && S.last) drawPlcPop(S.last); };
  $('#plcPopX').onclick = function () { $('#plcPop').hidden = true; };
  $('#plcRetry').onclick = function () { post('/api/plc/retry').then(function (r) { if (r && r.ok) toast('已立即重試連線'); }); };
  $('#btnShift').onclick = shiftDialog;
  $('#shSwitch').onclick = shiftDialog;
  function shiftDialog() {
    var sh = (S.last && S.last.extras && S.last.extras.shift) || {}, list = sh.list || [];
    if (!list.length) { toast('還沒有設定班別（設定 › 公共 › 班別設定）', true); return; }
    var want = sh.expected && sh.expected !== sh.cur ? sh.expected : (list.filter(function (x) { return x.name !== sh.cur; })[0] || list[0]).name;
    var span = spanMin(sh.since), c = sh.c || {}, o = sh.oee || {};
    var who = S.me.logged_in ? S.me.name : '未登入';
    modal('換班', '<p class="note" style="font-size:14px;color:#1d2733">目前：<b>' + esc(sh.cur || '（沒選班）') + '</b>' + (sh.since ? '（' + hm(sh.since) + ' 開始，已 ' + Math.floor(span / 60) + ' 小時 ' + Math.round(span % 60) + ' 分）' : '') + '</p>' +
      '<div class="form1"><label>換成<select class="in" id="shTo">' + list.map(function (x) { return '<option value="' + esc(x.name) + '"' + (x.name === want ? ' selected' : '') + '>' + esc(x.name + '（' + x.start + '–' + x.end + '）') + '</option>'; }).join('') + '</select></label></div>' +
      (sh.cur ? '<p class="note">' + esc(sh.cur) + '小結：生產 ' + fmtInt(c.sheets) + ' 張　NG 率 ' + (c.sheets ? (c.ng / c.sheets * 100).toFixed(2) + '%' : '-') + (feat('oee') ? '　OEE ' + pct(o.oee) : '') + '</p>' : '') +
      '<p class="note">接班人：' + esc(who) + '。預設選「照時間該接的班」。換班時軟體會把上一班的數字存檔，本班數量從 0 開始。</p>',
      [{ text: '取消' }, { text: '確認換班', cls: 'pri', onClick: function () { doShift($('#shTo').value, false); } }]);
  }
  function doShift(name, force) {
    post('/api/shift', { name: name, force: force }).then(function (r) {
      if (!r) return;
      if (r.mismatch) {
        var sh = (S.last.extras || {}).shift || {}, L = {}; (sh.list || []).forEach(function (x) { L[x.name] = x.start + '–' + x.end; });
        var now = new Date(), p2 = function (n) { return ('0' + n).slice(-2); };
        modal('班別跟時間不符', '<p class="note" style="font-size:14px;color:#1d2733">你選的是 <b>' + esc(name) + '</b>（' + esc(L[name] || '') + '），<br>現在 ' + p2(now.getHours()) + ':' + p2(now.getMinutes()) + '，照班別表應該是 <b>' + esc(r.mismatch) + '</b>（' + esc(L[r.mismatch] || '') + '）。</p>' +
          '<p class="note">選「仍用' + esc(name) + '」也可以照常操作，數量會算在' + esc(name) + '，事件紀錄會寫一筆「班別不符」。</p>',
          [{ text: '仍用' + name, onClick: function () { setTimeout(function () { doShift(name, true); }, 0); } }, { text: '改選' + r.mismatch, cls: 'pri', onClick: function () { setTimeout(function () { doShift(r.mismatch, false); }, 0); } }]);
        return;
      }
      if (r.ok) toast('已換班：' + name);
    });
  }
  // ---- 即時監控｜班別統計／OEE
  function renderShift(s) {
    var sh = (s.extras || {}).shift; if (!sh) return;
    var std = (S.shStd = (s.extras.oee_std || 360)), today = (sh.day || '').slice(0, 10), dt = feat('downtime'), oe = feat('oee');
    var hist = sh.hist || [];
    var sig = JSON.stringify([sh.c, sh.cur, hist.length, sh.day_c, Math.floor(Date.now() / 10000)]);
    if (sig === S.shSig) return; S.shSig = sig;
    $('#shDay').textContent = today + '　標準車速 ' + std + ' 張/分';
    var L = {}; (sh.list || []).forEach(function (x) { L[x.name] = x.start + '–' + x.end; });
    var rows = hist.filter(function (h) { return String(h.since || '').slice(0, 10) === today || String(h.until || '').slice(0, 10) === today; }).slice().reverse();
    var line = function (name, plan, act, st, c, o) {
      return '<tr><td><b>' + esc(name) + '</b></td><td>' + esc(plan) + '</td><td class="mono">' + esc(act) + '</td><td>' + st + '</td><td class="mono">' + fmtInt(c.sheets) + '</td><td class="mono ok">' + fmtInt(c.ok) + '</td><td class="mono ng">' + fmtInt(c.ng) + '</td><td class="mono">' + fmtInt(c.unchecked || 0) + '</td><td class="mono">' + fmtInt(c.miss || 0) + '</td>' +
        '<td class="mono">' + (c.sheets ? (c.ng / c.sheets * 100).toFixed(2) + '%' : '-') + '</td><td class="mono">' + (dt ? Math.round((c.stop_s || 0) / 60) : '—') + '</td>' +
        '<td class="mono">' + (dt && oe ? pct(o.avail) : '—') + '</td><td class="mono">' + (oe ? pct(o.perf) : '—') + '</td><td class="mono">' + (oe ? pct(o.quality) : '—') + '</td><td class="mono"><b>' + (dt && oe ? pct(o.oee) : '—') + '</b></td></tr>';
    };
    var html = rows.map(function (h) { return line(h.name, L[h.name] || '', hm(h.since) + '–' + hm(h.until), '已結束', h, h); }).join('');
    var curSpan = spanMin(sh.since) * 60;
    if (sh.cur) html += line(sh.cur, L[sh.cur] || '', hm(sh.since) + '–', '<b class="st-ok">進行中</b>', sh.c, sh.oee || oeeOf(sh.c, curSpan, std));
    var tot = { sheets: 0, ok: 0, ng: 0, unchecked: 0, miss: 0, stop_s: 0, plan_stop_s: 0 }, totSpan = 0;
    rows.concat(sh.cur ? [Object.assign({ since: sh.since }, sh.c)] : []).forEach(function (h) { Object.keys(tot).forEach(function (k) { tot[k] += h[k] || 0; }); totSpan += spanMin(h.since, h.until) * 60; });
    html += line('今日合計', '—', '—', '—', tot, oeeOf(tot, totSpan, std)).replace('<tr>', '<tr class="sum">');
    $('#shToday').innerHTML = html || '<tr><td colspan="15" class="muted">今天還沒有班別資料，按「換班…」開始第一班</td></tr>';
    // 本班 OEE
    var o = sh.oee || {}, c = sh.c || {}, span = spanMin(sh.since), plan = (c.plan_stop_s || 0) / 60, stop = (c.stop_s || 0) / 60;
    $('#shNowInfo').textContent = sh.cur ? sh.cur + '　' + hm(sh.since) + ' 換班，已 ' + Math.floor(span / 60) + ' 小時 ' + Math.round(span % 60) + ' 分' : '還沒選班別';
    $('#shOee').textContent = dt && oe ? pct(o.oee) : '—';
    $('#shA').textContent = dt ? pct(o.avail) : '—'; $('#shAx').textContent = '運轉 ' + Math.round(o.run_min || 0) + ' 分 ÷（' + Math.round(span) + ' 分 − 計畫停機 ' + Math.round(plan) + ' 分）';
    var avg = (o.run_min > 0) ? (c.sheets || 0) / o.run_min : 0;
    $('#shP').textContent = pct(o.perf); $('#shPx').textContent = '平均 ' + Math.round(avg) + ' 張/分 ÷ 標準 ' + std + ' 張/分';
    $('#shQ').textContent = pct(o.quality); $('#shQx').textContent = 'OK ' + fmtInt(c.ok) + ' ÷ 總數 ' + fmtInt(c.sheets);
    var loss = Math.max(0, stop - plan), run = Math.max(0, span - stop), tw = Math.max(1, span);
    $('#shBar').innerHTML = '<i class="run" style="width:' + (run / tw * 100) + '%">運轉 ' + Math.round(run) + ' 分</i><i class="loss" style="width:' + (loss / tw * 100) + '%"></i><i class="plan" style="width:' + (plan / tw * 100) + '%"></i>' +
      '<div class="tlegend"><span class="run">■ 運轉</span><span class="loss">■ 停機（算損失）' + Math.round(loss) + ' 分</span><span class="plan">■ 計畫停機 ' + Math.round(plan) + ' 分</span></div>';
    var planned = (S.oeePlanned || []);
    var stops = ((s.extras.downtime || {}).recent || []).filter(function (r) { return sh.since && r.start >= sh.since; });
    $('#shStops').innerHTML = stops.length ? stops.map(function (r) {
      var pl = planned.indexOf(r.reason) >= 0;
      return '<tr><td class="mono">' + hm(r.start) + '–' + (r.end ? hm(r.end) : '停機中') + '</td><td class="mono">' + Math.round((r.secs || 0) / 60) + '</td><td class="l">' + esc(r.reason || '未填原因') + '</td><td>' + (pl ? '不算（計畫停機）' : '算') + '</td></tr>';
    }).join('') : '<tr><td colspan="4" class="muted">本班還沒有停機</td></tr>';
    $('#shNote').hidden = dt;
    draw7(sh, std);
  }
  S.shWhat = 'oee';
  $$('#shWhat button').forEach(function (b) { b.onclick = function () { S.shWhat = b.getAttribute('data-v'); $$('#shWhat button').forEach(function (x) { x.classList.toggle('on', x === b); }); S.shSig = ''; if (S.last) renderShift(S.last); }; });
  function draw7(sh, std) {
    var names = (sh.list || []).map(function (x) { return x.name; }), days = {}, order = [];
    var all = (sh.hist || []).slice(); if (sh.cur) all.unshift(Object.assign({ name: sh.cur, since: sh.since, cur: true }, sh.c));
    all.forEach(function (h) {
      var d = String(h.since || '').slice(0, 10); if (!d) return;
      if (!days[d]) { days[d] = {}; order.push(d); }
      var x = days[d][h.name] || (days[d][h.name] = { sheets: 0, ok: 0, ng: 0, stop_s: 0, plan_stop_s: 0, span: 0, cur: false });
      ['sheets', 'ok', 'ng', 'stop_s', 'plan_stop_s'].forEach(function (k) { x[k] += h[k] || 0; });
      x.span += spanMin(h.since, h.until) * 60; x.cur = x.cur || !!h.cur;
    });
    order.sort().reverse(); order = order.slice(0, 7);
    var val = function (x) {
      if (!x) return '<span class="muted">—</span>';
      if (S.shWhat === 'sheets') return fmtInt(x.sheets);
      if (S.shWhat === 'rate') return x.sheets ? (x.ng / x.sheets * 100).toFixed(2) + '%' : '-';
      return feat('downtime') && feat('oee') ? pct(oeeOf(x, x.span, std).oee) : '—';
    };
    $('#sh7Head').innerHTML = '<tr><th>日期</th>' + names.map(function (n) { return '<th>' + esc(n) + '</th>'; }).join('') + '<th>全天</th></tr>';
    var today = (sh.day || '').slice(0, 10);
    $('#sh7').innerHTML = order.map(function (d) {
      var tot = { sheets: 0, ok: 0, ng: 0, stop_s: 0, plan_stop_s: 0, span: 0 };
      names.forEach(function (n) { var x = days[d][n]; if (x) Object.keys(tot).forEach(function (k) { tot[k] += x[k] || 0; }); });
      return '<tr><td class="mono">' + d.slice(5) + (d === today ? '（今天）' : '') + '</td>' + names.map(function (n) { var x = days[d][n]; return '<td class="mono">' + val(x) + (x && x.cur ? '（進行中）' : '') + '</td>'; }).join('') + '<td class="mono"><b>' + val(tot) + '</b></td></tr>';
    }).join('') || '<tr><td colspan="' + (names.length + 2) + '" class="muted">還沒有資料（每班換班後才會有一列）</td></tr>';
  }
  // ---- 機台異常頁
  function loadMalarm() {
    if (S.tab !== 'alarm') return;
    api('/api/malarm').then(function (j) {
      if (!j || j.need_login) return;
      S.ma = j; drawMalarm();
    }).catch(function () {});
  }
  function drawMalarm() {
    var j = S.ma; if (!j) return;
    $('#maPoll').textContent = '異常資料每 ' + (j.poll_ms || 1000) + ' ms 讀一次';
    $('#maCount').textContent = j.active.length + ' 筆'; $('#maCount').className = j.active.length ? 'st-bad' : 'st-off';
    var dur = function (s) { s = s || 0; return Math.floor(s / 60) + ' 分 ' + (s % 60) + ' 秒'; };
    $('#maNow').innerHTML = j.active.length ? j.active.map(function (r) {
      return '<tr class="' + (r.level === '停機' ? 'stop' : 'warnrow') + '"><td><b class="lvl ' + (r.level === '停機' ? 'stop' : 'warn') + '">' + esc(r.level || '') + '</b></td><td>' + esc(r.plc_name) + '</td><td class="mono">' + esc(r.dev) + '</td><td class="mono">' + esc(r.code || '—') + '</td><td class="l">' + esc(r.text) + '</td><td class="l">' + esc(r.action || '') + '</td><td class="mono">' + esc(String(r.start).slice(11)) + '</td><td class="mono">' + dur(r.dur) + '</td><td>' + esc(r.reason || '—') + '</td></tr>';
    }).join('') : '<tr><td colspan="9" class="muted">目前沒有機台異常</td></tr>';
    $('#maRst').innerHTML = (j.resets || []).length ? j.resets.map(function (r) {
      return '<tr><td class="l">' + esc(r.name) + '</td><td class="mono">' + esc((r.plc ? r.plc + '・' : '') + r.dev) + '</td><td class="mono">' + (r.on ? r.ms + ' ms' : '—') + '</td><td>' + (r.on ? esc(r.last || '—') : '<span class="muted">不使用</span>') + '</td></tr>';
    }).join('') : '<tr><td colspan="4" class="muted">沒有設定復歸點</td></tr>';
    var ps = $('#maPlc'), rs = $('#maReason'), pv = ps.value, rv = rs.value;
    ps.innerHTML = '<option value="">全部機台</option>' + (j.plcs || []).map(function (n) { return '<option>' + esc(n) + '</option>'; }).join(''); ps.value = pv;
    rs.innerHTML = '<option value="">全部原因</option>' + (j.reasons || []).map(function (n) { return '<option>' + esc(n) + '</option>'; }).join(''); rs.value = rv;
    var hs = (j.history || []).filter(function (r) { return (!ps.value || r.plc_name === ps.value) && (!rs.value || r.reason === rs.value); });
    $('#maHistInfo').textContent = '今天 ' + (j.history || []).length + ' 筆，新的在最上面';
    var ms = function (s) { s = s || 0; return Math.floor(s / 60) + ':' + ('0' + (s % 60)).slice(-2); };
    $('#maHist').innerHTML = hs.length ? hs.map(function (r) {
      return '<tr><td class="mono">' + esc(String(r.start).slice(11)) + '</td><td class="mono">' + (r.end ? esc(String(r.end).slice(11)) : '—') + '</td><td class="mono">' + ms(r.dur) + '</td><td>' + esc(r.plc_name) + '</td><td class="mono">' + esc(r.code || r.dev) + '</td><td class="l">' + esc(r.text) + '</td><td>' + esc(r.reason || '—') + '</td><td>' + esc(r.shift || '') + '</td><td class="l">' + esc([r.customer, r.factory, r.version].filter(Boolean).join('・')) + '</td></tr>';
    }).join('') : '<tr><td colspan="9" class="muted">今天沒有機台異常</td></tr>';
    var by = {}, total = 0;
    (j.stops || []).forEach(function (r) { var k = r.reason || '未填原因'; by[k] = (by[k] || 0) + (r.secs || 0); total += r.secs || 0; });
    var ks = Object.keys(by).sort(function (a, b) { return by[b] - by[a]; }), mx = ks.length ? by[ks[0]] : 1;
    $('#maShift').textContent = j.shift && j.shift.cur ? j.shift.cur + ' ' + hm(j.shift.since) + ' 起' : '沒選班別';
    $('#maStopBars').innerHTML = ks.length ? ks.map(function (k) {
      return '<div class="hbar' + ((j.planned || []).indexOf(k) >= 0 ? ' plan' : '') + '"><span>' + esc(k) + '</span><i style="width:' + (by[k] / mx * 100) + '%"></i><b>' + Math.round(by[k] / 60) + ' 分</b></div>';
    }).join('') : '<p class="muted small">本班還沒有停機</p>';
    $('#maStopTotal').textContent = Math.round(total / 60) + ' 分';
  }
  $('#maPlc').onchange = drawMalarm; $('#maReason').onchange = drawMalarm;
  $('#btnMaReset').onclick = function () {
    post('/api/machine_reset').then(function (r) {
      if (!r) return;
      if (r.results) { var bad = r.results.filter(function (x) { return !x.ok; }); toast(bad.length ? '異常復歸：' + bad.map(function (x) { return x.name + '失敗（' + x.error + '）'; }).join('、') : '已送出異常復歸', !!bad.length); }
      loadMalarm();
    });
  };
  // ---- AOI｜瑕疵照片牆
  S.wall = { pos: '', scope: 'batch', page: 1 };
  function loadWall(force) {
    if (!feat('wall')) return;
    var s = S.last, sn = s && s.aoi ? s.aoi.snap : {}, key = ((sn.batch && sn.batch.name) || '') + '|' + ((sn.batch_counts || {}).ng || 0) + '|' + S.wall.pos + S.wall.scope + S.wall.page;
    if (!force && (key === S.wallKey || !$('#wallAuto').checked)) return;
    S.wallKey = key;
    var lim = Math.max(8, Math.floor(($('#wallBox').clientWidth || 1200) / 232) * Math.max(1, Math.floor(($('#wallBox').clientHeight || 600) / 224)));
    api('/api/aoi/wall?scope=' + S.wall.scope + '&pos=' + encodeURIComponent(S.wall.pos) + '&page=' + S.wall.page + '&limit=' + lim).then(function (j) {
      if (key !== S.wallKey) return;   // 翻頁前送出的舊回應，不能把頁數拉回去
      S.wall.page = j.page;
      $('#wallInfo').textContent = (j.folder || '') + '　共 ' + j.total + ' 張，最新的在最前面';
      $('#wallPg').textContent = j.page + ' / ' + j.pages; $('#wallPrev').disabled = j.page <= 1; $('#wallNext').disabled = j.page >= j.pages;
      $('#wallBox').innerHTML = j.photos.length ? j.photos.map(function (p) {
        return '<button type="button" class="wthumb" data-wf="' + esc(p.folder) + '" data-ws="' + esc(p.seq) + '" data-wurl="' + esc(p.url) + '"><img loading="lazy" src="' + esc(p.url) + '" alt=""><i>第 ' + esc(p.seq) + ' 張紙' + (p.pos ? '・' + esc(p.pos) + 'NG' : '') + '<br><small>' + esc(p.time) + '　' + esc(p.name.slice(0, 40)) + '</small></i></button>';
      }).join('') : '<span class="muted">' + (S.wall.scope === 'day' ? '今天' : '這一批') + '還沒有 NG 照片</span>';
      $$('[data-wurl]').forEach(function (b) { b.onclick = function () { viewSheet(b.getAttribute('data-wf'), +b.getAttribute('data-ws')); }; });
    }).catch(function () {});
  }
  $$('#wallPos button').forEach(function (b) { b.onclick = function () { S.wall.pos = b.getAttribute('data-v'); S.wall.page = 1; $$('#wallPos button').forEach(function (x) { x.classList.toggle('on', x === b); }); loadWall(true); }; });
  $$('#wallScope button').forEach(function (b) { b.onclick = function () { S.wall.scope = b.getAttribute('data-v'); S.wall.page = 1; $$('#wallScope button').forEach(function (x) { x.classList.toggle('on', x === b); }); loadWall(true); }; });
  $('#wallPrev').onclick = function () { S.wall.page--; loadWall(true); };
  $('#wallNext').onclick = function () { S.wall.page++; loadWall(true); };
  $('#wallExport').onclick = function () { showTab('files'); showSub('files', 'aoi'); toast('在 AOI 影像資料夾選本批，按「匯出本批 NG 照片」'); };
  function imgBox(cap, url) {
    modal(cap, '<div class="imgbox"><img src="' + esc(url) + '" alt=""></div>', [{ text: '關閉' }]);
    $('#modal .modal-card').classList.add('wide');
  }
  // ---- 資料管理
  S.fm = { root: 'rec', path: '', sel: {}, entries: [], filter: 'all', usb: [] };
  // 跟程式存檔時同一個判斷：看主檔名的 NG／OK 字段，不能只找「NG」兩個字（副檔名 .png 裡面就有）
  function fmJudge(name) {
    var t = name.replace(/\.[^.]*$/, '').toUpperCase().split(/[_\-, .]+/);
    return t.indexOf('NG') >= 0 ? 'NG' : t.indexOf('OK') >= 0 ? 'OK' : '';
  }
  function fmEnter() {
    api('/api/fm/roots').then(function (j) {
      if (j && j.need_login) { loginBox(j.error, function () { showTab('files'); }, function () { showTab('mon'); }); return; }
      if (!j || !j.roots) { toast((j && j.error) || '無法開啟資料管理', true); showTab('mon'); return; }
      S.fm.roots = j.roots; S.fm.usb = j.usb || [];
      var root = S.sub.files === 'aoi' ? 'aoi' : 'rec';
      if (S.fm.root !== root) { S.fm.root = root; S.fm.path = ''; }
      fmTree(); fmList();
    }).catch(function (e) { toast(e.message, true); });
  }
  function fmRootLabel(k) { var r = (S.fm.roots || []).filter(function (x) { return x.key === k; })[0]; return r ? r.label : k; }
  function fmTree() {
    api('/api/fm/tree?root=' + S.fm.root).then(function (t) {
      function walk(list, d) {
        return list.map(function (n) {
          return '<div class="fmnode' + (n.rel === S.fm.path ? ' on' : '') + '" style="padding-left:' + (8 + d * 14) + 'px" data-fmgo="' + esc(n.rel) + '">' + (n.children.length ? '▾ ' : '　') + esc(n.name) + (n.locked ? ' <em>記錄中</em>' : '') + '</div>' + walk(n.children, d + 1);
        }).join('');
      }
      $('#fmTree').innerHTML = '<div class="fmnode root' + (S.fm.path === '' ? ' on' : '') + '" data-fmgo="">' + esc(fmRootLabel(S.fm.root)) + '</div>' + walk(Array.isArray(t) ? t : [], 1);
      $$('[data-fmgo]').forEach(function (el) { el.onclick = function () { S.fm.path = el.getAttribute('data-fmgo'); S.fm.sel = {}; fmTree(); fmList(); }; });
    }).catch(function () {});
  }
  function fmList() {
    var q = '/api/fm/list?root=' + S.fm.root + '&path=' + encodeURIComponent(S.fm.path);
    api(q).then(function (j) {
      if (j.ok === false) { toast(j.error, true); S.fm.path = ''; return; }
      S.fm.entries = j.entries;
      $('#fmPath').textContent = fmRootLabel(S.fm.root) + (S.fm.path ? ' › ' + S.fm.path.split('/').join(' › ') : '');
      $('#fmUp').disabled = !S.fm.path;
      var imgs = j.entries.filter(function (e) { return e.kind === 'img'; });
      var gallery = imgs.length > 0 && imgs.length >= j.entries.length / 2;
      $('#fmFilter').hidden = !gallery;
      var list = j.entries.filter(function (e) { return !gallery || S.fm.filter === 'all' || e.dir || fmJudge(e.name) === S.fm.filter; });
      S.fm.gallery = gallery; S.fm.galList = gallery ? list.filter(function (e) { return e.kind === 'img'; }) : [];
      S.fm.ngImgs = gallery ? j.entries.filter(function (e) { return e.kind === 'img' && fmJudge(e.name) === 'NG'; }) : [];
      $('#fmExpNg').hidden = !gallery; $('#fmExpNg').disabled = !S.fm.ngImgs.length;
      $('#fmOpenBtn').textContent = gallery ? '放大檢視' : '開啟／預覽';
      var PG = 48, pages = gallery ? Math.max(1, Math.ceil(list.length / PG)) : 1;
      if (S.fm.pageKey !== S.fm.root + '|' + S.fm.path + '|' + S.fm.filter) { S.fm.pageKey = S.fm.root + '|' + S.fm.path + '|' + S.fm.filter; S.fm.page = 0; }
      S.fm.page = Math.min(S.fm.page || 0, pages - 1);
      $('#fmPager').hidden = !gallery || pages <= 1;
      $('#fmPgInfo').textContent = '第 ' + (S.fm.page + 1) + ' / ' + pages + ' 頁';
      $('#fmPgPrev').disabled = S.fm.page <= 0; $('#fmPgNext').disabled = S.fm.page >= pages - 1;
      var shown = gallery ? list.slice(S.fm.page * PG, S.fm.page * PG + PG) : list;
      $('#fmCount').textContent = j.entries.length + ' 個項目' + (j.truncated ? '（只列前面的）' : '');
      var url = function (e) { return '/api/fm/raw?root=' + S.fm.root + '&path=' + encodeURIComponent(e.rel); };
      if (gallery) {
        $('#fmList').innerHTML = '<div class="fmgal">' + shown.map(function (e) {
          var ng = fmJudge(e.name) === 'NG';
          return '<label class="fmimg' + (ng ? ' ng' : '') + (S.fm.sel[e.rel] ? ' sel' : '') + '"><input type="checkbox" data-fmsel="' + esc(e.rel) + '"' + (S.fm.sel[e.rel] ? ' checked' : '') + '>' +
            (e.kind === 'img' ? '<img loading="lazy" src="' + url(e) + '" alt="" data-fmopen="' + esc(e.rel) + '">' : '<span class="fmfile" data-fmopen="' + esc(e.rel) + '">' + (e.dir ? '📁' : '📄') + '</span>') +
            '<i>' + esc(e.name) + '</i></label>';
        }).join('') + '</div>';
      } else {
        $('#fmList').innerHTML = '<table class="t"><thead><tr><th style="width:40px"><input type="checkbox" id="fmAll"></th><th class="l">名稱</th><th>狀態</th><th>大小</th><th>修改時間</th></tr></thead><tbody>' +
          (list.length ? list.map(function (e) {
            return '<tr><td><input type="checkbox" data-fmsel="' + esc(e.rel) + '"' + (S.fm.sel[e.rel] ? ' checked' : '') + '></td><td class="l"><a href="#" data-fmopen="' + esc(e.rel) + '">' + (e.dir ? '📁 ' : '') + esc(e.name) + '</a></td><td>' + (e.locked ? '<b class="rec">記錄中</b>' : '') + '</td><td>' + (e.dir ? '-' : fmtSize(e.size)) + '</td><td>' + esc(e.mtime) + '</td></tr>';
          }).join('') : '<tr><td colspan="5" class="muted">（空的）</td></tr>') + '</tbody></table>';
        var all = $('#fmAll'); if (all) all.checked = list.length > 0 && list.every(function (e) { return S.fm.sel[e.rel]; }); if (all) all.onchange = function () { list.forEach(function (e) { if (all.checked) S.fm.sel[e.rel] = true; else delete S.fm.sel[e.rel]; }); fmList(); };
      }
      $$('[data-fmsel]').forEach(function (c) { c.onchange = function () { var r = c.getAttribute('data-fmsel'); if (c.checked) S.fm.sel[r] = true; else delete S.fm.sel[r]; fmSelInfo(); }; });
      $$('[data-fmopen]').forEach(function (a) { a.onclick = function (ev) { ev.preventDefault(); fmOpen(a.getAttribute('data-fmopen')); }; });
      fmSelInfo();
    }).catch(function (e) { toast(e.message, true); });
  }
  function fmSelInfo() { $('#fmSel').textContent = '已選 ' + Object.keys(S.fm.sel).length + ' 個'; }
  function fmEntry(rel) { return S.fm.entries.filter(function (e) { return e.rel === rel; })[0]; }
  function fmOpen(rel) {
    var e = fmEntry(rel); if (!e) return;
    if (e.dir) { S.fm.path = rel; S.fm.sel = {}; fmTree(); fmList(); return; }
    var url = '/api/fm/raw?root=' + S.fm.root + '&path=' + encodeURIComponent(rel);
    $('#fmPrev').hidden = false; $('#fmPrevT').textContent = '預覽：' + e.name; dlLink($('#fmPrevDl'), url + '&dl=1');
    S.fm.prevRel = rel;
    var gl = S.fm.galList || [], gi = -1; gl.forEach(function (x, k) { if (x.rel === rel) gi = k; });
    $('#fmPrevNav').hidden = e.kind !== 'img';
    if (e.kind === 'img') {
      $('#fmPrevPrev').disabled = gi <= 0; $('#fmPrevNext').disabled = gi < 0 || gi >= gl.length - 1;
      $('#fmPrevNg').hidden = fmJudge(e.name) !== 'NG' || S.fm.root === 'rec';
      $('#fmPrevBox').innerHTML = '<div class="imgbox"><img src="' + url + '" alt=""></div>'; return;
    }
    if (e.kind === 'csv') {
      api('/api/fm/preview?root=' + S.fm.root + '&path=' + encodeURIComponent(rel)).then(function (p) {
        if (p.ok === false) { $('#fmPrevBox').textContent = p.error; return; }
        $('#fmPrevBox').innerHTML = '<table class="t nowrap"><thead><tr>' + p.header.map(function (h) { return '<th>' + esc(h) + '</th>'; }).join('') + '</tr></thead><tbody>' +
          p.rows.map(function (r) { return '<tr>' + r.map(function (c) { return '<td>' + esc(c) + '</td>'; }).join('') + '</tr>'; }).join('') + '</tbody></table>';
      });
      return;
    }
    $('#fmPrevBox').innerHTML = '<p class="note">這種檔案不能預覽，請按「下載」。</p>';
  }
  $('#fmPrevX').onclick = function () { $('#fmPrev').hidden = true; };
  function fmStep(d) {
    var gl = S.fm.galList || [], gi = -1; gl.forEach(function (x, k) { if (x.rel === S.fm.prevRel) gi = k; });
    var n = gl[gi + d]; if (!n) return;
    var pg = Math.floor((gi + d) / 48); if (pg !== S.fm.page) { S.fm.page = pg; fmList(); }
    fmOpen(n.rel);
  }
  $('#fmPrevPrev').onclick = function () { fmStep(-1); };
  $('#fmPrevNext').onclick = function () { fmStep(1); };
  $('#fmPrevBig').onclick = function () { var e = fmEntry(S.fm.prevRel); if (e) imgBox(e.name, '/api/fm/raw?root=' + S.fm.root + '&path=' + encodeURIComponent(e.rel)); };
  $('#fmPrevNg').onclick = function () { S.ngFolder = String(S.fm.prevRel || '').split('/')[0]; showTab('aoi'); showSub('aoi', 'ng'); };
  $('#fmPgPrev').onclick = function () { if (S.fm.page > 0) { S.fm.page--; fmList(); } };
  $('#fmPgNext').onclick = function () { S.fm.page++; fmList(); };
  $('#fmUp').onclick = function () { var p = S.fm.path.split('/'); p.pop(); S.fm.path = p.join('/'); S.fm.sel = {}; fmTree(); fmList(); };
  $$('#fmFilter button').forEach(function (b) { b.onclick = function () { S.fm.filter = b.getAttribute('data-f'); $$('#fmFilter button').forEach(function (x) { x.classList.toggle('on', x === b); }); fmList(); }; });
  function fmPost(op, body) {
    body.root = S.fm.root;
    return api('/api/fm/' + op, { json: body }).then(function (r) {
      if (r && r.need_login) { loginBox(r.error, function () { fmPost(op, body); }); return null; }
      if (r && r.ok === false && !r.need_pw) toast(r.error, true);
      return r;
    }).catch(function (e) { toast(e.message, true); return null; });
  }
  function fmPw(title, text, run) {
    modal(title, '<p class="note" style="font-size:14px;color:#1d2733">' + esc(text) + '</p><div class="fields"><label>帳號<input class="in" id="fpUser" autocomplete="username" autocapitalize="off" style="width:160px"></label>' +
      '<label>密碼<input class="in" type="password" id="fpPw" autocomplete="current-password" style="width:160px"></label></div><p class="note">要有「資料管理：刪除、改名」可以改的帳號。</p><p class="err" id="fpErr"></p>',
      [{ text: '取消' }, { text: '確定', cls: 'danger', onClick: function () {
        var u = $('#fpUser').value.trim(), p = $('#fpPw').value;
        if (!u || !p) { $('#fpErr').textContent = '請輸入帳號和密碼'; return false; }
        run(u, p).then(function (r) {
          if (!r) return;
          if (r.need_pw) { $('#fpErr').textContent = r.error; $('#fpPw').select(); return; }
          if (r.ok) closeModal();
        });
        return false;
      } }]);
    pwEnhance();
  }
  function fmPick(title, cb) {
    var opts = (S.fm.roots || []).map(function (r) { return '<option value="' + r.key + '"' + (r.key === S.fm.root ? ' selected' : '') + '>' + esc(r.label) + '</option>'; }).join('');
    modal(title, '<div class="fields"><label>放到<select class="in" id="fkRoot" style="width:200px">' + opts + '</select></label><label>資料夾（空白＝最上層）<input class="in" id="fkDir" value="' + esc(S.fm.path) + '" style="width:280px"></label></div><p class="note">資料夾用 / 分層，例如 2026-12/大成紙器。</p>',
      [{ text: '取消' }, { text: '確定', cls: 'pri', onClick: function () { cb($('#fkRoot').value, $('#fkDir').value.trim()); } }]);
  }
  $$('[data-fm]').forEach(function (b) {
    b.onclick = function () {
      var op = b.getAttribute('data-fm'), sel = Object.keys(S.fm.sel);
      if (op === 'exportng') { sel = (S.fm.ngImgs || []).map(function (e) { return e.rel; }); op = 'export'; if (!sel.length) { toast('這一批沒有 NG 照片', true); return; } }
      if (!sel.length) { toast('請先勾選檔案或資料夾', true); return; }
      if (op === 'open' && S.fm.gallery) { var ie = fmEntry(sel[0]); if (ie && ie.kind === 'img') { fmOpen(sel[0]); imgBox(ie.name, '/api/fm/raw?root=' + S.fm.root + '&path=' + encodeURIComponent(ie.rel)); return; } }
      var done = function (msg) { return function (r) { if (r && r.ok) { toast(msg); S.fm.sel = {}; fmTree(); fmList(); } }; };
      if (op === 'open') { fmOpen(sel[0]); return; }
      if (op === 'rename') {
        if (sel.length !== 1) { toast('一次只能改一個', true); return; }
        var e = fmEntry(sel[0]); if (!e) return;
        modal('重新命名', '<div class="fields"><label>新名稱<input class="in" id="fnName" value="' + esc(e.name) + '" style="width:340px"></label></div><p class="err" id="fnErr"></p>',
          [{ text: '取消' }, { text: '下一步', cls: 'pri', onClick: function () {
            var nn = $('#fnName').value.trim();
            if (!nn || nn === e.name) { $('#fnErr').textContent = '請輸入新的名稱'; return false; }
            setTimeout(function () {
              fmPw('確認重新命名', e.name + ' → ' + nn, function (u, p) { return fmPost('rename', { path: e.rel, name: nn, user: u, pw: p }).then(function (r) { if (r && r.ok) done('已改名')(r); return r; }); });
            }, 0);
          } }]);
        return;
      }
      if (op === 'delete') {
        fmPw('刪除 ' + sel.length + ' 個項目', '刪掉的東西會先放到資源回收筒。確定要刪除：' + sel.slice(0, 5).join('、') + (sel.length > 5 ? ' …' : ''), function (u, p) {
          return fmPost('delete', { paths: sel, user: u, pw: p }).then(function (r) { if (r && r.ok) done('已刪除')(r); return r; });
        });
        return;
      }
      if (op === 'copy' || op === 'move') {
        fmPick(op === 'copy' ? '複製到…' : '移動到…', function (dk, dd) { fmPost(op, { paths: sel, dest_root: dk, dest: dd }).then(done(op === 'copy' ? '已複製' : '已移動')); });
        return;
      }
      if (op === 'zip') { fmPost('zip', { paths: sel }).then(function (r) { if (r && r.ok) { toast('已壓縮：' + r.result); fmTree(); fmList(); } }); return; }
      if (op === 'export') {
        var usb = S.fm.usb || [];
        modal(b.getAttribute('data-fm') === 'exportng' ? '匯出本批 NG 照片（' + sel.length + ' 張）' : '匯出到 USB', usb.length ? '<div class="fields"><label>隨身碟<select class="in" id="fuDest" style="width:280px">' + usb.map(function (u) { return '<option value="' + esc(u.path) + '">' + esc(u.label + '（' + u.path + '）') + '</option>'; }).join('') + '</select></label></div><p class="note">會在隨身碟建立「AOI生產優化系統匯出_日期時間」資料夾，放進選取的檔案。</p>'
          : '<p class="note">沒有找到隨身碟。插上後關掉這個視窗，再按一次「匯出到 USB」。</p>',
          usb.length ? [{ text: '取消' }, { text: '匯出', cls: 'pri', onClick: function () { fmPost('export', { paths: sel, dest: $('#fuDest').value }).then(done('已匯出')); } }] : [{ text: '關閉', onClick: function () { fmEnter(); } }]);
      }
    };
  });
  $('#fmMkdir').onclick = function () {
    modal('新增資料夾', '<div class="fields"><label>放在<span class="static">' + esc($('#fmPath').textContent) + '</span></label><label>名稱<input class="in" id="fdName" style="width:240px"></label></div>',
      [{ text: '取消' }, { text: '建立', cls: 'pri', onClick: function () {
        var n = $('#fdName').value.trim(); if (!n) return false;
        fmPost('mkdir', { path: S.fm.path, name: n }).then(function (r) { if (r && r.ok) { toast('已建立'); fmTree(); fmList(); } });
      } }]);
  };


  // ---------------------------------------------------------------- 啟動
  // 人機（威綸 cMT3162X）：網址加 ?hmi=1，或瀏覽器標示是威綸，就把字和按鈕放大
  if (/[?&]hmi=1/.test(location.search) || /weintek|cmt-?3|easyweb/i.test(navigator.userAgent)) document.body.classList.add('hmi');
  $('#modal').addEventListener('click', function (e) { if (e.target.id === 'modal') closeModal(); });
  start();
  window.__daq = S;
})();
