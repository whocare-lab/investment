"""產生公開版電腦程式的原始檔（中性說法）：python web/public_app.py <輸出資料夾>。之後由 PyInstaller 打包。"""
import shutil, sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"; sys.path.insert(0, str(APP))
from neutral import COMMON_TEXT, ENGINE_TEXT, swap

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
for f in ("server.py", "data.py", "calibration.json", "calendar.json"): shutil.copy(APP / f, out)
for f, t in (("engine.py", ENGINE_TEXT), ("index.html", COMMON_TEXT)): (out / f).write_text(swap((APP / f).read_text("utf-8"), t), "utf-8", newline="\n")
