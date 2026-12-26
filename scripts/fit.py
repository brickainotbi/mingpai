#!/usr/bin/env python3
"""教學筆記「現在哪些股票符合」
爆量規則和股票戰情室相同：
  倍數：1.5～6 倍中，依該檔 2010 年起的歷史挑選（至少出現 8 次，隔天出長 K 的機率明顯高於平常）；看不出規律用 2 倍
  位置：收盤在近 60 根區間的 20% 以下＝底部，80% 以上＝高檔；只看近 5 個交易日，底部爆量還要沒跌破當天低點
結果存 data/fit.json；每檔倍數與中間結果存 data/burst.json。
"""
import datetime as dt
import json
import math
import os

MULTS = [1.5, 2, 2.5, 3, 4, 5, 6]
N20 = 20
LONG_DAYS = 6300      # 約 2010 年起，算倍數用
M_KEEP = 45           # 倍數多久重算一次（天）


def wilson(k, n, z=1.96):
    if not n:
        return 0.0
    p = k / n
    return (p + z * z / 2 / n - z * math.sqrt(p * (1 - p) / n + z * z / 4 / n / n)) / (1 + z * z / n)


def burst_mult(D):
    """D：[日期, 開, 高, 低, 收, 量]。和戰情室「爆量歷史統計」★ 同一套算法"""
    n = len(D)
    if n < 60:
        return 2
    big = [abs(b[4] / b[1] - 1) >= 0.03 if b[1] else False for b in D]
    ev, hit, bn, bk = [0] * len(MULTS), [0] * len(MULTS), 0, 0
    s = sum(b[5] for b in D[:N20])
    for i in range(N20, n):
        if i < n - 1:
            a = s / N20
            bn += 1
            bk += big[i + 1]
            if a > 0:
                for j, m in enumerate(MULTS):
                    if D[i][5] >= a * m:
                        ev[j] += 1
                        hit[j] += big[i + 1]
        s += D[i][5] - D[i - N20][5]
    best, sc = None, 0
    for j, m in enumerate(MULTS):
        w = wilson(hit[j], ev[j])
        if ev[j] >= 8 and (best is None or w > sc):
            best, sc = m, w
    return best if best and bn and sc > bk / bn else 2


def judge(D, M):
    """回傳這檔目前符合哪些教學規則"""
    n, out = len(D), {}
    if n < 85:
        return out
    C = [b[4] for b in D]
    px = round(C[-1], 2)
    vol = lambda k, e: sum(b[5] for b in D[e - k:e]) / k
    ma = lambda k, e=n: sum(C[e - k:e]) / k
    gap = lambda k: any(abs(D[i][1] / D[i - 1][4] - 1) > 0.11 for i in range(max(1, n - k), n))      # 除權、分割
    if not gap(65):
        lo = hi = None
        for i in range(n - 5, n):
            a = vol(N20, i)
            w = D[i - 59:i + 1]
            hh, ll = max(b[2] for b in w), min(b[3] for b in w)
            if not (a > 0 and hh > ll):
                continue
            x, p = D[i][5] / a, (C[i] - ll) / (hh - ll) * 100
            if p <= 20 and all(b[3] >= D[i][3] for b in D[i + 1:]) and (not lo or x > lo[1]):
                lo = [D[i][0], x, round(D[i][3], 2)]
            if p >= 80 and (not hi or x > hi[1]):
                hi = [D[i][0], x]
        if lo and lo[1] >= M:
            out["base"] = [px, lo[0], round(lo[1], 1), M, lo[2]]
        if hi and hi[1] >= M:
            out["top"] = [px, hi[0], round(hi[1], 1), M]
    if n < 260 or gap(250):
        return out
    m60, m240 = ma(60), ma(240)
    down = m60 < ma(60, n - 1)
    cross = any(C[i] >= ma(60, i + 1) and C[i - 1] < ma(60, i) for i in range(n - 20, n))
    vmax = max(vol(5, i + 1) for i in range(n - 20, n))
    if cross and not down and m60 <= C[-1] <= m60 * 1.05 and vol(5, n) <= vmax * 0.6:
        out["back"] = [px, round(m60, 2)]
    if down and m60 * 0.97 <= C[-1] < m60:
        out["resist"] = [px, round(m60, 2)]
    if not down and m60 <= C[-1] < m240 * 0.95:
        out["m123"] = [px, round(m240, 2)]
    return out


def build(cache, day, total):
    ok = {c: x for c, x in cache.items() if x.get("d") == day}
    fit = {"date": day, "n": len(ok), "total": total}
    for k in ("base", "top", "back", "resist", "m123"):
        fit[k] = [[c] + ok[c]["r"][k] for c in sorted(ok) if k in ok[c].get("r", {})]
    return fit


def update(codes, day, load, save, fetch, log, budget=110):
    """day：最新交易日。fetch(code, days) 回傳日 K。抓不到的下一次排程接著補，補滿九成才換掉舊結果"""
    codes = sorted(c for c in codes if len(c) == 4 and c.isdigit() and c[0] != "0")
    cache = {c: x for c, x in load("burst.json", {}).items() if c in codes}
    today, fails, used = dt.date.today(), 0, 0
    for c in codes:
        x = cache.get(c, {})
        old = not x.get("at") or (today - dt.date.fromisoformat(x["at"])).days > M_KEEP
        if x.get("d") == day and not old and load("s/%s.json" % c, {}).get("d"):
            continue
        if used >= budget or fails >= 5:
            break
        used += 1
        try:
            D = [b for b in fetch(c, LONG_DAYS if old else 560) if b[5] > 0 and b[1] and b[4]]
            if not D:
                raise ValueError("無資料")
        except Exception as e:
            fails += 1
            log("符合規則", c, "股價讀取失敗：", type(e).__name__)
            continue
        fails = 0
        if old:
            x["M"], x["at"] = burst_mult(D), today.isoformat()
        x["d"], x["r"] = D[-1][0], judge(D, x["M"])
        cache[c] = x
        save("s/%s.json" % c, {"d": D[-170:]}, compact=True)      # 搜尋個股時畫線圖用
    save("burst.json", dict(sorted(cache.items())), compact=True)
    done = sum(x.get("d") == day for x in cache.values())
    log("符合規則：%s 已算 %d / %d 檔" % (day, done, len(codes)))
    if codes and done >= len(codes) * 0.9:
        save("fit.json", build(cache, day, len(codes)), compact=True)
