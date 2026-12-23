# 明牌招財貓

追蹤張震直播提到的個股、教學與產業題材。網站放在 GitHub Pages，由 GitHub Actions 每個交易日下午到晚上每小時自動更新，週末補抓三次。

## 上線步驟（約 10 分鐘，只做一次）

1. **建立公開 repo**，例如 `mingpai`，上傳本資料夾全部內容（含 `.github` 資料夾）。
   Mac 的 Finder 看不到 `.github` 時，按 `Command + Shift + .` 顯示。
2. **開啟網站**：Settings → Pages → Branch 選 `main`、`/ (root)` → Save。
3. **允許寫入**：Settings → Actions → General → Workflow permissions 選 Read and write。
4. **申請免費 Gemini 金鑰**：到 https://aistudio.google.com/apikey 建立。
   所屬專案**不要綁定付款方式**，這樣額度用完只會暫停，不會產生費用。
5. **存入金鑰**：Settings → Secrets and variables → Actions → New repository secret，
   名稱 `GEMINI_API_KEY`。金鑰只放這裡，不要寫進檔案。
6. **第一次更新**：Actions → 每日更新 → Run workflow。

每次最多整理 2 支影片，現有 5 場約需執行 3 次才會補完口述內容。

影片下架後，已整理的筆記、時間點與股價都留在 `data/`，網站直接顯示重點，不需要回去看影片。
每分析完一段就存檔，額度用完會從中斷處接續。

## 沒有設定金鑰會怎樣

股價、題材表現、類股與新聞照常更新，新影片只會列出標題，不會整理個股與教學。

## 自己調整

- 題材與個股：編輯 `data/themes.json` 的 `codes`。`origin` 填「影片題材」或「另外觀察」。
- 更新時間：編輯 `.github/workflows/update.yml` 的 `cron`（UTC，台灣時間減 8 小時）。
- 指定模型：Settings → Variables 新增 `GEMINI_MODEL`。

## 資料來源

YouTube RSS、Gemini API 免費層、證交所與櫃買中心收盤資料、Google 新聞 RSS。
免費層送出的內容可能被 Google 用於改善產品，這裡只送公開影片網址。

## 如何確保資料不中斷

- 排程每小時一次，漏跑一次會由下一次補上；已整理過的不會重複消耗額度。
- 存檔前自動和上一版比對，筆記變少或檔案損壞就還原。
- 每天早上健康檢查，有異常 GitHub 會寄信到你的信箱。
- 最近 40 場在 `data/videos.json`，更早的依月份存在 `data/archive/`，永久保留。
- 每次更新都有版本紀錄，可在 GitHub 的 Commits 找回任何一天的資料。
