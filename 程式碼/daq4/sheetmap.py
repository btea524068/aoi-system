# -*- coding: utf-8 -*-
"""把 IV4 每一次判定，對到「哪一張紙的第幾張照片」（v4.3.1）

為什麼要這個：400 張/分一張紙只有 150 ms，軟體每秒讀一次 PLC 紙張計數會把好幾張紙混在一起。
做法：
- PLC 每張紙記一筆（紙號、這張紙第一次觸發的「觸發序號」、拍幾張、旗標），放在 D 區，最新的一筆放最前面，舊的往後移，共 32 筆（v4.4.0）。
- IV4 每判定一次，結果編號 +1（使用者手冊 9-161 頁）。所以 結果編號 ＝ 觸發序號 ＋ K（固定差）。
- K 的求法：讀 PLC 之前先記下「最後收到的結果編號 R」，讀到 PLC 累計觸發數 T，
  d ＝ R −（T − 1）。還在路上（IV4 還沒判完）的照片只會讓 d 變小，所以 d 的最大值就是 K。
  機台靜止（T、R 都沒變）時 d 就是 K；跑車中最近 6 次裡同一個最大值出現 2 次以上才採用。
- IV4 漏掉觸發（STR 的觸發錯誤次數增加，9-156 頁）→ K 減掉漏掉的次數，那段時間的紙判「未檢查」。
- 出現 d > K（不可能的情況，例如有人手動觸發 IV4）→ 重新求 K，那段時間的紙判「未檢查」。
- 最近 20 次的 d 全部 < K（PLC 排了但沒觸發到、IV4 沒算觸發錯誤）→ K 改成最大值，那段的紙判「未檢查」。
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
        self.long = collections.deque(maxlen=20)   # (d, T)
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
            lo = self.t_at_err if self.t_at_err is not None else self.t_now
            if lo is not None and self.t_now is not None:
                self.bad.append((lo, self.t_now))
            self.ev("IV4 漏掉 %d 次觸發（觸發錯誤），這段時間的紙判「未檢查」" % n)
        elif self.trig_err is not None and e < self.trig_err:
            pass  # IV4 統計被重置
        self.trig_err = e
        self.t_at_err = self.t_now

    def on_plc(self, block, r_snap):
        """block＝PLC 區塊（WORDS 個字）；r_snap＝讀之前 snap() 的值。回傳可以結算的紙"""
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
            self.win.clear()
            self.long.clear()
        self.tbl_err = te
        self._estimate_k(t, r_snap, prev_t)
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
            self.queue.append({"no": no, "trig": trig % MOD, "shots": max(0, shots), "flags": flags, "t": now})
        self.last_wr = wr
        return self._emit(now)

    # ------------------------------------------------------------ K
    def _estimate_k(self, t, r, prev_t):
        if r is None:
            return
        d = (r - (t - 1)) % MOD
        idle = self.prev is not None and self.prev == (t, r)
        self.prev = (t, r)
        if self.k is not None:
            self.long.append((d, t))
            if _diff(d, self.k) > 0:
                self.ev("IV4 判定次數比 PLC 觸發多（有人手動觸發 IV4？），重新對位，這段時間的紙判「未檢查」")
                self.bad.append((prev_t if prev_t is not None else t, t))
                self.k = d
                self.win.clear()
                self.long.clear()
            elif len(self.long) == self.long.maxlen and not idle:
                m = max((x for x, _ in self.long), key=lambda x: _diff(x, self.k))
                if _diff(m, self.k) < 0:
                    self.ev("IV4 判定次數比 PLC 觸發少（觸發沒到 IV4），重新對位，這段時間的紙判「未檢查」")
                    self.bad.append((self.long[0][1], t))
                    self.k = m
                    self.long.clear()
            return
        if idle:
            self.k = d
        else:
            self.win.append(d)
            if len(self.win) >= 3:
                m = max(self.win, key=lambda x: _diff(x, self.win[-1]))
                if sum(1 for x in self.win if x == m) >= 2:
                    self.k = m
        if self.k is not None:
            self.ev("IV4 結果編號已對位（差 %d）" % self.k)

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
            if self._is_bad(s["trig"], s["shots"]):
                why = "IV4 漏觸發／對位重來"
            elif not done:
                why = "IV4 判定沒收到 %d 張" % sum(1 for g in got if g is None)
            out.append(dict(s, results=got, why=why))
        # 很舊的 bad 區間丟掉
        if self.t_now is not None:
            self.bad = [(lo, hi) for lo, hi in self.bad if _diff(self.t_now, hi) < 2000]
        return out
