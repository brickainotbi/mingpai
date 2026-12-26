#!/usr/bin/env python3
"""教學筆記整頁核對（不需要人工，也不經過 Claude）

  1. 歷史範例圖：圖種必須和卡片觀念相符，圖解裡的日期、價位必須和圖上的 K 棒一致，不符就不顯示
  2. 每則教學：用 Gemini 免費額度讀文字，核對「線圖說明」「卡片寫的做法」有沒有和他說的相反
     額度用完就以規則核對為準，下一次更新再補；查過的不重複查
結果寫在 data/check.json，網頁只顯示通過的。
"""
import json
import os
import re

import chartcheck

# 歷史範例圖：可以配的觀念（卡片標題＋看到什麼＋怎麼做），圖解裡一定要出現的事實
PICS = {
    "divergence_low": (r"低檔.{0,4}背離|二度.{0,3}背離|底背離", r"創新低.*黃線的低點反而比較高"),
    "divergence_twice": (r"二度.{0,5}背離", r"第一次背離.*第二次背離"),
    "divergence_high": (r"續抱|高檔背離|頂背離|K ?線賣股", r"創新高.*黃線的高點變低"),
    "ma_resist": (r"破季線", r"跌破季線.*反彈.*站不上去"),
    "ma_support": (r"過季線.*(回測|量縮|拉回)|季線.{0,4}支撐|季線分水嶺", r"季線.*附近止跌"),
    "hold": (r"續抱", r"35 日線"),
    "guard": (r"防守線|35 ?日", r"跌破 35 日線.*站不回去"),
    "bias": (r"乖離|離季線|收斂", r"高出 \d+%.*往季線靠近"),
    "ma_deduct": (r"扣抵", r"扣抵值"),
    "ma_cross": (r"糾結|三線合一", r"均線糾結"),
    "gap": (r"缺口", r"缺口.*補完"),
    "breakout": (r"(突破|洗盤).*量縮|量縮.*突破", r"前高.*突破.*守住前高"),
    "volume_high": (r"(底部|低檔).{0,4}爆", r"跌了一大段後.*爆量.*沒有跌破"),
    "volume_top": (r"高檔.{0,4}爆|頭部.{0,4}大量", r"漲了一大段後.*爆出"),
    "head_top": (r"頭部", r"頭部形成"),
    "volume_pull": (r"拉高", r"拉到.*量大不漲"),
    "volume_low": (r"止跌|月均量|量能|成交量", r"月均量.*量縮"),
    "two_wall": (r"兩道壓力|一個買點", r"第一道壓力.*第二道"),
    "double_bottom": (r"打底", r"第一隻腳.*底部完成"),
    "bad_news": (r"利空|位階|起漲", r"壞消息.*跌不下去"),
    "cost": (r"成本", r"平均成本"),
    "chips": (r"套牢", r"套牢"),
    "hot": (r"熱門|過熱", r"風險最大"),
    "thin": (r"成交量太小|成交量過小|低量", r"只成交約"),
    "three_ma": (r"1-?2-?3|年線", r"第一關.*第二關.*第三關"),
    "last_fall": (r"補跌", r"最後"),
    "five": (r"汰弱|換股|五大|倒貨", r"跌得比大盤多"),
    "dump": (r"投信|結帳|換股|棄", r"被法人換掉"),
    "inst": (r"法人連|大戶", r"大盤跌它不跌"),
    "tsmc": (r"台積電供應鏈", r"台積電"),
    "bank": (r"金控", r"金控"),
}
FOR = {"divh": "divergence_high", "nodiv": "divergence_high", "divl": "divergence_low", "wall": "two_wall", "gap": "gap", "vtop": "volume_top",
       "vlow": "volume_high", "back": "ma_support", "break": "ma_resist", "m123": "three_ma", "squeeze": "ma_cross", "bias": "bias", "cost": "cost",
       "shrink": "breakout", "thin": "thin", "market": "volume_low", "light": "chips", "inst": "inst", "dump": "dump", "lastfall": "last_fall",
       "hot": "hot", "wmacd": "double_bottom", "low": "bad_news", "support": "bad_news"}
