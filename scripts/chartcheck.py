#!/usr/bin/env python3
"""教學線圖自動核對（不需要人工，也不經過 Claude）

每則教學先判斷「他在講什麼」(TOPICS)，再逐一試他當天談到的股票，畫出來的事實必須和他說的一致才採用：
  1. 股票：他當天真的談到，而且對這檔的說明有提到同一個觀念；看法方向不能相反（買點不配他保守的股票）
  2. 週期：他講 60 分 K 就一定要用 60 分 K
  3. 事實：用股價算出來的型態和教學內容相符（例如講底部爆量，爆量位置必須真的在低檔）
  4. 數字：說明文字裡的日期和價位，逐一和 K 棒比對
全部不過就不放圖，不拿不相干的圖來湊。
"""
import re

BUY, SELL, ANY = "buy", "sell", "any"


def pos(o):
    b = o["b"]
    lo, hi = min(x[3] for x in b), max(x[2] for x in b)
    return (b[-1][4] - lo) / max(hi - lo, 1e-9)


def ma(o, k, i=-1):
    a = o["ma"].get(str(k))
    return a[i] if a else None


def above(o, k, tol=0.0):
    m = ma(o, k)
    return m is not None and o["b"][-1][4] >= m * (1 - tol)


def below(o, k):
    m = ma(o, k)
    return m is not None and o["b"][-1][4] < m


def cross_up(o, k, days):
    a, b = o["ma"].get(str(k)), o["b"]
    return bool(a) and any(a[i] is not None and a[i - 1] is not None and b[i][4] >= a[i] and b[i - 1][4] < a[i - 1] for i in range(len(b) - days, len(b)))


def lost(o, k):
    """目前在均線下，而且曾經從上面跌下來，均線往下"""
    a, b = o["ma"].get(str(k)), o["b"]
    if not a or a[-1] is None or a[-6] is None:
        return False
    return b[-1][4] < a[-1] * 1.03 and a[-1] < a[-6] and any(a[i] is not None and b[i][4] > a[i] for i in range(len(b)))


def dry(o):
    return sum(1 for x, v in zip(o["b"][-10:], o["vma"][-10:]) if v and x[5] < v) >= 5


def burst(o, low):
    i = (o.get("hot") or [None])[0]
    if i is None:
        return False
    b = o["b"][:i + 1]
    lo, hi = min(x[3] for x in b), max(x[2] for x in b)
    p = (o["b"][i][4] - lo) / max(hi - lo, 1e-9)
    q = (o["b"][i][2] - lo) / max(hi - lo, 1e-9)
    whole = (o["b"][i][4] - min(x[3] for x in o["b"])) / max(max(x[2] for x in o["b"]) - min(x[3] for x in o["b"]), 1e-9)
    return whole < 0.5 and p < 0.6 if low else q > 0.8


def squeezed(o):
    ks = [a for a in o["ma"].values()]
    return len(ks) >= 3 and any(None not in v and max(v) / min(v) < 1.035 for v in zip(*ks))


def cost_gap(o):
    m = ma(o, 61)
    return None if m is None else o["b"][-1][4] / m - 1


def fell(o, r, days=999):
    b = o["b"]
    j = max(range(len(b)), key=lambda i: b[i][2])
    return 1 - b[-1][4] / b[j][2] >= r and len(b) - 1 - j <= days


def held(o, days=5):
    b = o["b"]
    j = min(range(len(b)), key=lambda i: b[i][3])
    return len(b) - 1 - j >= days


