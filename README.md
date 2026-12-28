# 股票投資分析戰情室

雙擊 `股票戰情室.exe`，輸入台灣上市、上櫃股票的名稱或代號即可。需要網路，不需要 API KEY。
關掉視窗後，程式約五分鐘會自動結束。查過的資料存在旁邊的 `data_cache`，可以隨時刪除。

## 給另一台電腦使用
把 `股票戰情室.exe` 複製過去雙擊即可（Windows、需有 Chrome 或 Edge）。每台電腦各自抓資料，互不影響。

## 網站版
- `python web/build.py <輸出資料夾>` 產生靜態網站（全市場約 10 分鐘）。分析程式與電腦版共用 `app/engine.py`，在瀏覽器裡執行。
- `.github/workflows/update.yml` 週一到週五收盤後自動重建並發布到 GitHub Pages。資料不完整時會停止，保留原本的版本。
- `web/entry.html` 是 todo168.org 的入口檔，放在 `todo168` 專案的 `money/index.html`（主要網址 https://todo168.org/money ）與 `investment/index.html`（舊網址）。
- 網站版刻意用中性說法。改了 `app/` 的文字後，`web/build.py` 若報「文字替換失敗」，請同步修改裡面的對照表。

## 限制
- 財報來源 FinMind 每小時約可查 300 次，一檔新股票約用 6 次。有免費帳號可設定環境變數 `FINMIND_TOKEN` 提高上限。
- 不支援 ETF、興櫃、上市未滿約半年的股票。
- 短期分數的預測力有限，回測結果見程式內「這套分數準不準？」。

## 開發
- `app/data.py` 抓資料、`app/engine.py` 分析與結論、`app/server.py` 伺服器、`app/index.html` 畫面
- `research/` 依序執行 `fetch_history.py`、`signals.py`、`calibrate.py`，可重做回測並更新 `app/calibration.json`
- 日期效應：`research/calendar_effects.py <回測資料夾> app/calendar.json`
- 測試：`python tests/test_engine.py <回測資料夾>`
- 直接執行：`python app/server.py`（需要 `requests`、`numpy`）；設定 `PORT` 與 `HOST` 則以網站模式執行
- 打包：在 PowerShell 執行 `powershell -ExecutionPolicy Bypass -File build.ps1`