# -*- coding: utf-8 -*-
"""把 IV4 每一次判定，對到「哪一張紙的第幾張照片」（v4.3.1）

為什麼要這個：400 張/分一張紙只有 150 ms，軟體每秒讀一次 PLC 紙張計數會把好幾張紙混在一起。
做法：
- PLC 每張紙記一筆（紙號、這張紙第一次觸發的「觸發序號」、拍幾張、旗標），放在 D 區，最新的一筆放最前面，舊的往後移，共 32 筆（v4.4.0）。
- IV4 每判定一次，結果編號 +1（使用者手冊 9-161 頁）。所以 結果編號 ＝ 觸發序號 ＋ K（固定差）。
- K 的求法：讀 PLC 之前先記下「最後收到的結果編號 R」，讀到 PLC 累計觸發數 T，d ＝ R −（T − 1）。
  機台靜止（T、R 都沒變）時 d 就是 K；還沒收過判定時，靜止的 T 就是第一筆判定的觸發序號。
  跑車中還沒拍、還沒回來的照片會讓 d 變小（PLC 一看到紙就把整張的張數加進 T），所以 d 變小不能當成漏觸發。
- IV4 漏掉觸發（STR 的觸發錯誤次數增加，9-156 頁）→ K 減掉漏掉的次數，那段時間的紙判「未檢查」。
- 出現 d > K（不可能的情況，例如有人手動觸發 IV4）→ 重新求 K，那段時間的紙判「未檢查」。
- 觸發沒到 IV4（IV4 也沒算觸發錯誤）→ 看判定的時間：紙跟紙中間一定有空檔，連續 10 張的空檔都落在紙的中間 → K 差幾張就修幾張。
  停止檢查、都不動 2 秒 → 再精確核對一次。（v4.4.8 改；以前用「最近 20 次 d 都 < K」，車快、糊面長時會誤判）
- PLC 的「拍照表來不及次數」(+2) 增加 → 重新對位。

PLC 區塊（起點可設定，D1100，共 HEAD + 4×RING 個字）：
  +0 已寫筆數（0～32767 循環）  +1 累計觸發數（0～32767 循環）  +2 保留（固定 0）  +3 紙屑次數  +4 來不及拍的張數
  +8 起每筆 4 字（+8＝最新一筆，+12＝前一筆…）：紙號、觸發序號、拍幾張、旗標
旗標：b0 糊面（光電 ON）比設定長、b1 糊面比設定短（開槽問題）、b2 拍照點沒排完
"""
import collections
import time

MOD = 32768
HEAD = 8
RING = 32
WORDS = HEAD + 4 * RING
FLAG_TEXT = {1: "糊面比設定長（開槽問題或黏紙屑）", 2: "糊面比設定短（開槽問題）", 4: "拍照點沒排完"}
WAIT_S = 3.0      # 照片判定最多等幾秒
SYNC_WAIT_S = 6.0  # K 還沒求出來時，紙最多等幾秒


