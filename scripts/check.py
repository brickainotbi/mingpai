#!/usr/bin/env python3
"""資料保護與健康檢查
  python3 scripts/check.py protect  存檔前：和上一版比對，若有筆記遺失或檔案損壞就還原
  python3 scripts/check.py health   每天早上：有異常就讓執行失敗，GitHub 會寄信通知
"""
import datetime as dt
import glob
import json
import subprocess
import sys

TZ = dt.timezone(dt.timedelta(hours=8))


def git(*a):
    return subprocess.run(["git", *a], capture_output=True, text=True)


def notes(read, files):
    out = {}
    for f in files:
        for v in read(f):
            out[v["id"]] = max(out.get(v["id"], 0), len(v.get("stocks", [])) + len(v.get("highlights", [])) + len(v.get("lessons", [])))
    return out


def protect():
    def old(f):
        r = git("show", "HEAD:" + f)
        return json.loads(r.stdout) if r.returncode == 0 else []

    def new(f):
        with open(f, encoding="utf-8") as h:
            return json.load(h)
    listed = [f for f in git("ls-tree", "-r", "--name-only", "HEAD", "data/archive").stdout.split() if not f.endswith("index.json")]
    before = notes(old, ["data/videos.json"] + listed)
    try:
        for f in ("data/prices.json", "data/market.json", "data/themes.json"):
            new(f)
        after = notes(new, ["data/videos.json"] + [f for f in glob.glob("data/archive/*.json") if not f.endswith("index.json")])
        lost = [i for i, n in before.items() if n and after.get(i, 0) < n * 0.4]
    except Exception as e:
        lost = ["檔案損壞：%s" % e]
    if lost:
        print("::warning::偵測到資料遺失，已還原上一版：", lost)
        git("checkout", "HEAD", "--", "data")
        git("clean", "-fdq", "data")
    else:
        print("資料檢查通過，共", len(after), "場")


def health():
    now = dt.datetime.now(TZ)
    m = json.load(open("data/market.json", encoding="utf-8"))
    p = json.load(open("data/prices.json", encoding="utf-8"))
    bad = []
    st = m.get("status", {})
    if (now - dt.datetime.fromisoformat(st.get("run", "2026-01-01T00:00+08:00"))).total_seconds() > 20 * 3600:
        bad.append("超過 20 小時沒有成功更新")
    if st.get("video"):
        bad.append(st["video"])
    if st.get("ai") == "未設定金鑰":
        bad.append("Gemini 金鑰未設定")
    late = [v["title"] for v in json.load(open("data/videos.json", encoding="utf-8"))
            if v["source"] == "pending" and not v.get("gone") and (now.date() - dt.date.fromisoformat(v["date"])).days >= 1]
    if late:
        bad.append("尚未整理，請趁影片下架前處理：" + "、".join(late))
    if p.get("taiex") and (now.date() - dt.date.fromisoformat(p["taiex"][-1][0])).days > 12:
        bad.append("股價超過 12 天沒有更新")
    try:
        ck = json.load(open("data/check.json", encoding="utf-8"))
        if (now.date() - dt.date.fromisoformat(ck["run"][:10])).days > 4:
            bad.append("教學圖超過 4 天沒有核對")
        if ck.get("nopic"):
            bad.append("歷史範例圖核對不符，已先隱藏：" + "、".join(x[0] for x in ck["nopic"]))
    except (OSError, ValueError, KeyError):
        bad.append("教學圖核對沒有產生結果")
    if bad:
        print("::error::" + "；".join(bad))
        sys.exit(1)
    print("一切正常")


{"protect": protect, "health": health}[sys.argv[1]]()