# 名稱, 教學要出現的詞, 個股說明要出現的詞, 畫法, 方向, 可否用大盤, 核對, 沒通過時的說明
TOPICS = [
    ("pair", r"比價", r"比價|獲利|EPS", "pair", ANY, 0, lambda o, t: o.get("fx") == "pair", "財報獲利和他說的不符"),
    ("skip", r"詐|配息|金控|理財群組|央行", None, None, ANY, 0, None, ""),
    ("hs", r"頭肩底", r"頭肩底|右肩", "hs", BUY, 0, lambda o, t: o.get("fx") == "hs", "找不到左肩、頭部、右肩"),
    ("nodiv", r"(未|沒).{0,4}(頂|高檔)背離|K ?線賣股", r"背離", "divh", BUY, 0, lambda o, t: o.get("fx") == "nodiv", "創新高但指標沒跟上，和「沒有頂背離」相反"),
    ("divh", r"頂背離|高檔背離", r"(頂|高檔)背離", "divh", SELL, 1, lambda o, t: o.get("fx") == "divh", "看不到高檔背離"),
    ("divl", r"背離", r"背離|未破底|沒破底", "div", ANY, 1, lambda o, t: any("二度低檔背離" in s or "就是低檔背離" in s and not re.search(r"二度|兩次", t) for s in o["steps"]), "看不到低檔背離，或沒有連續兩次"),
    ("wall", r"一個買點", None, "ma", ANY, 2, lambda o, t: below(o, 60), "已經站上季線，不是壓力"),
    ("gap", r"缺口|跳空", r"缺口|跳空", "gap", ANY, 1, lambda o, t: bool(o.get("zn")), "圖上沒有缺口"),
    ("vtop", r"高檔.{0,6}爆|頭部.{0,4}大量|頭部爆量", r"高檔.{0,10}(爆|大量|巨量)|爆.{0,4}巨量|頭部|高檔量|爆.{0,3}量", "vtop", SELL, 0, lambda o, t: burst(o, False), "爆量位置不在高檔"),
    ("vlow", r"底部.{0,4}爆|低檔.{0,4}爆量", r"(底部|低檔).{0,10}(爆|大量|放量|量)", "vlow", BUY, 0, lambda o, t: burst(o, True), "爆量位置不在低檔"),
    ("back", r"(突破|過|站上)季線.{0,8}(回測|量縮|再攻|支撐)", r"季線", "back", BUY, 0, lambda o, t: cross_up(o, 60, 30) and above(o, 60, 0.03), "沒有站上季線後回測守住"),
    ("break", r"跌?破季線|葛蘭碧.{0,8}季線應用|季線.{0,6}(壓力|阻力)", r"跌破季線|破季線|季線.{0,8}(壓力|受阻|阻力|反壓|下彎|減碼|賣)|反彈.{0,8}季線", "break60", SELL, 0, lambda o, t: lost(o, 60) and (o.get("fx") == "rebound" or "反彈" not in t and "彈回" not in t), "沒有反彈到季線又站不上去的位置"),
    ("m123", r"1-?2-?3|半年線.{0,12}年線", r"1-?2-?3|站上.{0,6}(季線|半年線)|突破.{0,6}季線|過季線|均線", "squeeze", BUY, 0, lambda o, t: above(o, 60), "還沒站上季線"),
    ("squeeze", r"糾結|三線合一", r"糾結|三線合一|均線.{0,4}(合一|收斂)", "ma", BUY, 0, lambda o, t: squeezed(o), "三條均線沒有糾結"),
    ("catchup", r"補漲", r"補漲|(未|還沒|尚未).{0,4}(過|站上|突破).{0,3}季線|季線", "ma", BUY, 0, lambda o, t: below(o, 60), "已經站上季線，不是補漲股"),
    ("bias", r"乖離|收斂|葛蘭碧", r"乖離|離季線|往季線|回歸季線|回測季線|葛蘭碧|季線", "bias", ANY, 0, lambda o, t: ma(o, 60) and abs(o["b"][-1][4] / ma(o, 60) - 1) >= .05, "離季線不遠，看不出乖離"),
    ("cost", r"成本|國安基金|官股", r"成本|均價|國安|官股|護盤", "price", BUY, 0, lambda o, t: o.get("fx") == "price", "沒有跌到他說的價位附近"),
    ("shrink", r"量縮洗盤", None, "volume", ANY, 2, lambda o, t: dry(o) and ("前高" not in t or max(b[2] for b in o["b"][-15:]) > max(b[2] for b in o["b"][:-15])), "大盤沒有突破前高，或近 10 天沒有量縮"),
    ("thin", r"低量|成交量過小|成交量太小", r"成交量.{0,8}(小|少|低|不足)|低量|量太少|無量", "thin", ANY, 0, lambda o, t: sorted(x[5] for x in o["b"][-20:])[10] < 1.5e6, "成交量不算少"),
    ("margin", r"融資|融券", None, "margin", ANY, 2, lambda o, t: o.get("fx") == "margin", "融資沒有明顯減少"),
    ("market", r"止跌|底部確認|底部訊號|上攻|月均量|量能", None, "volume", ANY, 2, lambda o, t: dry(o) or fell(o, .1), "和大盤走勢不符"),
    ("light", r"低套牢|套牢(賣壓)?(少|輕)", r"套牢.{0,8}(少|輕|極少)|(沒有|無).{0,6}套牢|籌碼.{0,6}(乾淨|極少)", "chips", ANY, 0, lambda o, t: (cost_gap(o) or 0) > 0, "套牢的人不少"),
    ("inst", r"大戶.{0,6}籌碼|法人籌碼|法人連", r"買超|連續買|連買|持股比例|大戶", "chips", BUY, 0, lambda o, t: o.get("fx") in ("hold+", "buy"), "大戶或法人沒有增加持股"),
    ("dump", r"棄守|棄保|結帳|倒貨|換股|凌亂|汰弱|套牢|ETF", r"(?:法人|投信|外資|ETF|主力).{0,14}(?:賣|砍|出清|倒|拋|減碼|減持)|倒貨|拋售|結帳|凌亂|棄守|套牢", "chips", SELL, 0, lambda o, t: (cost_gap(o) or 0) < 0 and o.get("fx") != "buy", "股價在平均成本之上，或投信、法人其實在買"),
    ("lastfall", r"補跌", r"補跌", "top", SELL, 0, lambda o, t: fell(o, .04), "還沒從高點拉回"),
    ("hot", r"熱門|追高|過熱", r"熱門|追高|過熱|追買|炒作|套牢", "top", SELL, 0, lambda o, t: fell(o, .15), "沒有從高點明顯下跌"),
    ("wmacd", r"(吃貨|打底).{0,4}型態", r"MACD|[周週] ?K ?線?指標|柱狀", "macd", BUY, 0, lambda o, t: o["macd"][-1][0] - o["macd"][-1][1] > o["macd"][-2][0] - o["macd"][-2][1], "柱狀體還沒縮短"),
    ("support", r"歷史支撐", r"起漲|歷史|支撐", "base", ANY, 0, lambda o, t: pos(o) < .35, "股價不在低檔支撐區"),
    ("low", r"利空|低位階|位階|起漲點|打底|底部", r"利空|低位階|位階.{0,3}低|起漲點|歷史.{0,4}(支撐|低)|打底|築底|低檔|基期", "base", ANY, 0, lambda o, t: pos(o) < .5 and held(o, 3), "股價不在低檔，或還在破底"),
]


