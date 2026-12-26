#!/usr/bin/env python3
"""教學筆記的當日線圖：找出他講這個觀念時談到的股票，畫到直播當天為止，永久保存。

輸出 data/lk/<影片代號>.json：{教學標題: 線圖與說明}。找不到對應股票的教學不輸出，網頁改用歷史案例並註明。
說明文字全部由股價算出，不需要 AI。
"""
import datetime as dt
import json
import os
import re
import time

import chartcheck

TF = [("h", r"60 ?分|60 ?[Kk]|小時(線|K)"), ("W", r"[周週] ?K|[周週]線"), ("M", r"月 ?K")]
WORD = {"h": "60 分 K", "D": "日 K", "W": "週 K", "M": "月 K"}


VER = 5            # 圖的格式改版時加一，舊圖會自動重畫
LOOK = [("MA", r"均線|月線|季線|年線|扣抵|葛蘭碧|乖離|多頭排列|35 ?日"), ("VOL", r"成交量|量能|爆量|量縮|無量|大量|巨量|放量|帶量|均量|暴量"),
        ("MACD", r"MACD|柱狀|DIF|背離"), ("KD", r"KD|[KD] ?值|隨機指標"), ("GAP", r"缺口|跳空"),
        ("K", r"支撐|壓力|低點|高點|頭部|頸線|打底|築底|底部|下影線|長紅|長黑|位階|破底|前高|新低|新高|轉折"), ("CHIP", r"投信|法人|外資|籌碼|大戶|官股|國安")]


def looks(lesson, said=""):
    """他講這段時看線圖的哪些地方：整理文字提到的，加上 Gemini 從畫面記下的 look。"""
    text = lesson["title"] + "。" + "。".join(lesson["points"]) + said
    return [k for k, r in LOOK if re.search(r, text) or k in (lesson.get("look") or [])]


def timeframe(lesson, said=""):
    """他說明時看的週期：先看教學文字，再看 Gemini 從畫面記下的 tf，最後看他對這檔的說明；都沒提就是日 K。"""
    text = lesson["title"] + "。" + "。".join(lesson["points"])
    for t in (text, None, said):
        if t is None:
            if lesson.get("tf") in WORD:
                return lesson["tf"]
            continue
        for k, r in TF:
            if re.search(r, t):
                return k
    return "D"


def group(bars, tf):
    """日 K 合成週 K 或月 K"""
    out, last = [], None
    for b in bars:
        d = dt.date.fromisoformat(b[0])
        k = d.isocalendar()[:2] if tf == "W" else (d.year, d.month)
        if k != last:
            out.append(list(b))
            last = k
        else:
            o = out[-1]
            o[0], o[2], o[3], o[4], o[5] = b[0], max(o[2], b[2]), min(o[3], b[3]), b[4], o[5] + b[5]
    return out


def sma(a, n):
    out, s = [], 0.0
    for i, x in enumerate(a):
        s += x - (a[i - n] if i >= n else 0)
        out.append(round(s / n, 2) if i >= n - 1 else None)
    return out


def ema(a, n):
    e, out = a[0], []
    for x in a:
        e += (x - e) * 2 / (n + 1)
        out.append(e)
    return out


def kd(H, L, C, n=9):
    k = d = 50.0
    out = []
    for i in range(len(C)):
        a = max(0, i - n + 1)
        hi, lo = max(H[a:i + 1]), min(L[a:i + 1])
        r = (C[i] - lo) / (hi - lo) * 100 if hi > lo else 50
        k = k * 2 / 3 + r / 3
        d = d * 2 / 3 + k / 3
        out.append((k, d))
    return out


def fmt(x):
    return "{:,.0f}".format(x) if x >= 100 else "{:,.1f}".format(x).replace(".0", "")


def fmt2(x):
    return "{:,.0f}".format(x) if abs(x) >= 100 else "{:,.2f}".format(x)


def MD(d):
    return "%d/%d" % (int(d[5:7]), int(d[8:10]))


RV = {"pair": 1, "cost": 2, "break": 2, "thin": 2, "inst": 2, "dump": 2, "margin": 2, "low": 2, "support": 2, "shrink": 2, "divl": 2}      # 畫法改過的觀念，舊圖自動重畫


def his_price(stock, said):
    """他對這檔親口說的買進價位或護盤成本：(價位, 說明)。沒說就回傳 None"""
    got = []
    for s in (stock or {}).get("levels") or []:
        m = re.match(r"\s*(\d[\d,]*(?:\.\d+)?) ?元[:：]?\s*(.*)", str(s))
        if m and re.search(r"成本|上限|定標|買點|布局|佈局", m.group(2)):
            got.append((float(m.group(1).replace(",", "")), m.group(2)))
    num = [float(x.replace(",", "")) for x in re.findall(r"(\d[\d,]*(?:\.\d+)?) ?元", said)]
    hit = [g for g in got if g[0] in num]
    if hit:
        return hit[0]
    m = re.search(r"成本[^。，]{0,8}?(\d[\d,]*(?:\.\d+)?) ?元|(\d[\d,]*(?:\.\d+)?) ?元(?:以下|掛單)", said)
    return (float((m.group(1) or m.group(2)).replace(",", "")), "他說的價位") if m else got[0] if got else None


