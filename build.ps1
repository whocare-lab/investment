# 一鍵測試並打包。需要：python -m pip install requests numpy pyinstaller
$ErrorActionPreference = "Stop"
$env:PYTHONDONTWRITEBYTECODE = "1"
$app = Join-Path $PSScriptRoot "app"
$tmp = Join-Path $env:TEMP "warroom_build"
cmd /c "python `"$PSScriptRoot\tests\test_engine.py`" 2>&1"
if ($LASTEXITCODE) { throw "測試沒過，停止打包" }
python -m PyInstaller --onefile --noconsole --noconfirm --clean --log-level ERROR --name 股票戰情室 --paths $app --add-data "$app\index.html;." --add-data "$app\calibration.json;." --add-data "$app\calendar.json;." --workpath "$tmp\b" --specpath $tmp --distpath "$tmp\dist" "$app\server.py"
if ($LASTEXITCODE) { throw "打包失敗" }
try { Copy-Item "$tmp\dist\股票戰情室.exe" $PSScriptRoot -Force } catch { throw "請先關閉股票戰情室（關掉視窗後等五分鐘），再執行一次" }
"完成：$PSScriptRoot\股票戰情室.exe"