def topic(lesson):
    """先看標題，標題看不出來才看內容"""
    text = lesson["title"] + "。" + "。".join(lesson["points"])
    if re.search(r"融資.{0,12}(減|退)|融券.{0,6}增", text):      # 重點在融資融券，成交量看不出來
        return next(t for t in TOPICS if t[0] == "margin")
    for src in (lesson["title"], text):
        for t in TOPICS:
            if re.search(t[1], src):
                if t[0] == "divl" and re.search(r"(未|沒).{0,4}(頂|高檔)背離", text):
                    continue
                return t
    return None


def audit(o, bars=None):
    """說明文字裡「M/D … 價位」逐一和 K 棒、均線、標示線比對。回傳對不上的句子"""
    bad = []
    if o.get("cmp"):                                          # 比較圖：漲跌 % 逐一和每條線比對
        ok = [w for _, a in o["L"] for x in [[y for y in a if y is not None]] if x for w in (x[-1], 100 - (100 + x[-1]) / (100 + max(x)) * 100)]
        return [s for s in o["steps"] if any(not any(abs(abs(float(n)) - abs(w)) < 1.01 for w in ok) for n in re.findall(r"(\d+(?:\.\d+)?)%", s))]
    if o.get("pair"):                                         # 獲利比價：每個數字都要是財報、他說的，或當天的股價
        ok = [x for _, a in o["L"] for x in a] + o["pair"]["px"]
        for s in o["steps"]:
            e = "EPS" in s
            for x in re.findall(r"(\d[\d,]*(?:\.\d+)?) 元", s):
                x = float(x.replace(",", ""))
                if "每賺 1 元" not in s and not any(abs(x - y) <= (.051 if e else .5) for y in (o["pair"]["eps"] + o["pair"]["said"] if e else ok) if y is not None):
                    bad.append(s)
                    break
        return bad
    if not o.get("b"):
        return bad
    by = {}
    for i, b in enumerate(o["b"]):
        k = "%d/%d" % (int(b[0][5:7]), int(b[0][8:10]))
        by.setdefault(k, []).append(i)
    if o.get("ex"):                                           # 投信買賣超、大戶持股、融資：說明的數字要和下方那格一致
        v = [x for x in o["ex"]["d"] if x is not None]
        for s in o["steps"]:
            if o["ex"]["k"] == "bar" and re.search(r"合計(買|賣)超", s):
                m = re.search(r"合計(買|賣)超 ([\d,]+) 張", s)
                if (1 if m.group(1) == "買" else -1) * int(m.group(2).replace(",", "")) != sum(v[-10:]):
                    bad.append(s)
            for x in re.findall(r"的 ([\d,.]+) ?(?:%|億元)", s) if o["ex"]["k"] == "line" and re.search(r"大戶|融資餘額", s) else ():
                if not any(abs(float(x.replace(",", "")) - y) < (.06 if o["ex"]["u"] == "%" else .6) for y in v):
                    bad.append(s)
    lines = [l[0] for l in o.get("ln", [])] + [x for z in o.get("zn", []) for x in z[2:4]]
    B, seen = o["b"], None                                    # seen：上一個提到的日期
    mas = [a for a in o.get("ma", {}).values()]
    for s in o["steps"]:
        marks = [(m.start(), by[m.group(1)]) for m in re.finditer(r"(?<!\d)(\d{1,2}/\d{1,2})(?!\d)", s) if m.group(1) in by]
        prev = 0
        for m in re.finditer(r"(?<![\d./])(\d[\d,]*(?:\.\d+)?) ?(?:元|點|到 (?=\d))(?!鐘)", s):
            v = float(m.group(1).replace(",", ""))
            if v < 5:
                continue
            k = re.split(r"[，。；]", s[prev:m.start()])[-1]      # 這個數字前面的說明
            prev = m.end()
            tail = re.match(r"（(\d{1,2}/\d{1,2})", s[m.end():])
            own = by.get(tail.group(1)) if tail else next((d for q, d in reversed(marks) if q < m.start()), None)
            day = own or []
            hi, lo = [B[i][2] for i in day], [B[i][3] for i in day]
            near = [a[i] for a in mas for d in (day or [len(B) - 1]) for i in (d - 1, d) if i >= 0 and a[i] is not None]
            d0 = max(day) if day else seen
            kind = next((n for w, n in (("平均成本", "61"), ("季線", "60"), ("月線", "20"), ("35", "35"), ("半年線", "120"), ("年線", "240")) if w in k and n in o.get("ma", {})), None)
            if kind and not re.search(r"收", k):
                pool = [o["ma"][kind][i] for i in (day or [len(B) - 1]) if o["ma"][kind][i] is not None]
            elif re.search(r"平均成本|平均|季線|月線|年線|日線|均線", k) and not re.search(r"收", k):
                pool = near or lines
            elif not tail and d0 is not None and re.search(r"之後|後來|最後" if day else r"之後|後來|最後|再漲到|再跌到", k) and "那天" not in k:      # 必須是那天之後真正的最高或最低
                late = B[d0 + 1:]
                pool = [max(b[2] for b in late), min(b[3] for b in late), late[-1][4]] if late else []
            elif "那天" in k or re.search(r"沒有成交|前高|頸線|低點|最密集|向上跳空|向下跳空|缺口|高點|壓力|支撐|突破|跌破", k) and not re.search(r"收", k):
                pool = hi + lo + [B[i][4] for i in day] + lines + near + ([] if day and "那天" not in k else [y for b in B for y in b[2:5]])
            elif day and re.search(r"收", k):
                pool = [B[i][4] for i in day]
            elif day and re.search(r"最低|跌", k):
                pool = lo + [B[i][4] for i in day]
            elif day and re.search(r"最高|漲", k):
                pool = hi + [B[i][4] for i in day]
            elif day:
                pool = hi + lo + [y for i in day for y in (B[i][1], B[i][4])] + [y for i in day if i for y in B[i - 1][2:5]] + lines + near
            else:
                pool = [y for b in B for y in b[1:5]] + lines + near
            if not any(abs(v / y - 1) < .006 for y in pool if y):
                bad.append(s)
                break
        seen = max(max(d) for _, d in marks) if marks else seen
    return bad