NOTE = {
    "沒轉弱就續抱": "這是「相反」的例子：出現高檔背離、該賣的樣子。沒出現這種情形就是還沒轉弱。",
    "低檔二度背離": "",
    "過季線後量縮回測": "這張只示範拉回守住季線，成交量有沒有縮要另外看。",
    "低於大戶成本": "這張歷史圖用的是全市場平均成本。官股成本以他說的價位為準，看上面的線圖。",
}


# 對不上固定卡片的教學，歸到觀念最接近的那張，標「另一種說法」
NEAR = {"hs": "頭肩底", "nodiv": "沒轉弱就續抱", "divh": "沒轉弱就續抱", "divl": "低檔二度背離", "wall": "先看買點和兩道壓力", "gap": "缺口補完再看", "vtop": "高檔爆大量",
        "vlow": "底部爆量", "back": "過季線後量縮回測", "break": "跌破季線的反彈", "m123": "1-2-3 操盤法", "squeeze": "均線糾結後再進場", "catchup": "同族群找補漲股",
        "bias": "用均線當防守線", "cost": "低於大戶成本", "shrink": "量縮洗盤先別慌", "thin": "成交量太小的不碰", "margin": "大盤止跌看三件事", "market": "大盤止跌看三件事",
        "light": "套牢的人越少越好", "inst": "法人連買、大戶增加", "dump": "年底投信換股", "lastfall": "強勢股也會補跌", "hot": "不追熱門股", "wmacd": "優先找剛打底完成的",
        "support": "利空不跌、位階夠低", "low": "利空不跌、位階夠低", "pair": "同族群比獲利和股價"}


def cards(html):
    """index.html 裡固定卡片：標題、看到什麼、怎麼做、圖、標題比對"""
    out = []
    for m in re.finditer(r"^ \['([^']*)','([^']*)','([^']*)','([^']*)','([^']*)',/(.*?)/[,\]]", html, re.M):
        out.append(m.groups())
    return out


def picture(i, text, cases):
    """回傳不能用的原因，空字串代表通過"""
    if i not in PICS or i not in cases:
        return "沒有這種圖"
    if not re.search(PICS[i][0], text):
        return "圖種和觀念不符"
    c = cases[i]
    if not re.search(PICS[i][1], "".join(c["steps"]), re.S):
        return "圖解沒有講到這個觀念"
    bad = chartcheck.audit(c)
    return "數字和圖對不上：" + bad[0] if bad else ""