def chart(key, bars, date, name, index=False, said="", tf="D", look=(), lv=None, ex=None):
    bars = [b for b in bars if b[0][:10] <= date and b[5] > 0]
    if tf in "WM":
        bars = group(bars, tf)
    if len(bars) < (80 if tf in "Dh" else 45):
        return None
    n = len(bars) - 1
    O, H, L, C, V = ([b[i] for b in bars] for i in range(1, 6))
    a = max(0, n - (119 if tf == "h" else 89))
    u = "點" if index else "元"
    ma = tuple(k for k in ((35, 60, 124, 248) if key == "guard" else (20, 60, 124, 248)) if len(bars) > k + 20)      # 和看盤軟體相同的均線
    if tf == "h":
        ma = (5, 35, 200)
    elif tf in "WM":
        ma = (20, 60) if len(bars) > 70 else (5, 20)
    M = {k: sma(C, k) for k in set(ma) | {20, 60}}
    vm = sma(V, 20)
    e = [x - y for x, y in zip(ema(C, 12), ema(C, 26))]
    sg = ema(e, 9)
    kk = kd(H, L, C)
    nm = {5: "5 日線", 20: "月線", 35: "35日線", 60: "季線", 124: "半年線", 248: "年線"} if tf == "D" else {
        k: "%d%s" % (k, {"h": "均線", "W": "週均線", "M": "月均線"}[tf]) for k in (5, 20, 35, 60, 124, 200, 248)}
    mid, big_ = (35, 200) if tf == "h" else (20, 60) if tf == "D" else ma      # 短、長均線
    md = (lambda x: "%d/%d %d時" % (int(x[5:7]), int(x[8:10]), int(x[11:13]))) if tf == "h" else MD
    st, mk, o = [], [], {}
    d = [b[0] for b in bars]
    pct = lambda x, y: round(abs(y / x - 1) * 100)

    def add(t, *m):
        st.append(t)
        if m:
            mk.append([m[0] - a, m[1], len(st)] + list(m[2:]))

    def slope(k):
        m = M[k]
        r = m[n] / m[n - 5] - 1 if n >= 5 and m[n - 5] else 0
        return "往上" if r > .003 else "往下" if r < -.003 else "走平"

    def where(k, dx=0):
        k = mid if k == 20 else big_ if k == 60 else k
        if M[k][n] is None:
            k = 35 if tf == "h" else 20
        m = M[k][n]
        r = C[n] / m - 1
        pos = "幾乎貼著" if abs(r) < .01 else ("在%s之上，高出 %d%%" if r > 0 else "在%s之下，低了 %d%%") % (nm[k], round(abs(r) * 100))
        if abs(r) < .01:
            pos += nm[k]
        add("%s 收 %s %s，%s。%s約 %s %s，正%s。" % (md(d[n]), fmt(C[n]), u, pos, nm[k], fmt(m), u, slope(k)), n, "d" if r < 0 else "u", dx)

    def cross(k):
        m = M[k]
        for i in range(n, max(a, k), -1):
            if m[i - 1] is None:
                return None
            if (C[i] > m[i]) != (C[i - 1] > m[i - 1]):
                return i, C[i] > m[i]
        return None

    def spike(lo, hi, need=1.8):
        c = [(V[i] / vm[i - 1], i) for i in range(max(lo, 21), hi + 1) if vm[i - 1]]
        c = max(c) if c else (0, 0)
        return c if c[0] >= need else None

    def volume_now():
        if tf == "h":                                           # 每小時的量本來就不平均，不拿單根來比
            return
        r = V[n] / vm[n]
        add("%s 成交量是近 20 天平均的 %d%%，%s。" % (md(d[n]), round(r * 100), "量能不足，漲跌先打折看" if r < .8 else "量有放大" if r > 1.2 else "和平常差不多"), n, "v", -6)

    def extra(kind):
        """股價圖看不到的資料，畫在最下面一格：投信買賣超、大戶持股、融資餘額。沒有資料就不畫這張圖"""
        q = {k: v for k, v in (ex or {}).items() if k <= date}
        ds = [x[:10] for x in d[a:]]
        if kind == "hold":                                      # 集保每週公布一次，沿用最近一次的數字
            ks, out = sorted(q), []
            for x in ds:
                z = [k for k in ks if k <= x]
                out.append(q[z[-1]] if z else None)
            z = [k for k in ks if k >= ds[0]]
            if len(z) < 5:
                return False
            o["ex"] = {"k": "line", "t": "大戶", "u": "%", "d": out, "src": "大戶持股：臺灣集中保管結算所（集保戶股權分散表）"}
            p, r = q[z[0]], q[z[-1]]
            add("持有 400 張以上的大戶，持股比例從 %s 的 %.1f%% 變成 %s 的 %.1f%%，%s。" % (MD(z[0]), p, MD(z[-1]), r, "籌碼往大戶集中" if r > p else "沒有增加"), n, "x", -8)
            o["fx"] = "hold+" if r > p + .3 else "hold-"
        elif kind in ("trust", "inst"):
            v = [None if x not in q else round(q[x][0] if kind == "trust" else q[x][0] + q[x][1]) for x in ds]
            if any(x is None for x in v[-10:]):
                return False
            w, s_ = "投信" if kind == "trust" else "投信加外資", sum(v[-10:])
            o["ex"] = {"k": "bar", "t": "投信" if kind == "trust" else "法人", "u": "張", "d": v, "src": "法人買賣超：證交所、櫃買中心（FinMind 整理）"}
            add("%s 為止的 10 個交易日，%s合計%s %s 張。" % (MD(d[n]), w, "買超" if s_ > 0 else "賣超", format(abs(s_), ",")), n, "x", -8)
            o["fx"] = "buy" if s_ > 0 else "sell"
        elif kind == "margin":
            v = [q.get(x) for x in ds]
            if sum(x is None for x in v) > 5 or v[-1] is None:
                return False
            o["ex"] = {"k": "line", "t": "融資", "u": "億", "d": [x and x[0] for x in v], "src": "融資融券餘額：證交所（FinMind 整理）"}
            j = max((i for i in range(len(v)) if v[i]), key=lambda i: v[i][0])
            add("融資餘額從 %s 的 %s 億元降到 %s 的 %s 億元，少了 %d%%，借錢買股票的人大量退場。" % (MD(ds[j]), format(round(v[j][0]), ","), MD(ds[-1]), format(round(v[-1][0]), ","), pct(v[j][0], v[-1][0])), a + j, "x", 0)
            b_ = v[-21] if v[-21] else v[-20]
            r = v[-1][1] / b_[1] - 1
            add("融券餘額 %.1f 萬張，和 20 個交易日前比%s。" % (v[-1][1] / 1e4, "差不多，還沒明顯增加" if abs(r) < .05 else "%s %d%%" % ("增加" if r > 0 else "減少", round(abs(r) * 100))), n, "x", -8)
            o["fx"] = "margin" if v[-1][0] < v[j][0] * .95 else ""
        return True

    if key == "deduct" and n < 60 or key in ("cost", "chips") and n < 60:
        key = "ma"
    top = max(range(a, n + 1), key=lambda i: H[i])
    bot = min(range(a, n + 1), key=lambda i: L[i])
    if key == "gap":
        g = []
        for i in range(a + 1, n + 1):
            if L[i] > H[i - 1] * 1.005:
                f = next((j for j in range(i + 1, n + 1) if L[j] <= H[i - 1]), None)
                g.append((i, H[i - 1], L[i], f, "up"))
            elif H[i] < L[i - 1] * .995:
                f = next((j for j in range(i + 1, n + 1) if H[j] >= L[i - 1]), None)
                g.append((i, H[i], L[i - 1], f, "dn"))
        up = [x for x in g if x[4] == "up"]                     # 他講的多半是向上跳空，取最近兩個
        big = up[-2:] or g[-2:]
        if not big:
            return None
        o["zn"] = []
        for i, lo, hi, f, w in big:
            o["zn"].append([i - 1 - a, (f or n) - a, lo, hi])
            add("%s 向%s跳空，%s 到 %s %s沒有成交，是%s。%s" % (md(d[i]), "上" if w == "up" else "下", fmt(lo), fmt(hi), u, "支撐缺口" if w == "up" else "壓力缺口",
                "%s 已經補完。" % md(d[f]) if f else "到 %s 還沒補完。" % MD(date)), i, "d" if w == "up" else "u")
        where(20)
    elif key == "macd":
        f = next((i for i in range(n, a, -1) if (e[i] > sg[i]) != (e[i - 1] > sg[i - 1])), None)
        red = e[n] > sg[n]
        if f:
            add("%s 那根，MACD 柱狀體由%s，股價收 %s %s。" % (md(d[f]), "綠轉紅" if red else "紅轉綠", fmt(C[f]), u), f, "m")
        add("到 %s，柱狀體是%s的，%s。" % (md(d[n]), "紅" if red else "綠", "短線力道轉強" if red else "但綠柱已經縮短，快要轉紅" if e[n] - sg[n] > e[n - 1] - sg[n - 1] else "還沒轉強，要等轉紅"), n, "m", -8)
        where(20)
    elif key == "div":
        g = 6 if tf == "h" else 4                               # 波段低點：前後各 g 根裡最低
        lows = [i for i in range(a + 3, n + 1) if L[i] == min(L[max(a, i - g):i + g + 1])]
        dif = lambda i: min(e[max(a, i - 2):i + 4])             # 指標的低點常晚一兩根，取附近最低
        span = 110 if tf == "h" else 60
        lower = lambda x, y: 5 <= y - x <= span and L[y] < L[x] and L[y] == min(L[x:y + 1])

        def before(y):                                          # 往前找價格較高、指標卻較低的低點
            c = [x for x in lows if lower(x, y) and dif(y) > dif(x)]
            return min(c, key=dif) if c else None
        ys = [y for y in reversed(lows) if any(lower(x, y) for x in lows)][:1]
        if not ys:
            return None
        y = ys[0]
        x = before(y)
        ok = x is not None
        x = x if ok else max(x for x in lows if lower(x, y))
        w = before(x) if ok else None
        pts = ([w] if w is not None else []) + [x, y]
        o["tl"] = [[p - a, L[p], q - a, L[q]] for p, q in zip(pts, pts[1:])]
        o["ml"] = [[p - a, q - a] for p, q in zip(pts, pts[1:])]
        for q, p in enumerate(pts):
            add("%s%s %s %s。" % (md(d[p]), " 低點" if q == 0 else " 再破底，到", fmt(L[p]), u), p, "d", -8 if q == 0 else 0)
        add(("MACD 黃線的低點卻%s高，價格破底、指標沒破底，%s 上%s。" % ("一次比一次" if w is not None else "比前一次", WORD[tf], "連續兩次，就是二度低檔背離" if w is not None else "就是低檔背離"))
            if ok else "這段 %s 看不出明顯的 MACD 背離，他比較的低點可能不同。" % WORD[tf], y, "m")
        where(20)
    elif key == "divh":                                         # 高點和 MACD 高點比較：有沒有頂背離
        g = 6 if tf == "h" else 4
        hs = [i for i in range(a + 3, n + 1) if H[i] == max(H[max(a, i - g):i + g + 1])]
        dh = lambda i: max(e[max(a, i - 2):i + 4])
        y = max(range(max(a, n - (30 if tf == "h" else 15)), n + 1), key=lambda i: H[i])                        # 最近的高點
        c = [x for x in hs if 5 <= y - x <= (110 if tf == "h" else 60) and H[x] < H[y] and H[y] == max(H[x:y + 1])]
        if not c:
            return None
        x = max(c, key=dh)
        bad = dh(y) < dh(x)
        o["fx"] = "divh" if bad else "nodiv"
        o["tl"], o["ml"] = [[x - a, H[x], y - a, H[y]]], [[x - a, y - a]]
        add("%s 高點 %s %s。" % (md(d[x]), fmt(H[x]), u), x, "u", -8)
        add("%s 再創新高，到 %s %s。" % (md(d[y]), fmt(H[y]), u), y, "u")
        add("MACD 黃線的高點%s，%s 上%s。" % ("卻比前一次低", WORD[tf], "就是高檔背離，要小心") if bad else "MACD 黃線也跟著創新高，%s 上沒有頂背離，漲的力道還在。" % WORD[tf], y, "m")
        where(20)
    elif key == "price":                                        # 他親口說的買進價位：畫線，圈出跌到那個價位附近的地方
        if not lv:
            return None
        P, lab = lv
        near = [i for i in range(max(a, n - 40), n + 1) if L[i] <= P * 1.01]
        if not near or not min(L[a:]) * .95 <= P <= max(H[a:]) * 1.05:
            return None
        o["fx"] = "price"
        o["ln"] = [[P, "他說 " + fmt(P), "#ffd84d", 0]]
        grp = [near[-1]]
        for i in near[-2::-1]:                                  # 最近一段（中間隔 5 天以內算同一段）
            if grp[-1] - i > 5:
                break
            grp.append(i)
        lo_, q = min(L[grp[-1]:grp[0] + 1]), min(range(grp[-1], grp[0] + 1), key=lambda i: L[i])
        o["ci"] = [[grp[-1] - a, grp[0] - a, lo_, max(P, min(H[grp[-1]:grp[0] + 1]))]]
        add("黃虛線是他說的價位 %s %s（%s）。" % (fmt(P), u, lab), a + 34, P)
        add("圈起來是股價跌到這個價位附近的地方，%s 最低 %s %s。" % (md(d[q]), fmt(L[q]), u), q, "d")
        r = C[n] / P - 1
        add("%s 收 %s %s，%s。" % (md(d[n]), fmt(C[n]), u, "和他說的價位差不多" if abs(r) < .01 else "比他說的價位高 %d%%，%s" % (round(r * 100), "還在附近" if r < .03 else "已經漲離") if r > 0 else "還在他說的價位以下，低了 %d%%" % round(-r * 100)), n, "u")
    elif key == "thin":                                         # 一天成交幾張
        o["fx"] = "thin"
        add("近 20 天平均一天成交約 %s 張。" % format(round(vm[n] / 1000), ","), n - 10, "v")
        add("%s 成交 %s 張（收盤統計，和他直播當下說的張數可能不同）。" % (md(d[n]), format(round(V[n] / 1000), ",")), n, "v", -6)
        where(60)
    elif key == "margin":
        if not extra("margin"):
            return None
        where(60)
    elif key == "hold":
        if not extra("hold"):
            return None
        where(60)
    elif key == "hs":                                           # 頭肩底：左肩、頭、右肩、頸線
        best, q = None, min(range(a, n + 1), key=lambda i: L[i])      # 頭部＝這段走勢的最低點
        r_ = min(range(q + 4, n), key=lambda i: L[i]) if q + 6 < n else None
        for l in range(max(a, q - 35) + 1, q - 4) if r_ else ():
            if L[l] != min(L[max(a, l - 3):l + 4]) or min(L[l], L[r_]) <= L[q] * 1.02 or abs(L[l] / L[r_] - 1) > .13:
                continue
            for k in [k for k in range(r_, max(q + 4, r_ - 25), -1) if L[k] == min(L[max(q + 4, k - 3):k + 4])][:1] or [r_]:
                p1, p2 = max(H[l:q + 1]), max(H[q:k + 1])
                nk = max(p1, p2)
                bo = next((i for i in range(k + 1, n + 1) if C[i] > nk), None)
                if bo and n - bo <= 25 and nk > L[q] * 1.1 and min(p1, p2) > max(L[l], L[k]) * 1.03 and abs(p1 / p2 - 1) < .13:
                    z = abs(L[l] / L[k] - 1) + abs(p1 / p2 - 1)
                    if best is None or z < best[0]:
                        best = (z, l, q, k, nk, bo)
        if not best:                                            # 右肩不是頭部之後的最低點：改找站上頸線前最後一個波段低點
            for l in range(max(a, q - 35) + 1, max(a, q - 4)):
                if L[l] != min(L[max(a, l - 3):l + 4]) or L[l] <= L[q] * 1.02:
                    continue
                for k in range(q + 6, n):
                    if L[k] != min(L[max(q + 4, k - 5):k + 6]) or L[k] <= L[q] * 1.02 or abs(L[l] / L[k] - 1) > .13:
                        continue
                    p1, p2 = max(H[l:q + 1]), max(H[q:k + 1])
                    nk = max(p1, p2)
                    bo = next((i for i in range(k + 1, n + 1) if C[i] > nk), None)
                    if bo and n - bo <= 25 and nk > L[q] * 1.1 and min(p1, p2) > max(L[l], L[k]) * 1.03 and abs(p1 / p2 - 1) < .13:
                        z = abs(L[l] / L[k] - 1) + abs(p1 / p2 - 1)
                        if best is None or z < best[0]:
                            best = (z, l, q, k, nk, bo)
        if not best:
            return None
        _, l, q, r_, nk, bo = best
        o["fx"] = "hs"
        o["ln"] = [[nk, "頸線 " + fmt(nk), "#ffd84d", l - a, "r"]]
        o["tl"] = [[l - a, L[l], q - a, L[q]], [q - a, L[q], r_ - a, L[r_]]]
        add("左肩：%s 低點 %s %s。" % (md(d[l]), fmt(L[l]), u), l, "d", -8)
        add("頭部：%s 最低，%s %s。" % (md(d[q]), fmt(L[q]), u), q, "d")
        add("右肩：%s 低點 %s %s，沒有再破底。" % (md(d[r_]), fmt(L[r_]), u), r_, "d", 8)
        add("%s 收 %s %s，突破頸線 %s %s，型態完成。" % (md(d[bo]), fmt(C[bo]), u, fmt(nk), u), bo, "u")
    elif key == "back":                                         # 站上季線後拉回，量縮守住
        c = cross(60)
        i = next((i for i in range(n, max(a, n - 30), -1) if M[60][i - 1] is not None and C[i] >= M[60][i] and C[i - 1] < M[60][i - 1]), None)
        if not i:
            return None
        j = max(range(i, n + 1), key=lambda k: H[k])
        add("%s 站上季線（收 %s %s）。" % (md(d[i]), fmt(C[i]), u), i, "d")
        if j < n:
            add("%s 最高 %s %s，之後拉回。" % (md(d[j]), fmt(H[j]), u), j, "u")
        where(60, 6)
        volume_now()
    elif key in ("vtop", "vlow", "volume"):
        s = spike(a, n)
        if key != "volume":                                     # 低檔找收紅的大量，高檔找靠近高點的大量
            lo_, hi_ = min(L[a:]), max(H[a:])
            c = [(V[i] / vm[i - 1], i) for i in range(max(a, 21), n + 1) if vm[i - 1] and V[i] / vm[i - 1] >= 1.8 and
                 (C[i] >= O[i] and (C[i] - lo_) / (hi_ - lo_) < .5 if key == "vlow" else (H[i] - lo_) / (hi_ - lo_) > .6)]
            s = max(c) if c else None
            if not s:
                return None
        if key == "volume" or not s:
            r = [i for i in range(n - 9, n + 1) if V[i] < vm[i]]
            add("最近 10 個交易日，有 %d 天的量低於白線（近 20 天平均量）。%s" % (len(r), "量能不足。" if len(r) >= 6 else "量能還可以。"), n - 5, "v")
        if s:
            r, i = s
            o["hot"] = [i - a]
            o["ln"] = [[L[i], "爆量低點 " + fmt(L[i]), "#ffd84d", i - a, "r"]]
            pos = (C[i] - min(L[a:i + 1])) / max(max(H[a:i + 1]) - min(L[a:i + 1]), 1e-9)
            add("%s 爆出平常 %.1f 倍的量，位置在這段走勢的%s。" % (md(d[i]), r, "高檔" if pos > .66 else "低檔" if pos < .34 else "中段"), i, "v")
            b = next((j for j in range(i + 1, n + 1) if C[j] < L[i]), None)
            if i == n:
                add("記住當天低點 %s %s，之後跌破就是轉弱。" % (fmt(L[i]), u))
            else:
                add("當天低點 %s %s，%s" % (fmt(L[i]), u, ("%s 一度跌破，後來又站回。" % md(d[b]) if C[n] > L[i] else "%s 收盤跌破，爆量那天買的人套牢。" % md(d[b])) if b else "到 %s 都沒有收盤跌破，還守得住。" % MD(date)), *((b, "d") if b else ()))
        volume_now() if key == "volume" else where(60)
    elif key == "deduct":
        k = n - 59
        o["ln"] = [[C[k], "扣抵值 " + fmt(C[k]), "#22e5ff", max(0, k - a), "r"]]
        add("季線的扣抵值是 60 天前（%s）的 %s %s。" % (md(d[k]), fmt(C[k]), u), max(k, a), "u")
        add("%s 收 %s %s，%s扣抵值，季線接下來會%s。" % (md(d[n]), fmt(C[n]), u, "高於" if C[n] > C[k] else "低於", "往上彎" if C[n] > C[k] else "往下彎"), n, "d")
    elif key in ("cost", "chips"):
        w = range(n - 59, n + 1)
        cv = [None] * len(C)
        for i in range(max(59, a), n + 1):
            r = range(i - 59, i + 1)
            cv[i] = round(sum((H[j] + L[j] + C[j]) / 3 * V[j] for j in r) / sum(V[j] for j in r), 2)
        M = {61: cv}
        ma = (61,)
        ab = sum(V[i] for i in w if (H[i] + L[i] + C[i]) / 3 > C[n]) / sum(V[i] for i in w)
        r = C[n] / cv[n] - 1
        add("藍線是近 60 天全市場買進的平均成本，約 %s %s。" % (fmt(cv[n]), u), max(a, n - 40), cv[max(a, n - 40)] or C[n])
        add("%s 收 %s %s，和平均成本差不多。" % (md(d[n]), fmt(C[n]), u) if abs(r) < .025 else "%s 收 %s %s，%s平均成本 %d%%，%s。" % (md(d[n]), fmt(C[n]), u, "高於" if r > 0 else "低於", round(abs(r) * 100), "多數人賺錢，套牢壓力較小" if r > 0 else "多數人套牢，漲回來會有賣壓"), n, "d" if r < 0 else "u")
        add("近 60 天的成交量，有 %d%% 發生在比現在高的價位。" % round(ab * 100))
        if ex is not None and not extra("trust" if key == "chips" and look and "TRUST" in look else "inst"):
            return None
    elif key in ("base", "top"):
        i, j = bot, top
        o["ln"] = [[L[i], "低點 " + fmt(L[i]), "#5fe07f", 0], [H[j], "高點 " + fmt(H[j]), "#ff9a3d", 0, "r"]]
        add("這段期間最高 %s %s（%s）。%s 收 %s %s，%s。" % (fmt(H[j]), u, md(d[j]), md(d[n]), fmt(C[n]), u, "就在高點附近" if pct(H[j], C[n]) < 3 else "從高點跌了 %d%%" % pct(H[j], C[n])), j, "u")
        add("最低 %s %s（%s），%s。" % (fmt(L[i]), u, md(d[i]), ("剛在破底，還沒打底" if C[n] < L[i] * 1.05 else "到 %s 已反彈 %d%%，但才過 %d 天，還不能確定打底完成" % (md(d[n]), pct(L[i], C[n]), n - i)) if n - i <= 3 else "之後 %d 個交易日沒有再破底" % (n - i)), i, "d")
        where(60, -6)
    else:
        pair_ = (35, 200) if tf == "h" else ma[:3] if key == "squeeze" else ma[:2]
        ma_ = [k for k in pair_ if M[k][n] is not None]
        for c, k in sorted((cross(k), k) for k in ma_[::-1][:3] if cross(k)):
            if c:
                add("%s %s%s（收 %s %s）。" % (md(d[c[0]]), "站上" if c[1] else "跌破", nm[k], fmt(C[c[0]]), u), c[0], "d" if c[1] else "u")
        if key == "break60":                                    # 跌破後反彈到季線附近、又站不上去：他說要賣的位置
            m = M[60]
            c = [i for i in range(max(a, 70), n + 1) if m[i] and m[i - 8] and sum(C[j] < m[j] for j in range(i - 8, i)) >= 6 and H[i] >= m[i] * .96 and C[i] < m[i] * 1.02
                 and H[i] == max(H[max(a, i - 4):i + 5]) and min(L[max(a, i - 25):i]) < H[i] * .93 and C[n] < H[i]]
            if c:
                i = c[-1]
                o["fx"] = "rebound"
                o["ci"] = [[max(i - 2, a) - a, min(i + 2, n) - a, min(C[i], m[i]), H[i]]]
                add("圈起來的地方：%s 反彈到最高 %s %s，季線約 %s %s，站不上去。這就是他說的賣點。" % (md(d[i]), fmt(H[i]), u, fmt(m[i]), u), i, "u")
        where(35 if key == "guard" and tf in "Dh" else 60, 6)
        if key == "bias":
            r = C[n] / M[60][n] - 1
            add("離季線%s，%s。" % (("%d%%" % round(abs(r) * 100)), "偏離大，容易往季線靠" if abs(r) > .15 else "偏離不算大"))
        volume_now()
    lo, hi = min(L[a:]), max(H[a:])                             # 他提到的價位，落在圖的範圍內才畫
    seen = [lv[0]] if key == "price" else []
    for x in re.findall(r"(\d[\d,]*(?:\.\d+)?) ?元", said):
        x = float(x.replace(",", ""))
        if lo * .93 <= x <= hi * 1.07 and all(abs(x / y - 1) > .04 for y in seen) and len(seen) < 2:
            seen.append(x)
            o.setdefault("ln", []).append([x, "他提到 " + fmt(x), "#ffffff", 0]) if key != "price" else None
    if "MACD" in look and key not in ("macd", "div", "divh"):
        f = next((i for i in range(n, a, -1) if (e[i] > sg[i]) != (e[i - 1] > sg[i - 1])), None)
        add("MACD 柱狀體是%s的%s，DIF %s、MACD %s。" % ("紅" if e[n] > sg[n] else "綠", "，%s 開始" % md(d[f]) if f else "", fmt2(e[n]), fmt2(sg[n])), n, "m", -8)
    if "KD" in look or key in ("div", "divh"):
        x, y = kk[n]
        f = next((i for i in range(n, a, -1) if (kk[i][0] > kk[i][1]) != (kk[i - 1][0] > kk[i - 1][1])), None)
        add("KD：K %.0f、D %.0f，%s%s。" % (x, y, "在高檔，留意過熱" if x > 80 else "在低檔，跌深" if x < 20 else "在中間區", "，%s %s交叉" % (md(d[f]), "黃金" if x > y else "死亡") if f else ""), n, "k", -8)
    if "VOL" in look and key not in ("vtop", "vlow", "volume") and not any("成交量是" in t for t in st):
        volume_now()
    if tf != "D":                                               # 說明裡的「天」改成「根」
        for x, y in (("近 20 天平均", "近 20 根平均"), ("個交易日", "根 K 棒"), ("60 天", "60 根"), (" 天的量", " 根的量"), ("那天", "那根"), ("當天低點", "那根低點"), ("季線", nm.get(60 if key == "deduct" else big_, "均線"))):
            st = [t.replace(x, y) for t in st]
    o["nm"] = {str(k): nm.get(k, "近 60 根平均成本") for k in ma} if tf != "D" else {}
    w = slice(a, n + 1)
    v5, v10 = sma(V, 5), sma(V, 10)
    o.update(ver=VER, look=["K"] if key == "price" else [k for k in look if k != "TRUST"], macd=[[round(x, 2), round(y, 2)] for x, y in zip(e, sg)][a:], kd=[[round(x, 1), round(y, 1)] for x, y in kk][a:],
             v5=[int(x or 0) or None for x in v5[w]], v10=[int(x or 0) or None for x in v10[w]], tf=tf, key=key, name=name, ix=int(index), b=[[b[0]] + [round(x, 2) for x in b[1:5]] + [int(b[5])] for b in bars[w]],
             ma={str(k): M[k][w] for k in ma}, vma=[round(x) if x else None for x in vm[w]], steps=st, mk=mk, end=d[n][:10])
    return o