def verify(t, o, lesson, want):
    """回傳 (是否通過, 原因)"""
    text = lesson["title"] + "。" + "。".join(lesson["points"])
    if t[0] in ("nodiv", "divh", "divl", "squeeze") and o.get("tf") != want:
        return False, "他講的是另一種週期"
    try:
        if not t[6](o, text):
            return False, t[7]
    except (IndexError, KeyError, TypeError, ZeroDivisionError) as e:
        return False, "資料不足 " + type(e).__name__
    bad = audit(o)
    return (False, "數字對不上：" + bad[0]) if bad else (True, "")


def pairs(lesson, video):
    """他拿哪兩檔比獲利和股價：[(看好的代號, 另一檔代號, 說明, {代號: 他說的 EPS})]，離這段教學最近的排前面"""
    st = {s["code"]: s for s in video["stocks"] if re.fullmatch(r"\d{4}", s["code"]) and not s.get("check")}
    nm = {c: s["name"].split("-")[0].strip("*") for c, s in st.items()}
    got = {}
    for c, s in st.items():
        for n in s.get("notes", []):
            if abs(n["t"] - lesson["t"]) > 420 or not re.search(r"獲利|EPS|比價|基本面", n["text"]):
                continue
            other = sorted((n["text"].find(nm[d]), d) for d in st if d != c and len(nm[d]) >= 2 and nm[d] in n["text"])
            for _, d in other[:1]:                            # 只取第一個拿來比的；後面提到的多半是舉例
                k = tuple(sorted((c, d)))
                g = got.setdefault(k, {"t": 9e9, "text": "", "eps": {}})
                m = re.search(r"EPS[^。]*", n["text"])
                if m:                                         # 「甲前三季EPS為48元，不及乙的56元」：依出現順序對應
                    who = sorted((n["text"].find(nm[x]), x) for x in k if nm[x] in n["text"])
                    num = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?) ?元", m.group(0))]
                    if len(who) == 2 and len(num) == 2:
                        g["eps"] = {who[0][1]: num[0], who[1][1]: num[1]}
                        g["text"] = n["text"]
                if abs(n["t"] - lesson["t"]) < g["t"]:
                    g["t"] = abs(n["t"] - lesson["t"])
                    g["text"] = g["text"] if g["eps"] else n["text"]
    rank = {"看好": 0, "觀察": 1, "教學舉例": 2, "保守": 3}
    out = []
    for (c, d), g in sorted(got.items(), key=lambda x: x[1]["t"]):
        a, b = sorted((c, d), key=lambda x: rank.get(st[x]["stance"], 2))
        if rank.get(st[a]["stance"], 2) != rank.get(st[b]["stance"], 2):
            out.append((a, b, g["text"], g["eps"]))
    return out[:4]