def _diff(a, b):
    """a − b（0～32767 循環），回傳 −16384～16383"""
    return (a - b + MOD // 2) % MOD - MOD // 2


def flag_text(flags):
    return "、".join(t for b, t in FLAG_TEXT.items() if flags & b)


class ShotMapper:
    def __init__(self, on_event=None, clock=time.monotonic):
        self.ev = on_event or (lambda m: None)
        self.clock = clock
        self.dropped = 0           # 讀太慢、被蓋掉的紙張紀錄（主程式拿去補張數）
        self.reset()

    def reset(self):
        self.k = None
        self.last_wr = None
        self.r_last = None
        self.results = {}          # 結果編號 → 判定 dict
        self.queue = collections.deque()  # 等判定的紙
        self.win = collections.deque(maxlen=6)
        self.long = collections.deque(maxlen=20)   # 最近每次讀，IV4 落後 PLC 幾張
        self.gaps = collections.deque(maxlen=10)   # 最近每張紙，空檔在第幾張照片後面（0＝在紙的交界，正常）
        self.shots = collections.deque(maxlen=10)  # 最近每張紙拍幾張
        self.last_times = None     # 上一張紙每張照片判定到的時間
        self.sure = False          # 對位確定了沒（開程式時機台已在跑，要看幾張才確定）
        self.told = False
        self.idle_t = None         # 還沒收過判定時，PLC 靜止的觸發數
        self.move_at = None
        self.still = (None, None, 0.0)
        self.tbl_err = None
        self.prev = None           # 上一次 (T, R)
        self.trig_err = None
        self.t_now = None          # 最近讀到的 PLC 累計觸發數
        self.t_at_err = None       # 上一次讀 STR 時的觸發數
        self.bad = []              # [(觸發序號起, 止)] 這段的紙判未檢查

    # ------------------------------------------------------------ 輸入
    def snap(self):
        """讀 PLC 之前呼叫：記下目前最後收到的結果編號"""
        return self.r_last

    def on_result(self, r):
        no = r.get("no")
        if no is None:
            return
        self.results[no % MOD] = dict(r, t=self.clock())
        self.r_last = no % MOD
        if self.k is None and self.idle_t is not None:
            if self.move_at is None or self.clock() - self.move_at < 5:
                self._aligned(self.r_last - self.idle_t, True)
            self.idle_t = None
        if len(self.results) > 4000:   # 保險：清掉很舊的
            for key in sorted(self.results, key=lambda x: _diff(x, self.r_last))[:1000]:
                self.results.pop(key, None)

    def on_stats(self, st):
        """IV4 STR：觸發錯誤次數增加＝IV4 漏掉那幾個觸發"""
        e = st.get("trig_err")
        if e is None:
            return
        if self.trig_err is not None and e > self.trig_err and self.k is not None:
            n = e - self.trig_err
            self.k = (self.k - n) % MOD
            self.long.clear()
            self.gaps.clear()
            self.last_times = None
            lo = self.t_at_err if self.t_at_err is not None else self.t_now
            if lo is not None and self.t_now is not None:
                self.bad.append((lo, self.t_now))
            self.ev("IV4 漏掉 %d 次觸發（觸發錯誤），這段時間的紙判「未檢查」" % n)
        elif self.trig_err is not None and e < self.trig_err:
            pass  # IV4 統計被重置
        self.trig_err = e
        self.t_at_err = self.t_now

    def on_plc(self, block, r_snap, stopped=False):
        """block＝PLC 區塊（WORDS 個字）；r_snap＝讀之前 snap() 的值。stopped＝檢測已停止。回傳可以結算的紙"""
        if not block or len(block) < WORDS:
            return []
        wr, t = int(block[0]) % MOD, int(block[1]) % MOD
        if self.t_now is not None and _diff(t, self.t_now) < 0:
            self.ev("PLC 觸發數變小（PLC 重新上電或重置），重新對位")
            q = self.queue
            self.reset()
            self.queue = q
        prev_t = self.t_now
        self.t_now = t
        te = int(block[2])
        if self.tbl_err is not None and te != self.tbl_err and self.k is not None:
            self.ev("PLC 拍照表來不及（%d 次），重新對位，這段時間的紙判「未檢查」" % ((te - self.tbl_err) % 65536))
            self.bad.append((prev_t if prev_t is not None else t, t))
            self.k = None
            self.sure = False
            self.win.clear()
            self.long.clear()
            self.gaps.clear()
            self.last_times = None
        self.tbl_err = te
        self._estimate_k(t, r_snap, prev_t)
        self._check_still(t, r_snap, stopped)
        if self.last_wr is None:
            self.last_wr = wr          # 第一次：舊紀錄不算
        n = (wr - self.last_wr) % MOD
        if n > RING:
            self.ev("PLC 紙張紀錄漏讀 %d 筆（讀取太慢），這些紙沒有判定" % (n - RING))
            self.last_wr = (wr - RING) % MOD
            self.dropped += n - RING
            n = RING
        now = self.clock()
        for i in range(n):
            o = HEAD + 4 * (n - 1 - i)      # 最新的在最前面，所以從第 n 筆往回讀到第 1 筆
            no, trig, shots, flags = (int(x) for x in block[o:o + 4])
            self.shots.append(max(1, shots))
            self.queue.append({"no": no, "trig": trig % MOD, "shots": max(0, shots), "flags": flags, "t": now})
        self.last_wr = wr
        return self._emit(now)

    # ------------------------------------------------------------ K
    # PLC 一看到新的紙，就把整張要拍的張數先加進 T；照片還沒拍、判定還沒回來時，IV4 本來就會落後，
    # 糊面長、車速快時甚至一直追不上。所以「判定比觸發少」不能直接當成漏觸發（v4.4.7 以前這樣判，會把照片對到別張紙）。
    #   ① k 一定 ≥ 看過最大的 d，而且差不到一張紙的拍照數
    #   ② 紙跟紙中間有一段不拍照，判定也會空一段；連續好幾張空檔都不在紙的交界 → 對歪了幾張照片
    def _estimate_k(self, t, r, prev_t):
        if r is None:
            if self.k is None:          # 還沒收過判定：PLC 觸發數不動＝靜止，第一筆判定就是下一個觸發
                if t == prev_t:
                    self.idle_t, self.move_at = t, None
                elif self.idle_t is not None and self.move_at is None:
                    self.move_at = self.clock()
            return
        d = (r - (t - 1)) % MOD
        idle = self.prev is not None and self.prev == (t, r)
        self.prev = (t, r)
        if self.k is None:
            if idle:
                self._aligned(d, True)
            else:
                self.win.append(d)
                if len(self.win) >= 3:      # 開程式時機台已經在跑：先用最大的 d，再靠空檔確認
                    self._aligned(max(self.win, key=lambda x: _diff(x, self.win[-1])), False)
            return
        if _diff(d, self.k) > 0:
            if self.sure:
                self.ev("IV4 判定次數比 PLC 觸發多（有人手動觸發 IV4？），重新對位，這段時間的紙判「未檢查」")
            self.bad.append((prev_t if prev_t is not None else t, t))
            self.k = d
            self.long.clear()
            self.gaps.clear()
            self.last_times = None
            return
        if idle:
            return
        self.long.append(_diff(self.k, d))      # 落後幾張
        if len(self.long) < self.long.maxlen:
            return
        behind, s = min(self.long), max(self.shots or [16])
        if behind >= 200:
            self.ev("IV4 結果編號跳掉（IV4 重新上電，或觸發線斷過），重新對位")
            self.bad.append((prev_t if prev_t is not None else t, t))
            self.k = None
            self.sure = False
            self.win.clear()
            self.long.clear()
            self.gaps.clear()
            self.last_times = None
        elif behind >= s * 2:                    # 整張整張地少；判定慢的時候落後快一張是正常的，所以多留一張
            self._lost((behind // s - 1) * s, t)

    def _check_still(self, t, r, stopped):
        """檢測停止、觸發和判定都不動 2 秒：該拍的都拍完、該回的都回來了，這時的 d 一定準"""
        now = self.clock()
        if not stopped or r is None or self.still[:2] != (t, r):
            self.still = (t, r, now)
            return
        if now - self.still[2] < 2 or self.k is None:
            return
        d = (r - (t - 1)) % MOD
        if d != self.k:
            self.ev("停止檢查時核對：IV4 判定比 PLC 觸發少 %d 次（觸發沒到 IV4），已重新對位；這一批後段的照片可能對錯張，請看照片確認" % _diff(self.k, d))
            self._aligned(d, True)
        self.sure = True

    def _aligned(self, k, sure):
        self.k, self.sure = k % MOD, sure
        self.win.clear()
        self.long.clear()
        self.gaps.clear()
        self.last_times = None
        if sure:
            self.ev("IV4 結果編號已對位（差 %d）" % self.k)

    def _lost(self, n, t):
        """k 對歪了：n＞0 觸發沒到 IV4；n＜0 一開始就估太小"""
        if self.sure:
            self.ev("觸發有 %d 次沒到 IV4，重新對位；前面約 10 張紙的照片可能對錯張，後面還沒結算的判「未檢查」" % n if n > 0 else
                    "IV4 結果編號差 %d，重新對位；前面約 10 張紙的照片可能對錯張" % -n)
            self.bad.append((self.queue[0]["trig"] if self.queue else t, t))
        self.k = (self.k - n) % MOD
        self.long.clear()
        self.gaps.clear()
        self.last_times = None

    def _check_gap(self, times):
        """times＝這張紙每張照片判定到的時間。看空檔是不是落在紙跟紙中間"""
        prev, self.last_times = self.last_times, times
        if not prev or len(prev) < 2 or not times:
            return
        g = [b - a for a, b in zip(prev, prev[1:])] + [times[0] - prev[-1]]      # 最後一個＝紙跟紙中間
        big = max(range(len(g)), key=lambda i: g[i])
        rest = max(x for i, x in enumerate(g) if i != big)
        s = len(prev)
        self.gaps.append(((big + 1) % s, s) if g[big] >= 0.03 and g[big] >= rest * 1.8 else (-1, s))
        n0 = sum(1 for j, _ in self.gaps if j == 0)
        if not self.sure and n0 < 4 and len(self.gaps) == self.gaps.maxlen and all(j <= 0 for j, _ in self.gaps) and not self.told:
            self.told = True
            self.ev("開程式時機台已經在跑，而且紙跟紙太近，看不出照片是哪一張紙的：請按「停止檢查」，停 2 秒再「開始檢查」")
        if not self.sure and n0 >= 4:
            self.sure = True
            self.ev("IV4 結果編號已對位（差 %d）" % self.k)
        if len(self.gaps) >= (5 if not self.sure else self.gaps.maxlen):
            (j, s), c = collections.Counter(self.gaps).most_common(1)[0]
            if j > 0 and c >= len(self.gaps) * 0.8:
                self._lost(s - j if self.sure else -j, self.t_now)     # 對準過才會少；還沒對準時 k 只會估太小

    # ------------------------------------------------------------ 結算
    def _is_bad(self, trig, shots):
        for lo, hi in self.bad:
            if _diff(trig + shots, lo) > 0 and _diff(trig, hi) <= 0:
                return True
        return False

    def _emit(self, now):
        out = []
        while self.queue:
            s = self.queue[0]
            if self.k is None:
                if now - s["t"] < SYNC_WAIT_S:
                    break
                self.queue.popleft()
                out.append(dict(s, results=[None] * s["shots"], why="IV4 結果編號還沒對位"))
                self.last_times = None
                continue
            nos = [(s["trig"] + i + self.k) % MOD for i in range(s["shots"])]
            got = [self.results.get(x) for x in nos]
            done = all(g is not None for g in got)
            if not done and nos and self.r_last is not None and _diff(self.r_last, nos[-1]) <= 0 \
                    and now - s["t"] < WAIT_S:
                break  # IV4 還沒判完，等一下
            self.queue.popleft()
            for x in nos:
                self.results.pop(x, None)
            why = None
            sure = self.sure
            if done and nos:
                self._check_gap([g["t"] for g in got])
            else:
                self.last_times = None
            if self._is_bad(s["trig"], s["shots"]):
                why = "IV4 漏觸發／對位重來"
            elif not sure:
                why = "IV4 結果編號還在對位"
            elif not done:
                why = "IV4 判定沒收到 %d 張" % sum(1 for g in got if g is None)
            out.append(dict(s, results=got, why=why))
        # 很舊的 bad 區間丟掉
        if self.t_now is not None:
            self.bad = [(lo, hi) for lo, hi in self.bad if _diff(self.t_now, hi) < 2000]
        return out