def pair_chart(A, B, date, names, said, levels):
    """獲利比價圖。A 是他看好的、B 是他說太貴的：{code, bars, eps:{季底: 單季 EPS}}。獲利要和他說的方向一致才畫。回傳 (圖, 不畫的原因)"""
    day = dt.date.fromisoformat(date)
    na, nb = names[A["code"]], names[B["code"]]

    def total(e):                                               # 今年累計到最近一次已公布的季報（季底後 45 天）
        q = [k for k in sorted(e) if dt.date.fromisoformat(k) + dt.timedelta(days=45) <= day]
        q = [k for k in q if k[:4] == q[-1][:4]] if q else []
        return (round(sum(e[k] for k in q), 2), len(q), q[-1][:4]) if q else (None, 0, "")
    (ea, qa, ya), (eb, qb, yb) = total(A["eps"]), total(B["eps"])
    if not ea or not eb or qa != qb or ya != yb:
        return None, "財報資料不齊"
    span = {1: "第一季", 2: "上半年", 3: "前三季", 4: "%s 全年" % ya}[qa]
    fact = "財報%s EPS 是%s %.1f 元、%s %.1f 元" % (span, na, ea, nb, eb)
    if ea <= eb:
        return None, "他也拿%s和%s來比，但%s，看好的這檔賺得比較少，和「獲利較高」不符，這組不當範例。" % (na, nb, fact)
    if said and not all(abs(said[x["code"]] - y) < 1 for x, y in ((A, ea), (B, eb))):
        return None, "他說的 EPS 和財報對不上（%s），這組不當範例。" % fact
    ka, kb = ({b[0]: b for b in x["bars"] if b[0] <= date} for x in (A, B))
    ds = sorted(set(ka) & set(kb))
    if len(ds) < 40 or ds[-1] < date:
        return None, "股價沒有到當天"
    # 他說的價位落在哪一天：最高或最低剛好是那個價位，取最近一次
    hit = []
    for p in levels:
        c = [d for d in ds if any(abs(y / p - 1) < .002 for y in kb[d][2:4])]
        if c:
            hit.append((c[-1], p, "最高" if abs(kb[c[-1]][2] / p - 1) < .002 else "最低"))
    n = len(ds) - 1
    hot = max((h for h in hit if h[2] == "最高" and h[0] < ds[-5]), key=lambda h: h[1], default=None)
    ref = hot[0] if hot else max(ds[-90:-5], key=lambda d: kb[d][4] / ka[d][4])
    if kb[ref][4] <= ka[ref][4]:
        return None, "%s的股價沒有比%s高過" % (nb, na)
    ds = ds[max(0, min(ds.index(ref) - 15, n - 59)):]
    i, n = ds.index(ref), len(ds) - 1
    ca, cb = [ka[d][4] for d in ds], [kb[d][4] for d in ds]
    low = next((h for h in hit if h[2] == "最低" and h[0] == ds[n]), None)
    st = ["他說%s EPS：%s %s 元、%s %s 元。財報是 %.1f 元、%.1f 元，相符。" % (span, na, fmt(said[A["code"]]), nb, fmt(said[B["code"]]), ea, eb) if said else
          "他沒有說 EPS 數字，%s。" % fact,
          "%s %s %s收 %s 元，%s 收 %s 元。%s 賺得比較少，股價卻高出 %d%%。" % (MD(ref), nb, "最高 %s 元（他說的高檔），" % fmt(hot[1]) if hot else "", fmt(cb[i]), na, fmt(ca[i]), nb, round((cb[i] / ca[i] - 1) * 100)),
          "%s %s %s收 %s 元，%s 收 %s 元，%s。" % (MD(ds[n]), nb, "最低 %s 元（他說的低點），" % fmt(low[1]) if low else "", fmt(cb[n]), na, fmt(ca[n]),
                                               "已經反過來，賺得多的比較貴" if ca[n] > cb[n] else "還沒反過來"),
          "每賺 1 元的股價：%s %s %.0f 元、%s %.0f 元；%s %s %.0f 元、%s %.0f 元。數字越大代表越貴。" % (MD(ref), nb, cb[i] / eb, na, ca[i] / ea, MD(ds[n]), nb, cb[n] / eb, na, ca[n] / ea)]
    return {"pair": {"eps": [ea, eb], "said": [said.get(A["code"]), said.get(B["code"])] if said else [], "span": span, "px": [h[1] for h in hit]}, "fx": "pair", "ver": VER, "tf": "D", "key": "pair", "look": [],
            "name": "%s 和 %s" % (na, nb), "t": ds, "L": [[na, ca], [nb, cb]], "mk": [[i, 1, 2], [n, 1, 3]], "steps": st, "end": ds[n],
            "src2": "EPS：各公司財報（公開資訊觀測站，FinMind 整理）"}, ""