def candidates(lesson, video, timeframe):
    """依序列出可以試的股票：(代號, 來源, 他對這檔的說明)"""
    t = topic(lesson)
    if not t or t[0] == "skip":
        return t, []
    if t[0] == "pair":
        return t, [(a + "/" + b, "same", said) for a, b, said, _ in pairs(lesson, video)]
    text = lesson["title"] + "。" + "。".join(lesson["points"])
    if t[5] == 2:
        return t, [("TAIEX", "index", "")]
    tf, out = timeframe(lesson), []
    ok = lambda s: re.fullmatch(r"\d{4}", s["code"]) and not s.get("check") and not (t[4] == BUY and s["stance"] == "保守") and not (t[4] == SELL and s["stance"] == "看好")
    notes = [(s, n) for s in video["stocks"] if ok(s) for n in s.get("notes", [])]
    if lesson.get("code") == "TAIEX" and t[5]:
        out.append((99, "TAIEX", "index", ""))
    for s in video["stocks"]:
        if not ok(s):
            continue
        ns = sorted((abs(n["t"] - lesson["t"]), n["text"]) for n in s.get("notes", []))
        if s["code"] == str(lesson.get("code") or ""):
            out.append((90, s["code"], "screen", ns[0][1] if ns else ""))
        elif len(s["name"]) >= 2 and s["name"] not in ("大量", "正文", "世界", "全新", "精華", "統一") and s["name"].split("-")[0] in text:
            out.append((80 - (ns[0][0] / 3600 if ns else 9), s["code"], "screen", ns[0][1] if ns else ""))
    for s, n in notes:
        m = len(re.findall(t[2], n["text"]))
        if not m:
            continue
        g = abs(n["t"] - lesson["t"])
        same = tf == "D" or timeframe({"title": "", "points": []}, n["text"]) == tf
        out.append(((8 if g <= 60 else 5 if g <= 180 else 2 if g <= 600 else 0) + min(m, 2) + (3 if same and tf != "D" else 0) - g / 3600, s["code"], "same" if g <= 180 else "day", n["text"]))
    if t[5] and re.search(r"大盤|指數|台股|加權", text) and not any(c == "TAIEX" for _, c, _, _ in out):
        out.append((50 if not re.search(r"個股|股票|股價(?!或)", lesson["title"]) else 1, "TAIEX", "index", ""))
    seen, res = set(), []
    for _, c, src, said in sorted(out, key=lambda x: -x[0]):
        if c not in seen:
            seen.add(c)
            res.append((c, src, said))
    return t, res[:6]