def run(videos, data, html, ask, log, limit=8):
    """ask(prompt) 回傳 dict；額度用完時丟出例外"""
    path = os.path.join(data, "check.json")
    try:
        with open(path, encoding="utf-8") as f:
            res = json.load(f)
    except (OSError, ValueError):
        res = {}
    with open(os.path.join(data, "cases.json"), encoding="utf-8") as f:
        cases = json.load(f)
    tp, pics, nopic = cards(html), {}, []
    side = {l["title"]: "何時賣" if t[4] == chartcheck.SELL else "找買點" for v in videos for l in v.get("lessons") or [] for t in [chartcheck.topic(l)] if t and t[4] != chartcheck.ANY}
    if len(tp) < 20:
        raise ValueError("固定卡片只讀到 %d 張，index.html 格式可能改了" % len(tp))
    for g, t, a, b, i, r in tp:
        if i and i != "div":
            why = picture(i, t + "。" + a + "。" + b, cases)
            if why:
                nopic.append([t, i, why])
            else:
                pics[t] = [i, NOTE.get(t, "")]
        elif i:
            pics[t] = [i, ""]
    for v in videos:
        for l in v.get("lessons") or []:
            t = chartcheck.topic(l)
            i = FOR.get(t[0], "") if t else ""
            if t and t[0] == "divl" and re.search(r"二度", l["title"]):
                i = "divergence_twice"
            if t and t[0] == "skip":
                i = next((k for k, r in (("bank", r"金控"), ("div", r"配息"), ("volume_low", r"成交量")) if re.search(r, l["title"])), "")
                if i == "div":
                    pics[l["title"]] = [i, ""]
                    continue
            if l["title"] in pics or not i:
                continue
            why = picture(i, l["title"] + "。" + "。".join(l["points"]), cases)
            if not why:
                pics[l["title"]] = [i, NOTE["沒轉弱就續抱"] if t[0] == "nodiv" else ""]
    have = {c[1] for c in tp}
    near = {l["title"]: NEAR[t[0]] for v in videos for l in v.get("lessons") or [] for t in [chartcheck.topic(l)] if t and NEAR.get(t[0]) in have}
    log("歷史範例圖核對：%d 張通過，%d 張不顯示" % (len(pics), len(nopic)))
    for n in nopic:
        log("  不顯示：", " ".join(n))

    # 第二道：文字核對。done 記住查過的內容，內容有變才重查
    done, rej, n, asked = res.get("done", {}), res.get("rej", {}), 0, True
    for v in videos:
        if v.get("source") != "ai" or not v.get("lessons"):
            continue
        p = os.path.join(data, "lk", v["id"] + ".json")
        try:
            with open(p, encoding="utf-8") as f:
                lk = json.load(f)
        except (OSError, ValueError):
            lk = {}
        for l in v["lessons"]:
            x = lk.get(l["title"])
            c = next((c for c in tp if re.search(c[5].replace(r"\/", "/"), l["title"])), None)
            key = v["id"] + "|" + l["title"]
            sig = "%s|%s|%s" % (x["code"] if x else "", (x["end"] + (".%d" % x["rv"] if x.get("rv") else "")) if x else "", c[1] if c else "")
            if done.get(key, {}).get("sig") == sig or not (x or c):
                continue
            if not ask or not asked or n >= limit:
                continue
            q = ["你在核對股票教學網站的內容。只能依下面的文字判斷，不要用自己的看法。",
                 "線圖標示的價位若是他說的，就算相符；下方資料格（投信、大戶、融資）也是線圖的一部分。",
                 "【他說的教學】" + l["title"] + "：" + "；".join(l["points"])]
            if x:
                q.append("【線圖】" + x["name"] + ("（60 分 K）" if x["tf"] == "h" else "（週 K）" if x["tf"] == "W" else "（日 K）") + "；他對這檔的說明：" + (x.get("said") or "無") + "；圖上的事實：" + " ".join(x["steps"]))
            if c:
                q.append("【網站卡片】" + c[1] + "：" + c[2] + " → " + c[3])
            q.append("chart：線圖示範的觀念和買賣方向，有沒有和他說的教學明顯相反或無關？相符填 true，沒有線圖也填 true。"
                     "card：卡片的做法有沒有和他說的教學相反或講的是另一件事？相符填 true，沒有卡片也填 true。"
                     "只是說得比較簡短、或圖上股價後來沒照預期走，都算相符。why：不符時用 30 字內繁體中文說明，相符留空。")
            n += 1
            try:
                r = ask("\n".join(q))
                done[key] = {"sig": sig, "chart": bool(r["chart"]), "card": bool(r["card"]), "why": str(r.get("why") or "")[:60]}
                old = [] if r["chart"] and not x else rej.get(key, [])
                if x and not r["chart"] and x["code"] not in old:
                    old = old + [x["code"]]
                if old:
                    rej[key] = old                       # 查過不符的股票，之後不再拿來配這則
            except (KeyError, TypeError, ValueError) as e:
                log("文字核對回覆看不懂，下次再查：", l["title"], repr(e))
            except Exception as e:
                asked = False
                log("文字核對先停，下次再補：", repr(e)[:160])
    alive = {v["id"] + "|" + l["title"] for v in videos for l in v.get("lessons") or []}
    done = {k: d for k, d in done.items() if k in alive}
    bad = {k: d for k, d in done.items() if not (d["chart"] and d["card"])}
    log("文字核對：這次查 %d 則，累計 %d / %d 則，%d 則不符" % (n, len(done), len(alive), len(bad)))
    for k, d in bad.items():
        log("  不符：", k.split("|", 1)[1], "｜", "線圖" if not d["chart"] else "卡片", d["why"])
    res.update(near=near, pics=pics, side=side, nopic=nopic, done=done, rej={k: r for k, r in rej.items() if k in alive},
               nochart=[k for k, d in bad.items() if not d["chart"]], nocard=[k for k, d in bad.items() if not d["card"]])
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(path + ".tmp", path)
    return res