def index_hours(data, get, days, log, budget=45):
    """大盤 60 分 K：用證交所官方每 5 秒指數與成交量合成，每天只抓一次，永久保存在 data/h60.json。"""
    path = os.path.join(data, "h60.json")
    try:
        with open(path, encoding="utf-8") as f:
            db = json.load(f)
    except (OSError, ValueError):
        db = {}
    todo, fails = [x for x in days if x not in db][::-1][:budget], 0
    for day in todo:
        try:
            j = json.loads(get("https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_INDEX?date=%s&response=json" % day.replace("-", "")))
            col = next(i for i, x in enumerate(j["fields"]) if "發行量加權" in x)
            px = [(r[0], float(r[col].replace(",", ""))) for r in j["data"] if r[0] > "09:00:00"]
            time.sleep(3)
            j = json.loads(get("https://www.twse.com.tw/rwd/zh/afterTrading/MI_5MINS?date=%s&response=json" % day.replace("-", "")))
            col = next(i for i, x in enumerate(j["fields"]) if "累積成交數量" in x)
            vol = [(r[0], float(r[col].replace(",", ""))) for r in j["data"]]
            time.sleep(3)
            out, base = [], 0
            for h in range(9, 14):
                p = [y for t, y in px if int(t[:2]) == h or h == 13 and int(t[:2]) > 13]
                v = max([y for t, y in vol if int(t[:2]) <= h or h == 13] or [base])
                if p:
                    out.append(["%s %02d:00" % (day, h), p[0], max(p), min(p), p[-1], max(int((v - base) * 1000), 1)])      # 原單位為張
                base = v
            if len(out) == 5:
                db[day] = out
            fails = 0
        except Exception as e:
            fails += 1
            log("大盤 60 分 K", day, "失敗：", repr(e)[:120])
            if fails >= 3:
                break
            time.sleep(5)
    if todo:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(dict(sorted(db.items())), f, separators=(",", ":"))
        os.replace(path + ".tmp", path)
        log("大盤 60 分 K 已有", len(db), "天")
    return db


