# 2027《羊眉吐氣》股票戰情室

輸入台灣上市、上櫃股票的名稱或代號，用白話看懂財報、現金流、估值、同業比較與短期條件。免費，不需要 API KEY。

> **僅供研究，不是投資建議，也不推薦任何股票。** 過去亮綠燈的分數，持有一個月約 50% 賺錢，隨便挑一檔約 47%，差距很小。投資有賺有賠，請自行判斷。

## 三種使用方式
### 1. 直接用網站
打開 https://todo168.org/money ，手機、電腦都可以，不用安裝。

### 2. 下載電腦版（Windows）
到 [下載頁](https://github.com/whocare-lab/investment/releases/latest) 下載 `stock-war-room.exe`，雙擊即可。需要網路，並需有 Chrome 或 Edge。
- 檔案沒有付費的數位簽章，Windows 可能顯示「已保護您的電腦」。下載檔由 GitHub 直接從這裡的程式碼打包，下載頁附有打包紀錄與 SHA-256 可以核對。不放心就不要執行，改用網站或下面的方式。
- 關掉視窗後，程式約五分鐘會自動結束。查過的資料存在旁邊的 `data_cache`，可以隨時刪除。

### 3. 交給你的 AI，變成它的技能
適合能在電腦上執行程式的 AI，例如 Claude Code、Codex。把這段話貼給它：

```
請從 https://github.com/whocare-lab/investment 下載這個專案，先讀 SKILL.md，
檢查程式碼沒有問題後，照說明安裝成你的技能，再幫我分析 2330。
```

一般聊天視窗的 AI 通常不能執行程式，只能幫你讀懂程式碼。

## 隱私：誰看得到我查了什麼？
- 網站沒有追蹤程式，也不使用 cookie，分析在你自己的裝置上計算。作者看不到你查了哪檔股票。「最近查過」只存在你的瀏覽器裡。
- 抓資料時，資料來源的伺服器會收到股票代號的請求。網站會連到 GitHub 與 FinMind，並從 jsDelivr 下載分析程式；電腦版與 AI 技能會連到證交所、櫃買中心、公開資訊觀測站、Yahoo 與 FinMind。
- 使用 AI 技能時，你的提問與查詢結果也會經過那個 AI 服務。

## 網站版
- `python web/build.py <輸出資料夾>` 產生靜態網站（全市場約 10 分鐘）。分析程式與電腦版共用 `app/engine.py`，在瀏覽器裡執行。
- `.github/workflows/update.yml` 週一到週五收盤後自動重建並發布到 GitHub Pages。資料不完整時會停止，保留原本的版本。
- `web/entry.html` 是 todo168.org 的入口檔，放在 `todo168` 專案的 `money/index.html`（主要網址 https://todo168.org/money ）與 `investment/index.html`（舊網址）。
- 網站版刻意用中性說法。改了 `app/` 的文字後，`web/build.py` 若報「文字替換失敗」，請同步修改 `app/neutral.py` 或 `web/build.py` 裡的對照表。

## 限制
- 財報來源 FinMind 每小時約可查 300 次，一檔新股票約用 6 次。有免費帳號可設定環境變數 `FINMIND_TOKEN` 提高上限。
- 不支援 ETF、興櫃、上市未滿約半年的股票。
- 短期分數的預測力有限，回測結果見程式內「這套分數準不準？」。

## 開發
- 公開版電腦程式由 `.github/workflows/release.yml` 打包（手動執行），文字採用 `app/neutral.py` 的中性說法。`build.ps1` 打包的是作者自用版。
- `app/cli.py` 是給 AI 與命令列用的查詢指令
- `app/data.py` 抓資料、`app/engine.py` 分析與結論、`app/server.py` 伺服器、`app/index.html` 畫面
- `research/` 依序執行 `fetch_history.py`、`signals.py`、`calibrate.py`，可重做回測並更新 `app/calibration.json`
- 日期效應：`research/calendar_effects.py <回測資料夾> app/calendar.json`
- 測試：`python tests/test_engine.py <回測資料夾>`
- 直接執行：`python app/server.py`（需要 `requests`、`numpy`）；設定 `PORT` 與 `HOST` 則以網站模式執行
- 打包：在 PowerShell 執行 `powershell -ExecutionPolicy Bypass -File build.ps1`

## 授權
程式碼採用 [MIT 授權](LICENSE)：可以免費使用、修改與散布，但要保留作者署名與授權文字，作者不負擔保責任。股價與財報資料的權利屬於各資料來源，請遵守它們的規定。