def update(videos, data, names, fetch, log, limit=40, get=None, hfetch=None, more=None):
    """fetch(code) 回傳日 K；data 是資料夾。已完成且資料到當天的不重做。"""
    cache = {}

    def hours(date):
        ds = [b[0] for b in bars("TAIEX", date) if b[0] <= date][-64:]      # 200 均線加上圖的寬度
        if "h60" not in cache or set(ds) - set(cache["h60"]) - cache["asked"]:
            cache["h60"] = index_hours(data, get, ds, log)
            cache["asked"] = cache.get("asked", set()) | set(ds)
        db = cache["h60"]
        ok = [x for x in ds if x in db]
        gap = next((i for i in range(len(ds), 0, -1) if ds[i - 1] not in db), 0)      # 只用連續不缺日的部分
        return [b for x in ds[gap:] if x in ok for b in db[x]]

    def stock_hours(code):
        """個股 60 分 K；同一檔一次執行只抓一次，連續失敗三檔就不再試"""
        if (code, "h") not in cache:
            cache[code, "h"] = []
            if cache.get("hfails", 0) < 3:
                try:
                    cache[code, "h"] = hfetch(code)
                    log("教學線圖", code, "60 分 K", len(cache[code, "h"]), "根")
                except Exception as e:
                    cache["hfails"] = cache.get("hfails", 0) + 1
                    log("教學線圖", code, "60 分 K 讀取失敗：", type(e).__name__, getattr(e, "code", ""))      # 不印網址
        return cache[code, "h"]

    def bars(code, date, days=560):
        if days > 560 and (code, days) not in cache:
            cache[code, days] = True
            try:
                b = [x for x in fetch(code, days) if x[5] > 0]
                if len(b) > len(cache.get(code) or []):
                    cache[code] = b
                    cache[code, "net"] = True
            except Exception as e:
                log("教學線圖", code, "長期股價讀取失敗：", e)
        if code not in cache:
            try:
                with open(os.path.join(data, "k", code + ".json"), encoding="utf-8") as f:
                    cache[code] = [b for b in json.load(f)["d"] if b[5] > 0]
            except (OSError, ValueError, KeyError):
                cache[code] = []
            cache[code, "net"] = False
        if (not cache[code] or cache[code][-1][0] < date) and not cache[code, "net"] and cache.get("fails", 0) < 6:
            cache[code, "net"] = True
            try:
                b = [x for x in fetch(code) if x[5] > 0]
                if b and (not cache[code] or b[-1][0] >= cache[code][-1][0]):
                    cache[code] = b
            except Exception as e:
                cache["fails"] = cache.get("fails", 0) + 1
                log("教學線圖", code, "股價讀取失敗：", e)
        return cache[code]

    def extra_for(t, l, code):
        """(畫法, 額外資料)：大戶、投信、融資這些股價圖看不到的，另外抓官方資料"""
        text = l["title"] + "。" + "。".join(l["points"])
        kind = "hold" if t[0] == "inst" and re.search(r"大戶|\d+ ?張以上", text) else "margin" if t[0] == "margin" else \
            "trust" if t[0] in ("dump", "inst") and re.search(r"投信|ETF", text) else "inst" if t[0] in ("dump", "inst") and re.search(r"法人|外資", text) else None
        if not kind:
            return t[3], None, ()
        src = "inst" if kind == "trust" else kind
        if (src, code) not in cache:
            try:
                cache[src, code] = more(src, code) if more else {}
            except Exception as e:
                cache[src, code] = {}
                log("教學線圖", code, src, "資料讀取失敗：", repr(e)[:120])
        return kind if kind in ("hold", "margin") else t[3], cache[src, code], ("TRUST",) if kind == "trust" else ()

    os.makedirs(os.path.join(data, "lk"), exist_ok=True)
    today, hidden, total, shown = dt.date.today(), [], 0, 0
    try:                                                      # 上次文字核對不符的：{影片|標題: [代號]}
        with open(os.path.join(data, "check.json"), encoding="utf-8") as f:
            no = json.load(f).get("rej", {})
    except (OSError, ValueError, KeyError):
        no = {}
    for v in videos[:limit]:
        if v["source"] != "ai" or not v.get("lessons"):
            continue
        path = os.path.join(data, "lk", v["id"] + ".json")
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = {}
        new = {}
        fresh = (today - dt.date.fromisoformat(v["date"])).days <= 5
        for l in v["lessons"]:
            try:
                t, cands = chartcheck.candidates(l, v, timeframe)
                x, why = old.get(l["title"]), []
                if x and x.get("ver") == VER and x.get("rv", 0) == RV.get(t[0], 0) and x.get("chk") and (x["end"] >= v["date"] or not fresh) and any(x["code"] == c[0] for c in cands) and x["code"] not in no.get(v["id"] + "|" + l["title"], []):
                    new[l["title"]] = x                       # 已核對通過
                    continue
                for code, src, said in cands:
                    if code in no.get(v["id"] + "|" + l["title"], []):
                        why.append("%s 文字核對不符" % code)
                        continue
                    if t[0] == "pair":
                        a, b, _, eps = next(p for p in chartcheck.pairs(l, v) if p[0] + "/" + p[1] == code)
                        for c in (a, b):
                            if ("eps", c) not in cache:
                                try:
                                    cache["eps", c] = more("eps", c) if more else {}
                                except Exception as e:
                                    cache["eps", c] = {}
                                    log("教學線圖", c, "財報讀取失敗：", repr(e)[:120])
                        lv = [float(m.group(1).replace(",", "")) for s in v["stocks"] if s["code"] == b for y in s.get("levels") or [] for m in [re.match(r"\s*(\d[\d,]*(?:\.\d+)?) ?元", str(y))] if m]
                        x, r = pair_chart(*({"code": c, "bars": bars(c, v["date"]), "eps": cache["eps", c]} for c in (a, b)), v["date"], {c: names.get(c, c).strip("*") for c in (a, b)}, eps, lv)
                        if x and chartcheck.audit(x):
                            x, r = None, "數字對不上：" + chartcheck.audit(x)[0]
                        if not x:
                            why.append(r)
                            continue
                        x.update(want="D", code=code, src=src, said=said, chk=1, topic="pair", rv=RV["pair"])
                        if any("不當範例" in w for w in why):
                            x["no"] = "".join(w for w in why if "不當範例" in w)
                        new[l["title"]] = x
                        break
                    want, look = timeframe(l, said), looks(l, said)
                    title = "加權指數" if code == "TAIEX" else "%s %s" % (names.get(code, code).strip("*"), code)
                    q = (hours(v["date"]) if code == "TAIEX" else stock_hours(code) if hfetch else []) if want == "h" else bars(code, v["date"], {"W": 1000, "M": 2700}.get(want, 560))
                    kind, ex, flag = extra_for(t, l, code)
                    lv = his_price(next((s for s in v["stocks"] if s["code"] == code), None), said) if t[3] == "price" else None
                    x = chart(kind, q, v["date"], title, code == "TAIEX", said, want, tuple(look) + flag, lv, ex) if q else None
                    if not x:
                        why.append("%s %s" % (code, "他沒有說買進價位" if t[3] == "price" and not lv else "畫不出這個型態或沒有資料"))
                        continue
                    if x["end"] < v["date"] and not fresh:
                        why.append("%s 股價沒有到當天" % code)
                        continue
                    ok, r = chartcheck.verify(t, x, l, want)
                    if ok:
                        x.update(want=want, code=code, src=src, said=said, chk=1, topic=t[0], **({"rv": RV[t[0]]} if t[0] in RV else {}))
                        new[l["title"]] = x
                        break
                    why.append("%s %s" % (code, r))
                if l["title"] not in new:
                    hidden.append([v["date"], l["title"], "；".join(why) or ("這類教學不適合用股價線圖說明" if t and t[0] == "skip" else "當天談到的股票，沒有一檔的說明和這個觀念相符" if t else "判斷不出在講什麼觀念")])
            except Exception as e:
                log("教學線圖", v["date"], l.get("title"), "失敗：", repr(e))
                hidden.append([v["date"], l["title"], "執行失敗 " + type(e).__name__])
        total += len(v["lessons"])
        shown += len(new)
        if new != old:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(new, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(path + ".tmp", path)
            log("教學線圖", v["date"], len(new), "/", len(v["lessons"]))
    log("教學線圖核對：%d 則教學，%d 張通過，%d 則不放圖" % (total, shown, len(hidden)))
    for h in hidden:
        log("  不放圖：", h[0], h[1], "｜", h[2])
    path = os.path.join(data, "check.json")
    try:
        with open(path, encoding="utf-8") as f:
            res = json.load(f)
    except (OSError, ValueError):
        res = {}
    res.update(run=dt.datetime.now().isoformat(timespec="minutes"), total=total, ok=shown, hidden=hidden)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(path + ".tmp", path)
